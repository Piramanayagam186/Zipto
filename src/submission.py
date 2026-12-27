"""Generate the two submission PDFs and verify text, layout and rendering offline."""
from pathlib import Path
import os
import re

import pymupdf as pdf

from src.build_evidence import build, require
from src.config import PROJECT_ROOT
from src.evidence import Grid, SUBMISSION, download_path

INK = (0.19, 0.13, 0.29)
VIOLET = (0.39, 0.24, 0.62)
TEAL = (0.10, 0.40, 0.40)
GREY = (0.34, 0.32, 0.41)
PALE = (0.94, 0.92, 0.98)
PAPER = (0.975, 0.97, 0.99)
LEFT, WIDTH, END = 36, 523, 787
PREVIEW = PROJECT_ROOT / "reports/phase_5"
if os.name == "nt":
    FONT_DIR = Path(os.environ["WINDIR"]) / "Fonts"
    FILES = ["segoeui.ttf", "segoeuib.ttf", "consola.ttf"]
else:
    FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
    FILES = ["DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSansMono.ttf"]
FONTS = [pdf.Font(fontfile=str(FONT_DIR / name)) for name in FILES]


def lines(text, width, size, font=0):
    out = []
    for part in text.splitlines():
        while FONTS[font].text_length(part, size) > width:
            end, upper = 0, len(part)
            while upper - end > 1:
                mid = (upper + end) // 2
                if FONTS[font].text_length(part[:mid], size) <= width:
                    end = mid
                else:
                    upper = mid
            split = part.rfind(" ", 1, end + 1)
            end = split if split > 10 else end
            require(end > 0, "Text wider than its column")
            out.append(part[:end])
            part = part[end:].lstrip()
        out.append(part)
    return out


