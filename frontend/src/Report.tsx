import { useState } from "react";
import { Select, Owl } from "./Controls";
import {
  ChartNoAxesCombined,
  ArrowDownUp,
  Moon,
  Sun,
  TrendingUp,
  TrendingDown,
  PackageCheck,
  IndianRupee,
  ShoppingBasket,
  Clock,
  Repeat,
} from "lucide-react";
import {
  Csv,
  DetailToggle,
  Lines,
  Table,
  num,
  dec,
  money,
  pct,
  share,
  tone,
  type Data,
  type Filters,
  type Models,
} from "./shared";
import { CityPlot, Demand } from "./Charts";

type Props = { d: Data; f: Filters };
function shown(d: Data) {
  return d.night && (d.night.delivered_orders || d.fixed_cost_applied || !d.day)
    ? d.night
    : d.day!;
}
function Headline({ d }: { d: Data }) {
  const p = shown(d),
    night = p.bucket === "night",
    fixed = d.fixed_cost_applied;
  const value = p.delivered_orders
    ? p.cm_official_per_order_inr
    : fixed
      ? p.total_cm_official_inr
      : null;
  return (
    <section className="performance">
      <h2>
        <ChartNoAxesCombined size={19} />
        Performance overview
      </h2>
      <div className="headline">
        <div className="lead">
          <div>
            <small>
              {value != null && value < 0 ? <TrendingDown /> : <TrendingUp />}
              {night ? (fixed ? "Night" : "Night variable") : "Day"}{" "}
              contribution {p.delivered_orders ? "per order" : "in total"}
            </small>
            <strong className={tone(value)}>{money(value)}</strong>
          </div>
          <p>
            {fixed ? (
              p.delivered_orders ? (
                <>
                  {money(p.variable_cm_official_per_order_inr)} before overhead
                  <br />
                  {money(p.fixed_cost_per_order_inr)} fixed cost per order
                </>
              ) : (
                "Scheduled shifts retain all fixed costs."
              )
            ) : night ? (
              "Fixed costs excluded for partial shifts and experiment groups."
            ) : (
              "Daytime orders carry no overnight costs."
            )}
          </p>
        </div>
        <div className="kpis">
          {[
            ["Delivered orders", num(d.total_orders)],
            ["Net GMV", money(d.total_net_gmv_inr)],
            ["Night share", pct(d.night_order_share_pct)],
            ["Avg. basket", money(d.total_aov_inr)],
            ["On time", pct(d.total_on_time_pct)],
            ["Night repeat", pct(d.night_repeat_rate_pct)],
          ].map(([k, v], i) => {
            const Icon = [
              PackageCheck,
              IndianRupee,
              Moon,
              ShoppingBasket,
              Clock,
              Repeat,
            ][i];
            return (
              <div key={k}>
                <small>
                  <Icon />
                  {k}
                </small>
                <b>{v}</b>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
function Receipt({ d }: { d: Data }) {
  const [total, set] = useState(false);
  const p = shown(d),
    all = total || !p.delivered_orders;
  return (
    <section className="receipt">
      <div className="row">
        <h2>
          <Owl />
          Financial receipt
        </h2>
        <div className="switch">
          {["Per order", "Total"].map((k, i) => (
            <button
              key={k}
              aria-pressed={all === !!i}
              disabled={!i && !p.delivered_orders}
              onClick={() => set(!!i)}
            >
              {k}
            </button>
          ))}
        </div>
      </div>
      <small>
        ZIPTO · {num(p.delivered_orders)} {p.bucket} orders · INR
      </small>
      <Lines
        rows={d.receipt.map((r, i) => [
          r.label,
          all ? r.total : r.unit,
          i === d.receipt.length - (p.delivered_orders ? 2 : 1),
        ])}
      />
      <small>
        {p.bucket === "night" && !d.fixed_cost_applied
          ? "Fixed overhead excluded. "
          : ""}
        Refunds appear only in the sensitivity calculation.
      </small>
    </section>
  );
}

function Locations({ d, f, city }: { city?: string } & Props) {
  const store = city !== undefined;
  const [sort, set] = useState<"night_orders" | "cm_official_per_order_inr">(
    "cm_official_per_order_inr",
  );
  const rows = (store ? d.stores : d.cities).filter(
    (c) => !city || city === c.city,
  );
  rows.sort((a, b) =>
    sort === "night_orders"
      ? b.night_orders - a.night_orders
      : (a[sort] ?? Infinity) - (b[sort] ?? Infinity),
  );
  const fixed = d.fixed_cost_applied;
  return (
    <>
      <div className="row">
        <small>
          {city || "Reporting scope"} ·{" "}
          {fixed ? "Full shifts" : "Variable only"}
        </small>
        <div className="tools">
          <ArrowDownUp size={14} />
          <Select<typeof sort>
            label={store ? "Sort stores" : "Sort cities"}
            value={sort}
            onChange={set}
            options={[
              { value: "cm_official_per_order_inr", label: "Lowest margin" },
              { value: "night_orders", label: "Most orders" },
            ]}
          />
          <Csv f={f} section={store ? "stores" : "cities"} city={city} />
        </div>
      </div>
      {rows.length ? (
        <Table
          title={store ? "Store performance" : "City profitability"}
          left={store ? 2 : 1}
          heads={[
            ...(store ? ["Store"] : []),
            "City",
            "Night orders",
            ...(fixed ? ["Orders / shift", "Break-even / shift"] : []),
            "Margin / order",
            "Total contribution",
          ]}
          rows={rows.map((c) => [
            ...(store ? [c.store_id] : []),
            c.city,
            num(c.night_orders),
            ...(fixed
              ? [
                  dec(c.orders_per_store_night),
                  dec(c.breakeven_orders_per_store_night),
                ]
              : []),
            <b className={tone(c.cm_official_per_order_inr)}>
              {money(c.cm_official_per_order_inr)}
            </b>,
            money(c.total_cm_official_inr),
          ])}
        />
      ) : (
        <p>No night shifts in this selection.</p>
      )}
    </>
  );
}
function Profit({ d, f, visit }: Props & { visit: number }) {
  const [open, show] = useState(false);
  const [selection, set] = useState({ id: visit, city: "" });
  const city = selection.id === visit ? selection.city : "";
  return (
    <>
      <div className="pair aligned profitability">
        <section className="cities">
          <h2>Night profitability by city</h2>
          <small>
            {d.fixed_cost_applied ? "Contribution" : "Variable contribution"}{" "}
            per delivered order (₹)
          </small>
          <CityPlot d={d} />
          <DetailToggle kind="city" open={open} toggle={() => show(!open)} />
        </section>
        <Receipt d={d} />
      </div>
      {open && (
        <section id="city-details">
          <h2>City profitability data</h2>
          <Locations f={f} d={d} />
        </section>
      )}
      <section className="stores">
        <h2>Store performance</h2>
        {d.cities.length > 1 && (
          <>
            <div className="row">
              <h3>Inspect stores</h3>
              <small>Store table only</small>
            </div>
            <div className="chips">
              {["", ...d.cities.map((c) => c.city)].map((c) => (
                <button
                  key={c}
                  aria-pressed={city === c}
                  onClick={() => set({ id: visit, city: c })}
                >
                  {c || "All cities"}
                </button>
              ))}
            </div>
          </>
        )}

        <Locations f={f} d={d} city={city} />
      </section>
    </>
  );
}
function Trends({ d, f }: Props) {
  const [hourly, showHours] = useState(false),
    [weekly, showWeeks] = useState(false);
  const both = d.day && d.night;
  const modes = [
    ...(d.night ? ["Night volume"] : []),
    ...(d.day ? ["Order volume"] : []),
    ...(both ? ["Night share"] : []),
    "Contribution",
  ];
  const [chosen, set] = useState("");
  const mode = modes.includes(chosen) ? chosen : modes[0];
  const variable = d.night && !d.fixed_cost_applied;
  const legend = (
    <span className="legend">
      {d.night && (
        <span>
          <Moon size={14} />
          Night
        </span>
      )}
      {d.day && (
        <span>
          <Sun size={14} />
          Day
        </span>
      )}
    </span>
  );
  return (
    <>
      <div className="pair trends">
        <section>
          <div className="row">
            <h2>Hourly demand</h2>
            {legend}
          </div>
          <small>Delivered orders · Hour starting (IST)</small>
          <Demand d={d} mode="Hourly" />
          {d.hourly.some((h) => h.status === "No available records") && (
            <small>
              No source records for{" "}
              {d.hourly
                .filter((h) => h.status === "No available records")
                .map((h) => h.label)
                .join(", ")}{" "}
              IST.
            </small>
          )}
          <DetailToggle
            kind="hourly"
            open={hourly}
            toggle={() => showHours(!hourly)}
          />
        </section>
        <section>
          <div className="row">
            <h2>Weekly demand</h2>
            <Select
              label="Weekly metric"
              value={mode}
              options={modes}
              onChange={set}
            />
          </div>
          <div className="row">
            <small>
              {mode === "Contribution"
                ? (variable ? "Variable contribution" : "Contribution") + " (₹)"
                : mode === "Night share"
                  ? "Night share (%)"
                  : "Delivered orders"}{" "}
              · Week starting
            </small>
            {mode === "Night volume" || mode === "Night share" ? null : legend}
          </div>
          <Demand d={d} mode={mode} />
          {d.weekly.length > 0 && (
            <small>
              {d.weekly.length} {d.weekly.length === 1 ? "week" : "weeks"} in
              view · {d.weekly[0].label}
              {d.weekly.length > 1 && " through " + d.weekly.at(-1)!.label} IST
            </small>
          )}
          <DetailToggle
            kind="weekly"
            open={weekly}
            toggle={() => showWeeks(!weekly)}
          />
        </section>
      </div>
      {weekly && (
        <section id="weekly-details">
          <h2>Weekly data</h2>
          <Csv section="weekly" f={f} />
          <Table
            title="Weekly data"
            heads={[
              "Dates (IST)",
              "Night",
              "Day",
              "Night share",
              variable ? "Night variable" : "Night margin",
              "Day margin",
            ]}
            rows={d.weekly.map((w) => [
              w.label + (w.partial ? " (partial)" : ""),
              num(w.night_orders),
              num(w.day_orders),
              share(w.night_share),
              money(w.night_contribution),
              money(w.day_contribution),
            ])}
          />
        </section>
      )}
      {hourly && (
        <section id="hourly-details">
          <h2>Hourly data</h2>
          <Csv section="hourly" f={f} />
          <Table
            title="Hourly data"
            heads={["Hour (IST)", "Period", "Coverage", "Orders", "Share"]}
            left={3}
            rows={d.hourly.map((h) => [
              h.label,
              h.period,
              h.status,
              num(h.orders),
              share(h.share),
            ])}
          />
        </section>
      )}
    </>
  );
}
function Comparison({ d }: { d: Data }) {
  const period = (p: Models["Period"] | null) =>
    p
      ? [
          num(p.delivered_orders),
          money(p.aov_inr),
          <strong className={tone(p.cm_official_per_order_inr)}>
            {money(p.cm_official_per_order_inr)}
          </strong>,
          pct(p.on_time_pct),
          p.min_promised_minutes == null
            ? "—"
            : p.min_promised_minutes === p.max_promised_minutes
              ? p.min_promised_minutes
              : p.min_promised_minutes + "–" + p.max_promised_minutes,
          pct(p.refund_gmv_rate_pct),
        ]
      : [];
  const day = period(d.day),
    night = period(d.night);
  return (
    <section className="comparison">
      <div>
        <h2>Day VS Night</h2>
        <p>
          Night runs from midnight to 03:59 IST. Day and night have different
          delivery promises. A higher on-time rate does not imply faster
          delivery.
        </p>
        <small>A dash means unavailable or excluded data.</small>
      </div>
      <Table
        title="Period comparison"
        heads={[
          "Metric",
          <span className="sun">
            <Sun size={16} />
            Day
          </span>,
          <span className="moon">
            <Moon size={16} />
            Night
          </span>,
        ]}
        rows={[
          "Delivered orders",
          "Average gross basket",
          d.fixed_cost_applied
            ? "Contribution / order"
            : "Variable contribution / order",
          "On-time delivery",
          "Promised delivery minutes",
          "Refunded GMV share",
        ].map((k, i) => [k, day[i] ?? "—", night[i] ?? "—"])}
      />
    </section>
  );
}
export function Report({ d, f, visit }: Props & { visit: number }) {
  if (!d.total_orders && !d.fixed_cost_applied)
    return (
      <section>No deliveries match this selection. Try a wider scope.</section>
    );
  return (
    <>
      <Headline d={d} />
      {d.cities.length ? (
        <Profit d={d} f={f} visit={visit} />
      ) : (
        <Receipt d={d} />
      )}
      <Trends d={d} f={f} />
      <Comparison d={d} />
    </>
  );
}
