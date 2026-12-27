"""Offline evidence export. Validate source agreement before publishing aggregate files."""
import csv
from hashlib import sha256
import json
import math
import re

from src.analytics_sql import REPORTS_DIR, get_official_answers
from src.config import CLEANING_AUDIT_PATH, RAW_DATA_DIR, RAW_QUALITY_REPORT_PATH
from src.dashboard_data import FilterState, fetch_overview_bundle
from src.evidence import Evidence, Grid, Question, Quality, SUBMISSION
from src.experiment_view import load_experiment
from src.ingestion import compute_raw_file_checksums


def require(ok, message):
    if not ok:
        raise ValueError(message)


def quality_report() -> Quality:
    audit = json.loads(CLEANING_AUDIT_PATH.read_bytes())
    raw = json.loads(RAW_QUALITY_REPORT_PATH.read_bytes())
    hashes = compute_raw_file_checksums()
    require(hashes == audit["raw_file_checksums_sha256"] and len(hashes) == 9, "Raw checksums differ")
    flow = audit["row_reconciliation"]
    dup = audit["deduplication"]
    test = audit["test_orders_excluded"]
    refund = audit["refunds"]
    spine = audit["store_night_spine"]
    norm = audit["normalization"]
    time = norm["timestamp_conversion"]
    status = flow["final_orders_clean_by_status"]
    before = raw["status_and_test_raw"]["status_counts"]
    exact, disguised = (dup[k] for k in ("exact_raw_duplicate_extra_rows", "disguised_duplicate_extra_rows"))
    for k in ("exact_raw_duplicate_extra_rows", "disguised_duplicate_extra_rows"):
        require(dup[k] == raw["orders_duplicates_raw"][k], "Duplicate split mismatch")
    require(dup["equivalence_check"]["all_pairs_equivalent"] and
            exact + disguised == dup["duplicate_rows_removed_total"], "Invalid duplicate audit")
    require(not raw["city_spellings_raw"]["unmapped_spellings"] and
            not any(audit["city_consistency_check"].values()), "City checks failed")
    require(raw["timestamps_raw"]["source_vs_z_suffix_mismatch_count"] == 0 and
            time["raw_rows_ist_app"] + time["raw_rows_stamped_utc"] == flow["raw_orders_rows"], "Source mismatch")
    require(refund["matched_to_parent"] == refund["unique_refund_rows"] == refund["parent_status_counts"]["DELIVERED"]
            and not refund["orphan_refunds"] and not raw["anomalies_raw"]["refund_non_negative_gmv"]
            and not refund["exceeds_parent_gmv"], "Invalid refund linkage")
    require(spine["night_enabled_stores"] * spine["operating_nights"] == spine["total_records"],
            "Missing scheduled shifts")
    n = flow["raw_orders_rows"]
    require(n == raw["tables"]["orders"]["rows"] and flow["reconciles_exactly"], "Raw row count mismatch")
    steps = [["Raw orders file", "—", f"{n:,}"]]
    for label, removed, expected in [
        ("Keep one row per order ID", exact + disguised, flow["after_dedup_unique_order_ids"]),
        ("Exclude unique tests", test["unique_test_orders_removed"], flow["final_orders_clean_rows"] + refund["unique_refund_rows"]),
        ("Separate refunds", refund["unique_refund_rows"], flow["final_orders_clean_rows"]),
        ("Filter cancellations", status["CANCELLED"], status["DELIVERED"]),
    ]:
        n -= removed
        require(n == expected, "Unreconciled stage " + label)
        steps.append([label, f"−{removed:,}", f"{n:,}"])
    issues = [
        ["Exact copies", f"{exact:,}", "Compare all original fields except the CSV row number.", "Matches the raw duplicate audit."],
        ["Disguised copies", f"{disguised:,}", "Check business fields after normalizing city and time. Prefer app, then earliest row.", "All pairs equivalent. One row kept per ID."],
        ["City variants", f"{norm['rows_with_city_spelling_changed']:,}", "Map spelling, case and whitespace variants to canonical cities.", f"{raw['city_spellings_raw']['distinct_raw_city_spellings']} spellings → 4 cities. No dimension mismatches."],
        ["Mixed clocks", f"{time['raw_rows_stamped_utc']:,} UTC", f"Convert legacy POS by +05:30. Keep {time['raw_rows_ist_app']:,} app rows in IST.", "All Z suffixes match the POS source."],
        ["Time boundaries", f"{time['utc_crossed_calendar_date']:,} date shifts", "Recompute date, night flag and launch status in IST.", f"{time['utc_crossed_night_day_boundary']:,} changed day/night and {time['utc_crossed_launch_boundary']:,} crossed launch."],
        ["Test activity", f"{test['total_raw_test_rows']:,} raw", f"Exclude {test['unique_test_orders_removed']:,} tests after deduplication.", f"{test['duplicate_test_rows_removed_earlier']} copies already removed. No test orders retained."],
        ["Negative refunds", f"{before['REFUNDED']:,} raw", "Separate negative GMV after deduplication. Strip the -R suffix to find the parent.", f"{refund['unique_refund_rows']:,} unique, including {refund['full_refunds']:,} full and {refund['partial_refunds']:,} partial."],
        ["Refund timing", f"{refund['matched_to_parent']:,} linked", "Use the delivered parent’s city and time. Include late refunds against the original order.", f"Zero orphans. {refund['refund_tail_after_operating_end_count']} on 23 Nov add no operating day."],
        ["Cancellations", f"{before['CANCELLED']:,} raw", f"Keep {status['CANCELLED']:,} clean cancellations for audit only.", f"{status['DELIVERED']:,} final deliveries across 16 weeks."],
        ["Shift coverage", f"{spine['total_records']:,} shifts", f"Include {spine['night_enabled_stores']} enabled stores × {spine['operating_nights']} nights even without sales.", f"{spine['zero_order_nights']} empty shifts observed. INR {spine['total_fixed_night_cost_inr']:,.0f} charged once."],
        ["Raw integrity", f"{len(hashes)} files", "Compare SHA-256 at export with the cleaning audit.", "All digests match the baseline."],
    ]
    return Quality(reconciliation=Grid(headers=["Stage", "Change", "Rows left"], rows=steps),
                   issues=Grid(headers=["Issue", "Affected", "Treatment", "Validation"], rows=issues),
                   checksums=hashes)


