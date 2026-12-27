import { useState, useEffect } from "react";
import { useQuery, keepPreviousData } from "@tanstack/react-query";
import { RotateCcw } from "lucide-react";
import {
  api,
  Table,
  DetailToggle,
  Lines,
  num,
  money,
  dec,
  tone,
  dateLabel,
  type Models,
  type Meta,
} from "./shared";
import { Owl, Select, VolumeSlider } from "./Controls";
import { CurveData } from "./CurveData";
import { Curve } from "./Charts";

type Inputs = Models["Inputs"];
type Defaults = Models["Defaults"];
const fields = [
  ["orders_per_store_night", "Orders per store-night"],
  ["avg_gmv", "Gross basket (₹)"],
  ["avg_discount", "Flat discount (₹)"],
  ["avg_delivery_fee", "Delivery fee (₹)"],
  ["avg_rider_cost", "Rider cost (₹)"],
  ["packaging_cost", "Packaging (₹)"],
  ["fixed_store_night_cost", "Fixed cost per shift (₹)"],
  ["gross_margin_pct", "Gross margin (%)"],
] as const;
type Field = (typeof fields)[number][0];
const scale = (k: Field) => (k === "gross_margin_pct" ? 100 : 1);
function ScenarioLines({
  result: r,
  inputs,
}: {
  result: Models["Scenario"];
  inputs: Inputs;
}) {
  if (!inputs.orders_per_store_night)
    return (
      <Lines
        rows={[
          ["Variable contribution", r.variable],
          ["Fixed overnight cost", -r.overhead],
          ["Simulated contribution", r.shift, true],
        ]}
      />
    );
  // Reconcile the engine subtotal to its merchandise component. The sensitivity
  // result already includes the refund adjustment, so it is never deducted again.
  const merchandise =
    r.variable -
    inputs.avg_delivery_fee +
    inputs.avg_rider_cost +
    inputs.packaging_cost;
  return (
    <Lines
      rows={[
        [
          inputs.refunds
            ? "Merchandise margin after refunds"
            : "Merchandise margin",
          merchandise,
        ],
        ["Delivery fees", inputs.avg_delivery_fee],
        ["Rider cost", -inputs.avg_rider_cost],
        ["Packaging cost", -inputs.packaging_cost],
        ["Variable contribution", r.variable],
        ["Fixed overnight cost per order", -r.overhead],
        ["Simulated contribution", r.margin, true],
      ]}
    />
  );
}
function Workbench({ b, version }: { b: Defaults; version: string }) {
  const [edits, set] = useState<Partial<Record<Field, string>>>({});
  const [curveOpen, showCurve] = useState(false);
  // Only a numeric edit can expand the range. Moving the thumb keeps the scale stable.
  const baseMax = Math.max(80, Math.ceil(b.inputs.orders_per_store_night * 2));
  const [volumeMax, setVolumeMax] = useState(baseMax);
  const [refunds, toggle] = useState(false);
  const values: Inputs = { ...b.inputs, refunds };
  let valid = true;
  for (const [k] of fields) {
    const raw = edits[k];
    if (raw !== undefined) {
      const v = Number(raw) / scale(k);
      if (
        !raw ||
        !Number.isFinite(v) ||
        v < 0 ||
        v > 1e9 ||
        (k === "gross_margin_pct" && (v < 0.0001 || v > 1)) ||
        (k === "orders_per_store_night" && v > 0 && v < 0.000001)
      )
        valid = false;
      values[k] = v;
    }
  }
  const [args, submit] = useState(b.inputs);
  useEffect(() => {
    if (valid) {
      const id = setTimeout(() => submit(values), 90);
      return () => clearTimeout(id);
    }
  }, [edits, refunds, valid]);
  const q = useQuery({
    queryKey: ["scenario", version, args],
    queryFn: async ({ signal }) => ({
      inputs: args,
      result: await api<Models["Scenario"]>("simulator", signal, args),
    }),
    placeholderData: keepPreviousData,
    enabled: valid,
  });
  const busy =
    q.isPlaceholderData || JSON.stringify(values) !== JSON.stringify(args);
  const update = (k: Field, value: string) =>
    set((old) => ({ ...old, [k]: value }));
  const applied = q.data?.inputs ?? b.inputs,
    n = applied.orders_per_store_night,
    r = q.data?.result;
  const actual = b.inputs.orders_per_store_night;
  return (
    <>
      <small>
        {num(b.delivered_orders)} night deliveries across{" "}
        {num(b.store_night_records)} store-nights · {dec(actual)} orders per
        store-night
      </small>
      <div className="pair scenario">
        <section>
          <div className="row">
            <h2>Scenario assumptions</h2>
            <button
              className="link"
              onClick={() => {
                set({});
                toggle(false);
                setVolumeMax(baseMax);
                submit(b.inputs);
              }}
            >
              <RotateCcw size={15} />
              Restore baseline
            </button>
          </div>
          <VolumeSlider
            value={values.orders_per_store_night}
            max={volumeMax}
            onChange={(v) => update("orders_per_store_night", v)}
          />
          <div className="fields">
            {fields.map(([k, label]) => (
              <label key={k}>
                {label}
                <input
                  type="number"
                  min={k === "gross_margin_pct" ? 0.01 : 0}
                  max={k === "gross_margin_pct" ? 100 : 1e9}
                  step={k === "orders_per_store_night" ? "any" : "0.01"}
                  value={
                    edits[k] ?? Number((b.inputs[k] * scale(k)).toFixed(2))
                  }
                  onChange={(e) => {
                    if (
                      k === "orders_per_store_night" &&
                      e.target.validity.valid &&
                      e.target.value
                    )
                      setVolumeMax(
                        Math.max(
                          baseMax,
                          Math.ceil(e.target.valueAsNumber / 10) * 10,
                        ),
                      );
                    update(k, e.target.value);
                  }}
                />
              </label>
            ))}
          </div>
          <label className="check">
            <input
              type="checkbox"
              checked={refunds}
              onChange={(e) => toggle(e.target.checked)}
            />
            Apply observed refunds ({money(b.avg_refunded_gmv)} / order)
          </label>
          <small>
            Observed inputs display two decimals. Calculations keep their full
            precision until edited. Basket, discount and variable costs are per
            order. A shift is one complete store-night.
          </small>
        </section>
        {!valid ? (
          <section role="alert">
            Enter non-negative amounts up to one billion and a gross margin from
            0.01% to 100%.
          </section>
        ) : q.error ? (
          <section role="alert">{q.error.message}</section>
        ) : !r ? (
          <section>Calculating…</section>
        ) : (
          <section aria-busy={busy} className="outcome">
            <small>
              {applied.refunds
                ? "Refund-adjusted sensitivity"
                : "Official cost sheet"}{" "}
              · {busy ? "Updating…" : "Contribution per order"}
            </small>
            <div className="stats" aria-live="polite">
              {[
                ["Observed", r.observed],
                ["Simulated", r.margin],
                ["Change", r.change],
              ].map(([key, v]) => (
                <div key={key}>
                  <small>{key}</small>
                  <b className={tone(v as number)}>{money(v as number)}</b>
                </div>
              ))}
            </div>
            <p>
              {money(r.shift)} per store-night at {dec(n)} orders.{" "}
              {r.gap == null
                ? "Volume alone cannot cover costs."
                : r.gap === 0
                  ? "At break-even."
                  : (Math.abs(r.gap) < 0.005 ? "<0.01" : dec(Math.abs(r.gap))) +
                    " orders " +
                    (r.gap > 0 ? "below" : "above") +
                    " break-even."}
            </p>
            <h2>Margin versus volume</h2>
            <small>
              ₹ per order · Orders per store-night at scenario costs
            </small>
            <Curve r={r} actual={actual} n={n} />
            <small>
              ◆ Scenario · ◇ Observed volume at scenario costs · ● Break-even{" "}
              {r.target != null && r.target > r.curve.at(-1)![0]
                ? "(outside plot)"
                : ""}
            </small>
            <DetailToggle
              kind="curve"
              open={curveOpen}
              toggle={() => showCurve(!curveOpen)}
            />
          </section>
        )}
      </div>
      {curveOpen && valid && r && !q.error && (
        <CurveData
          key={JSON.stringify(applied)}
          result={r}
          actual={actual}
          volume={n}
          busy={busy}
        />
      )}
      {valid && r && !q.error && (
        <div className="pair aligned economics" aria-busy={busy}>
          <section>
            <h2>Break-even thresholds</h2>
            <small>Change one assumption at a time.</small>
            <Table
              title="Thresholds"
              heads={["Input", "Threshold"]}
              rows={[
                [
                  "Average orders per store-night",
                  r.target == null ? "Unreachable" : dec(r.target),
                ],
                [
                  "Minimum whole orders",
                  r.minimum == null ? "Unreachable" : num(r.minimum),
                ],
                ["Gross basket", money(r.basket)],
                ["Delivery fee", money(r.fee)],
                ["Maximum rider cost", money(r.rider)],
              ]}
            />
            {!n && (
              <p>
                At zero volume, only shift costs apply. Per-order results are
                undefined.
              </p>
            )}
            {r.fee != null && r.fee < 0 && (
              <p>A zero delivery fee already covers costs.</p>
            )}
            {r.rider != null && r.rider < 0 && (
              <p>Even zero rider cost requires other changes.</p>
            )}
          </section>
          <section className="receipt">
            <h2>
              <Owl />
              Scenario receipt
            </h2>
            <small>
              {applied.refunds ? "Refund-adjusted" : "Official"} ·{" "}
              {n ? "Per order" : "Per store-night"}
            </small>
            <ScenarioLines result={r} inputs={applied} />
          </section>
        </div>
      )}
    </>
  );
}
export function Simulator({ m, initial }: { m: Meta; initial: string }) {
  const [city, set] = useState(initial);
  const q = useQuery({
    queryKey: ["baseline", m.version, city],
    queryFn: ({ signal }) =>
      api<Defaults>("simulator?city=" + encodeURIComponent(city), signal),
  });
  return (
    <main>
      <div className="row">
        <div>
          <h1>Break-even Simulator</h1>
          <small>
            All users · All stores in baseline · {dateLabel(m.start)} –{" "}
            {dateLabel(m.end)} {m.end.slice(0, 4)} IST
          </small>
        </div>
        <label>
          Baseline city
          <Select
            label="Baseline city"
            value={city}
            options={["All cities", ...m.cities]}
            onChange={set}
          />
        </label>
      </div>
      {q.data ? (
        <Workbench key={city} b={q.data} version={m.version} />
      ) : (
        <div role={q.isError ? "alert" : "status"}>
          {q.error?.message ?? "Loading observed baseline…"}
          {q.isError && <button onClick={() => q.refetch()}>Retry</button>}
        </div>
      )}
    </main>
  );
}