class Book:
    def __init__(self, title):
        self.doc = pdf.open()
        self.doc.set_metadata({"title": title, "author": "Zippto | Night Owl"})
        self.toc = []
        self.expected = []
        self.used = [set() for _ in FONTS]

    def page(self, label, title):
        self.p = self.doc.new_page(width=595, height=842)
        self.toc.append([1, title, len(self.doc)])
        self.expected.append([])
        for i, file in enumerate(FILES):
            self.p.insert_font(fontname=f"F{i}", fontfile=str(FONT_DIR / file))
        self.box(0, 0, 595, 6, VIOLET)
        self.text(LEFT, 34, "NIGHT OWL    /    ZIPPTO", 10, 1, VIOLET)
        self.text(559, 34, label.upper(), 9, 1, TEAL, right=True)
        self.box(LEFT, 800, WIDTH, 1, PALE)
        self.text(LEFT, 818, "Zippto   /   India AI Open     •     Data Analyst     /     Round 2", 8.5, 0, GREY)
        self.text(559, 818, f"{len(self.doc):02}", 10, 1, VIOLET, right=True)
        self.y = 50
        self.para(title, 22, 1, INK, 11)

    def box(self, x, y, w, h, color):
        self.p.draw_rect((x, y, x+w, y+h), color=None, fill=color)

    def text(self, x, y, s, size, font=0, color=INK, right=False):
        length = FONTS[font].text_length(s, size)
        if right:
            x -= length
        require(x >= LEFT-1 and x+length <= LEFT+WIDTH+1, f"Horizontal overflow {s}")
        self.p.insert_text((x, y), s, fontsize=size, fontname=f"F{font}", color=color)
        self.expected[-1].append(s)
        self.used[font].update(s)

    def para(self, s, size=10.6, font=0, color=INK, gap=9):
        for line in lines(s, WIDTH, size, font):
            self.text(LEFT, self.y+size, line, size, font, color)
            self.y += size*1.37
        self.y += gap
        self.check()

    def heading(self, title):
        self.y += 5
        self.para(title, 13, 1, VIOLET, 5)

    def check(self):
        require(self.y <= END+6, f"Vertical overflow on {self.toc[-1]} at {self.y}")

    def strip(self, cells):
        w = WIDTH/len(cells)
        self.box(LEFT, self.y, WIDTH, 61, PALE)
        for i, (value, label) in enumerate(cells):
            x = LEFT + 11 + i*w
            self.text(x, self.y+26, value, 17, 1, VIOLET)
            self.text(x, self.y+45, label, 9, 0, GREY)
        self.y += 73

    def table(self, grid, weights=None, size=9.4, prose=False, pad=4):
        weights = weights or [1]*len(grid.headers)
        widths = [WIDTH*w/sum(weights) for w in weights]
        for i, row in enumerate([grid.headers, *grid.rows]):
            font = int(i == 0)
            cells = [lines(t, w-12, size, font) for t, w in zip(row, widths, strict=True)]
            h = max(map(len, cells))*size*1.28 + 2*pad
            if i % 2 == 0:
                self.box(LEFT, self.y, WIDTH, h, PALE if not i else PAPER)
            x = LEFT
            for j, (cell, width) in enumerate(zip(cells, widths)):
                right = bool(j and not prose)
                for k, part in enumerate(cell):
                    self.text(x+width-6 if right else x+6, self.y+pad+size*(1+1.28*k),
                              part, size, font, VIOLET if not i else INK, right)
                x += width
            self.y += h
        self.y += 9
        self.check()

    def sql(self, q):
        size = 8.5 if q.number in (1,2,10,11,12) else 8.7
        # A wrapped line comment could turn descriptive text into executable SQL.
        body = [piece for line in q.sql.splitlines() for piece in
                ([line] if line.startswith("--") else lines(line, WIDTH-20, size, 2))]
        leading = 9.55 if q.number == 12 else size * 1.24
        h = len(body)*leading+16
        if self.y + h + 26 > END:
            self.page("Business questions   /   SQL", f"Q{q.number}   /   Executable query")
        self.para(q.source, 9, 1, TEAL, 5)
        self.box(LEFT, self.y, WIDTH, h, PAPER)
        self.y += 7
        for line in body:
            point = min(size, (WIDTH-20) / max(1, FONTS[2].text_length(line, 1)))
            self.text(LEFT+9, self.y+size, line, point, 2, TEAL if line.startswith("--") else INK)
            self.y += leading
        self.y += 10
        self.check()

    def save(self, key):
        self.doc.set_toc(self.toc)
        # Some Windows fonts map hyphen and parentheses to multiple Unicode
        # characters. Encode the actual input characters for copy and extraction.
        for xref, _, _, _, name, _ in self.doc[0].get_fonts():
            i = int(name[1:])
            pairs = []
            for c in sorted(self.used[i]):
                glyph = FONTS[i].has_glyph(ord(c))
                require(glyph, f"Missing glyph {ascii(c)}")
                pairs.append(f"<{glyph:04X}> <{ord(c):04X}>")
            cmap = ["/CIDInit /ProcSet findresource begin 12 dict begin begincmap",
                    "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
                    "/CMapName /Adobe-Identity-UCS def /CMapType 2 def",
                    "1 begincodespacerange <0000> <FFFF> endcodespacerange"]
            for j in range(0,len(pairs),90):
                chunk = pairs[j:j+90]
                cmap.extend([f"{len(chunk)} beginbfchar", *chunk, "endbfchar"])
            cmap.append("endcmap CMapName currentdict /CMap defineresource pop end end")
            ref = self.doc.xref_get_key(xref, "ToUnicode")[1]
            self.doc.update_stream(int(ref.split()[0]), "\n".join(cmap).encode())
        self.doc.subset_fonts()
        raw = self.doc.tobytes(garbage=4, deflate=True)
        path = download_path(key)
        clean = lambda s: re.sub(r"\s+", "", s)
        with pdf.open(stream=raw, filetype="pdf") as check:
            require(len(check) == len(self.expected) and (key != "memo" or len(check) == 1), "Page count")
            for i, page in enumerate(check):
                text = clean(page.get_text())
                for s in self.expected[i]:
                    require(clean(s) in text, f"Page {i+1} missing text: {s}")
                for x0,y0,x1,y1,*_ in page.get_text("words"):
                    require(32 < x0 < x1 < 563 and 12 < y0 < y1 < 831, "Clipped PDF content")
                page.get_pixmap(matrix=pdf.Matrix(1.15,1.15)).save(PREVIEW / f"{key}-{i+1}.png")
        path.write_bytes(raw)
        print(path.name, len(self.doc), "pages verified")
        self.doc.close()

