import { useState } from "react";
import { ChevronLeft, ChevronRight, Download } from "lucide-react";
import { money, Table, type Models } from "./shared";

type Scenario = Models["Scenario"];
const pageSize = 9;
const coordinate = new Intl.NumberFormat("en-IN", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 6,
});

function status(x: number, y: number, target: number | null) {
  // Only the exact engine target qualifies when division leaves floating point residue.
  if (x === target || y === 0) return "Break-even";
  return y > 0 ? "Profit" : "Loss";
}
function amount(x: number, y: number, target: number | null) {
  const state = status(x, y, target);
  const text =
    state === "Break-even"
      ? money(0)
      : Math.abs(y) < 0.005
        ? (y < 0 ? "Loss" : "Profit") + " <₹0.01"
        : money(y);
  return (
    <strong
      title={String(y)}
      className={state === "Profit" ? "gain" : state === "Loss" ? "loss" : ""}
    >
      {text}
    </strong>
  );
}
function download(r: Scenario) {
  const rows = r.curve.map(([x, y]) =>
    [x, y, status(x, y, r.target)].join(","),
  );
  const csv = [
    "orders_per_store_night,contribution_per_order_inr,status",
    ...rows,
  ].join("\r\n");
  const url = URL.createObjectURL(
    new Blob([csv], { type: "text/csv;charset=utf-8" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = "night-owl-scenario-curve.csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function CurveData({
  result: r,
  actual,
  volume,
  busy,
}: {
  result: Scenario;
  actual: number;
  volume: number;
  busy: boolean;
}) {
  const [page, setPage] = useState(0);
  const count = r.curve.length,
    pages = Math.ceil(count / pageSize);
  const first = page * pageSize;
  const visible = r.curve.slice(first, first + pageSize);
  // The engine includes observed volume even when the user models a zero-order shift.
  const observed = r.curve.find(([x]) => x === actual)?.[1];
  const points: [string, number, number | null | undefined][] = [
    ["Observed volume", actual, observed],
    ["Current scenario", volume, r.margin],
  ];
  if (r.target !== null)
    points.push(["Break-even volume", r.target, r.target === 0 ? null : 0]);
  return (
    <section id="curve-details" aria-busy={busy}>
      <div className="samples">
        <div className="row">
          <h2>Scenario curve data</h2>
          <button className="link" onClick={() => download(r)} disabled={busy}>
            <Download size={16} />
            Download full CSV
          </button>
        </div>
        <Table
          title="Scenario curve"
          heads={["Orders / store-night", "Contribution / order", "Status"]}
          left={0}
          rows={visible.map(([x, y]) => [
            <span title={String(x)}>{coordinate.format(x)}</span>,
            amount(x, y, r.target),
            <span
              className={
                x === r.target || y === 0 ? "" : y < 0 ? "loss" : "gain"
              }
            >
              {status(x, y, r.target)}
            </span>,
          ])}
        />
        <div className="row pager">
          <small aria-live="polite">
            {first + 1}–{first + visible.length} of {count} rows
          </small>
          <div className="tools">
            <button
              aria-label="Previous page"
              onClick={() => setPage(page - 1)}
              disabled={!page}
            >
              <ChevronLeft size={16} />
            </button>
            Page {page + 1} of {pages}
            <button
              aria-label="Next page"
              onClick={() => setPage(page + 1)}
              disabled={page + 1 === pages}
            >
              <ChevronRight size={16} />
            </button>
          </div>
        </div>
      </div>
      <aside>
        <h3>Key points</h3>
        <small>
          Orders per store-night and contribution per order at scenario costs.
        </small>
        <dl>
          {points.map(([label, x, y]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>
                <span title={String(x)}>{coordinate.format(x)}</span>
                {y == null ? <span>Undefined</span> : amount(x, y, r.target)}
              </dd>
            </div>
          ))}
        </dl>
        {r.target === null ? (
          <small>Volume alone cannot reach break-even.</small>
        ) : r.target === 0 ? (
          <small>
            No fixed cost. Per-order contribution is undefined at zero orders.
          </small>
        ) : (
          <small>
            Break-even uses the fractional target. CSV preserves the full
            precision of every sampled point.
          </small>
        )}
      </aside>
    </section>
  );
}