def result_grid(rows):
    # Put metrics down the page so Q6 and Q7 retain every field on a narrow page.
    first = rows[0]
    axis = next((k for k in ("city", "period_bucket") if k in first), None)
    headers = ["Measure"] + ([str(r[axis]).title() for r in rows] if axis else ["Value"])
    def display(k, v):
        if isinstance(v, str):
            return v.removesuffix("T00:00:00.000")
        if k.endswith("_inr"):
            return f"{v:,.2f}"
        return f"{v:,}" if v != int(v) else f"{int(v):,}"
    return Grid(headers=headers, rows=[
        [k.replace("_", " ").capitalize().replace("gmv", "GMV").replace("inr", "INR")
         .replace("pct", "%").replace("Cm ", "CM ").replace(" cm ", " CM ")
         .replace("utc", "UTC").replace("ist ", "IST ").replace("Aov", "AOV"),
         *[display(k, r[k]) for r in rows]] for k in first if k != axis
    ])


def questions():
    original = (RAW_DATA_DIR / "questions.md").read_text(encoding="utf8")
    prompts = re.findall(r"^\d+\. (.+)$", original.replace("**", ""), re.M)
    saved = json.loads((REPORTS_DIR / "q1_q12_answers.json").read_bytes())
    markdown = (REPORTS_DIR / "q1_q12_answers.md").read_text(encoding="utf8")
    with (REPORTS_DIR / "q1_q12_answers.csv").open(encoding="utf8", newline="") as f:
        summaries = list(csv.DictReader(f))
    output = []
    for q, row, check, prompt in zip(saved, summaries, get_official_answers(), prompts, strict=True):
        num = q["number"]
        require(all(q[k] == v for k, v in row.items()) and
                all(q[k] == v for k, v in check.items() if k != "data") and
                q["rows"] == json.loads(check["data"].to_json(orient="records", date_format="iso")) and
                q["sql_text"] in markdown and q["answer_summary"] in markdown,
                f"Q{num} disagrees with verified reports")
        scope = {1: "All 16 weeks", 10: "Full raw file", 11: "Full raw file"}.get(num, "Since launch")
        note = re.sub(r"^Decision \d+(?: official formula)?: ", "", q["definition_notes"])
        if num == 8:
            note += " Repeat orders alone cannot establish a lasting habit."
        if num == 6:
            note += " The separate sensitivity also subtracts refunded GMV before applying 22%."
        output.append(Question(number=num, question=prompt, scope=scope, answer=q["answer_summary"],
                               source=q["sql_file"], sql=q["sql_text"], result=result_grid(q["rows"]),
                               definition=note))
    return output