def strategy(b, data, ue, exp, memo=False):
    night, day = ue["overall_pnl"]
    target = ue["breakeven_overall"]["official_cost_sheet"]
    orders, conversion, margin, _, _, _, total, _ = exp.effects
    b.page("CFO memo   /   Decision requested" if memo else "Executive summary   /   28 Sep – 22 Nov 2026",
           "Keep night delivery selective")
    b.para("Hold network expansion and end the blanket fee waiver. Keep a paid service in the strongest cities, then test a basket threshold before funding more shifts.", 13, 1)
    b.strip([(f"INR {night['cm_official_per_order_inr']:.2f}", "CM per night delivery"),
             (f"{orders.lift_pct:+.2f}%", "Night orders per user"),
             (f"INR {margin.difference:.2f}", "Night variable CM per user")])
    b.heading("1   /   Volume falls short of the shift cost")
    b.para(f"Across {night['store_night_records']} store-nights, {night['delivered_orders']:,} deliveries produced "
           f"INR {night['variable_cm_official_inr']:,.0f} before fixed costs of INR {night['fixed_night_cost_inr']:,.0f}. "
           f"That left a loss of INR {-night['total_cm_official_inr']:,.0f}. At current unit economics, each store "
           f"needs {target['breakeven_orders_per_store_night']:.2f} deliveries per night versus {target['assumptions']['N_orders_per_store_night']:.2f} observed.")
    b.heading("2   /   The offer lifted orders, but the gain faded")
    n = exp.panel.novelty_diagnostics
    b.para(f"The randomized offer added {orders.difference:.4f} night orders per assigned user "
           f"(95% CI {orders.low:.4f} to {orders.high:.4f}). The weekly gain fell from "
           f"{n.early_avg_diff_orders_per_user_per_week:.4f} in weeks 1–4 to {n.late_avg_diff_orders_per_user_per_week:.4f} "
           f"in weeks 5–8. The decline was significant (p < 0.001). Eight weeks cannot establish a lasting habit.")
    b.heading("3   /   The extra orders did not pay for the waiver")
    b.para(f"Night variable contribution fell by INR {-margin.difference:.2f} per assigned user "
           f"(95% CI {margin.low:.2f} to {margin.high:.2f}, Holm p < 0.001). Across day and night the estimate was "
           f"INR {total.difference:.2f}. That result is inconclusive after adjustment (Holm p = {total.holm_p:.4f}).")
    b.heading("Operating decisions by city")
    actions = {"Bengaluru":"Keep paid service. Test a basket threshold first.",
               "Mumbai":"Keep current coverage. Pilot a fee floor before adding capacity.",
               "Gurugram":"Freeze expansion. Test pooled staffing where service levels permit.",
               "Hyderabad":"Review the weakest shifts first. Trial fewer sites with a holdout."}
    b.table(Grid(headers=["City","CM / order (INR)","Recommended action"],
                 rows=[[r[0],r[6],actions[r[0]]] for r in reversed(data.shifts.rows)]),[17,19,64],9.2,True)
    b.heading("Next experiment and risks")
    b.para("Randomize paid delivery versus a minimum-basket waiver within city. Predefine overall variable contribution per assigned user as the primary outcome. Track night margin, refunds, on-time delivery and repeat orders after withdrawal. Check shared rider congestion and which costs can actually be avoided before cutting shifts.")
    b.para("Source   /   Zippto v1.1 • 28 Sep – 22 Nov 2026 IST • Official costs exclude refunds. City comparisons are descriptive.",8.5,0,GREY)