def economics(ue):
    shifts = Grid(headers=["City", "Shifts", "Orders", "Orders / shift", "Break-even", "Variable", "Official", "Refund adj."], rows=[])
    by_city = {}
    for c in ue["city_night_pnl"]:
        city = c["city"]
        target = next(b["official_cost_sheet"] for b in ue["breakeven_by_city"] if b["city"] == city)
        bundle = fetch_overview_bundle(FilterState(city=city))
        night = bundle["summary"]["night"]
        require(math.isclose(night["total_cm_official_inr"], c["total_cm_official_inr"], abs_tol=.01),
                f"Shift reconciliation failed for {city}")
        shifts.rows.append([city, str(c["store_night_records"]), f'{c["delivered_orders"]:,}',
                            f'{c["delivered_orders"]/c["store_night_records"]:.2f}',
                            f'{target["breakeven_orders_per_store_night"]:.2f}',
                            *[f"{c[k]:.2f}" for k in ("variable_cm_official_per_order_inr", "cm_official_per_order_inr",
                                                       "cm_refund_adj_per_order_inr")]])
        by_city[city] = {r.ist_hour: r for r in bundle["hourly_df"].itertuples()}
    hourly = Grid(headers=["IST hour", "Orders", *by_city, "All cities"], rows=[])
    reference = {r["ist_hour"]: r for r in ue["hourly_pnl"]}
    for h in range(24):
        values = [series.get(h) for series in by_city.values()]
        orders = sum(r.delivered_orders for r in values if r)
        total = sum(r.variable_cm_official_inr for r in values if r)
        ref = reference.get(h)
        require((not ref and not orders) or (ref and orders == ref["delivered_orders"]
                and math.isclose(total, ref["variable_cm_official_inr"], abs_tol=.01)), f"Hour mismatch at {h}")
        hourly.rows.append([f"{h:02}:00", f"{orders:,}" if orders else "—",
                            *[f"{r.variable_cm_official_inr/r.delivered_orders:.2f}" if r else "—" for r in values],
                            f"{total/orders:.2f}" if orders else "—"])
    return shifts, hourly


def build():
    SUBMISSION.mkdir(exist_ok=True)
    ue = json.loads((REPORTS_DIR / "unit_economics_report.json").read_bytes())
    quality = quality_report()
    qs = questions()
    shifts, hourly = economics(ue)
    note = ("Variable CM = 22% × (gross GMV − discounts) + delivery fees − rider costs − packaging. "
            "For official night CM per order, deduct INR 2,300 per scheduled store-night once, then divide by deliveries. "
            "Refund sensitivity also deducts refunded GMV from the merchandise base. "
            "Break-even is orders per store-night at unchanged unit economics. "
            "Individual hours show variable CM only. A dash means no recorded deliveries.")
    data = Evidence(quality=quality, shifts=shifts, hourly=hourly, economics_note=note, questions=qs)
    (SUBMISSION / "evidence.json").write_text(data.model_dump_json(indent=2), encoding="utf8")
    audit = dict(quality.model_dump(), reproduce=["python -m src.db", "python -m src.build_evidence"],
                 sources={p.name: sha256(p.read_bytes()).hexdigest() for p in [CLEANING_AUDIT_PATH, RAW_QUALITY_REPORT_PATH]},
                 notes="Only changes in the reconciliation are additive. Correction counts can overlap.")
    (SUBMISSION / "data-quality.json").write_text(json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf8")
    with (SUBMISSION / "business-answers.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["ID", "Scope", "Question", "Answer", "Definition", "SQL file", "SQL", "Results (JSON)"])
        for q in qs:
            writer.writerow([f"Q{q.number}", q.scope, q.question, q.answer, q.definition, q.source,
                             q.sql, q.result.model_dump_json()])
    print("Validated 12 questions, 24 hourly bands and", len(quality.checksums), "raw files.")
    return data, ue, load_experiment()


if __name__ == "__main__":
    build()