def methodology(b,d,ue):
    b.page("Data quality   /   M1","From raw entries to delivered orders")
    b.para("The file covers 3 August to 22 November 2026. The reconciliation counts each removal once. Corrections to time and place can overlap and leave the row count unchanged.")
    b.table(d.quality.reconciliation,[55,20,25])
    b.heading("Validation ledger")
    b.table(d.quality.issues,[19,16,35,30],9.1,True,4)
    b.para("Cleaning retains cancelled orders for inspection. The delivered-only view supplies operational metrics. Refunds arriving six hours later inherit the parent order’s date, city and period.",9.6)
    b.para("Reproduce with python -m src.db followed by python -m src.build_evidence. The companion data-quality.json includes SHA-256 digests and the audit source fingerprints.",9,0,GREY)
    b.page("Unit economics   /   M2","What a delivered order earns")
    b.para("The official measure uses the supplied cost sheet. Night covers 00:00–03:59 IST. Day covers the remaining hours. All figures on this page use the eight weeks since launch.")
    b.heading("Contribution bridge   /   INR per delivery")
    fields = [("Gross basket", "aov_gross_gmv_inr"), ("Discount", "avg_discount_inr"),
              ("Merchandise margin after discounts", "net_merch_contrib_official_inr"),
              ("Delivery fee", "avg_delivery_fee_inr"), ("Rider cost", "avg_rider_cost_inr"),
              ("Packaging", "avg_packaging_cost_inr"), ("Variable contribution", "variable_cm_official_per_order_inr"),
              ("Fixed shift cost per order", "fixed_cost_per_order_inr"), ("Official contribution", "cm_official_per_order_inr"),
              ("Refund-adjusted contribution", "cm_refund_adj_per_order_inr")]
    b.table(Grid(headers=["Measure","Night","Day"], rows=[
        [name,*[f"{r[k]/r['delivered_orders'] if k.startswith('net_merch') else r[k]:.2f}" for r in ue["overall_pnl"]]]
        for name,k in fields]),[60,20,20])
    b.para("Variable contribution = 0.22 × (gross GMV − discounts) + delivery fees − rider costs − packaging. The official calculation then deducts INR 2,300 for each scheduled night shift. The refund sensitivity also subtracts refunded GMV inside the 22% term.")
    b.heading("Full night shifts by city")
    b.table(d.shifts,[16,9,10,14,13,12,11,15],8.7)
    b.para("Variable, official and refund-adjusted columns are INR per delivered night order. Shift counts come from the complete store schedule, including any shifts without orders. Break-even divides the fixed cost by variable contribution per order.")
    b.heading("How far is break-even?")
    t = ue["breakeven_overall"]["official_cost_sheet"]
    b.para(f"Changing one input at a time would require an average basket of INR {t['breakeven_aov_inr']:.2f}, "
           f"a fee of INR {t['breakeven_delivery_fee_inr']:.2f} or a rider cost of INR {t['breakeven_rider_cost_inr']:.2f}. "
           "These thresholds assume constant average rupee discounts and no customer response. Percentage promotions can move with basket size.")
    b.page("Unit economics   /   M2","Hourly contribution by city")
    b.para("Variable contribution per delivered order in INR, grouped by the starting hour in IST. Orders are network totals. The last column weights each city by its deliveries.")
    b.table(d.hourly,[13,12,16,16,13,15,15],9.1,pad=3.3)
    b.heading("Why the hourly numbers are positive")
    b.para("Each night delivery covers its variable costs on average. The combined volume is too low to cover the whole shift. Charging the full store cost to each hour would count it four times. A blank hour has no observed deliveries and no estimable per-order margin.")
    b.para("The rider schedule costs INR 58 at night, INR 42 from 04:00–05:59 and 22:00–23:59, and INR 34 otherwise. No deliveries were recorded at 04:00–05:59. A dash marks unavailable observations.",9.7,0,GREY)


def experiment(b, exp):
    b.page("Experiment   /   M4","The offer changed order frequency")
    s = exp.split
    b.para(f"The experiment assigned {s.free_delivery_n:,} users to free night delivery and {s.control_n:,} to control. "
           f"They placed {exp.treatment_orders:,} and {exp.control_orders:,} night orders respectively. "
           "Intention to treat keeps every assigned user, even with zero orders.")
    b.para(f"The 50/50 assignment test found no sample ratio mismatch (p = {s.p_value:.4f}). "
           "Pre-launch conversion differed by 1.05 percentage points (standardized difference 0.0306). "
           "Small measured differences cannot establish perfect randomization.")
    def cell(r,v):
        return f"{v*100:.3f}" if r.metric == "Conversion" else f"{v:.4f}" if r.metric == "Orders / user" else f"{v:.2f}"
    b.heading("Free delivery minus control")
    b.table(Grid(headers=["Outcome","Free","Control","Change","95% CI","p-value"],rows=[
        [f"{r.scope} · {r.metric}",cell(r,r.treatment),cell(r,r.control),cell(r,r.difference),
         f"{cell(r,r.low)} to {cell(r,r.high)}", "< 0.001" if (r.holm_p if r.holm_p is not None else r.p_value)<.001 else f"{r.holm_p if r.holm_p is not None else r.p_value:.4f}"]
        for r in exp.effects]),[31,11,12,11,24,11],8.9)
    b.para("Conversion levels are percentages and differences are percentage points. Monetary values are INR. Intervals are unadjusted. Secondary intention-to-treat p-values use Holm correction. Night frequency uses Welch’s test and 5,000 customer bootstrap draws. Conversion uses a z-test and Newcombe intervals. Conditional AOV uses a customer bootstrap Wald test and can reflect selection.",9.6)
    b.heading("Weekly difference in night orders per assigned user")
    b.table(Grid(headers=["Week","Free","Control","Change","Pointwise 95% CI"],rows=[
        [str(w.exp_week),f"{w.free_delivery_orders_per_user:.6f}",f"{w.control_orders_per_user:.6f}",
         f"{w.abs_diff_orders_per_user:+.6f}",f"{w.boot_diff_ci_low:.6f} to {w.boot_diff_ci_high:.6f}"]
        for w in exp.panel.weekly_metrics]),[10,17,17,19,37],9,pad=3)
    n = exp.panel.novelty_diagnostics
    b.para(f"The joint bootstrap resampled customers 2,000 times, retaining all eight weeks. Late minus early was "
           f"{n.late_minus_early_diff_in_effect:.6f} per user per week (95% CI {n.late_minus_early_cluster_boot_ci_low:.6f} to "
           f"{n.late_minus_early_cluster_boot_ci_high:.6f}). Week 8 allows small effects in either direction. "
           "No clear conversion or basket gain emerged. Keep shared overhead out of treatment comparisons.",9.7)

def appendix(b, data):
    for q in data.questions:
        if q.number not in (2, 4, 7, 11):
            b.page("Business questions   /   M3", f"Q{q.number}   /   {q.scope}")
        else:
            b.y += 17
            b.heading(f"Q{q.number}   /   {q.scope}")
        b.para(q.question, 11.5, 1, gap=5)
        b.para(q.answer, 10.5, 1, TEAL, 5)
        b.para(q.definition, 9.4, 0, GREY, 5)
        cols = len(q.result.headers)
        b.table(q.result, [36, *([64/(cols-1)]*(cols-1))] if cols > 2 else [68,32],9,pad=2)
        if q.number == 6:
            continue
        if q.number == 7:
            b.para("The next two pages give the complete Q6 and Q7 queries. Both aggregate scheduled store costs separately from delivered orders to preserve zero-order shifts.",9.5,0,GREY)
            b.sql(data.questions[5])
        b.sql(q)


def main():
    PREVIEW.mkdir(exist_ok=True)
    data, ue, exp = build()
    memo = Book("Night Owl | CFO decision memo")
    strategy(memo, data, ue, exp, True)
    memo.save("memo")
    report = Book("Night Owl | Operating review and evidence")
    strategy(report, data, ue, exp)
    methodology(report,data,ue)
    experiment(report,exp)
    report.page("Methods and limitations   /   M7", "AI judgment")
    for block in download_path("judgment").read_text(encoding="utf8").split("\n## ")[1:]:
        heading, body = block.strip().split("\n", 1)
        report.heading(heading)
        report.para(body)
    report.heading("Reading the query appendix")
    report.para("Use the prepared DuckDB file in data/processed from the project root. Q11 reads data/raw/orders.csv. The appendix uses the original question wording. The CSV preserves executable SQL, including line breaks. Queries may wrap in print. Q1 covers all 16 weeks, Q10 and Q11 audit the full raw file, and the remaining questions cover the eight weeks since launch.",9.7)
    appendix(report,data)
    report.save("report")


if __name__ == "__main__":
    main()
