import { type ReactNode } from "react";
import { ChevronDown, Download } from "lucide-react";
import type { components } from "./schema";
export type Models = components["schemas"];
export type Data = Models["Overview"];
export type Meta = Models["Metadata"];
export type Filters = {
  city: string;
  store_id: string;
  start_date: string;
  end_date: string;
  experiment_group: string;
  hour_band: string;
};
export async function api<T>(
  path: string,
  signal: AbortSignal,
  body?: unknown,
): Promise<T> {
  const r = await fetch("/api/" + path, {
    signal,
    ...(body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {}),
  });
  if (!r.ok) {
    const detail = (await r.json().catch(() => ({}))).detail;
    throw Error(
      typeof detail === "string"
        ? detail
        : detail?.[0]?.msg || "Cannot load analytics. Check the API and retry.",
    );
  }
  return r.json();
}
type Value = number | null | undefined;
const format = (v: Value, d: number) =>
  v == null
    ? "—"
    : v.toLocaleString("en-IN", {
        minimumFractionDigits: d,
        maximumFractionDigits: d,
      });
export const num = (v: Value) => format(v, 0),
  dec = (v: Value) => format(v, 2),
  pct = (v: Value) => (v == null ? "—" : format(v, 1) + "%"),
  share = (v: Value) => (v == null ? "—" : pct(v * 100));
export const money = (v: Value) =>
  v == null ? "—" : (v <= -0.005 ? "−" : "") + "₹" + dec(Math.abs(v));
export const tone = (v: Value) =>
  v == null || Math.abs(v) < 0.005 ? "" : v < 0 ? "loss" : "gain";
export const dateLabel = (s: string) =>
  new Date(s).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
export function Table({
  title,
  heads,
  rows,
  left = 1,
}: {
  title: string;
  heads: ReactNode[];
  rows: ReactNode[][];
  left?: number;
}) {
  return (
    <div className="scroll" tabIndex={0} role="region" aria-label={title}>
      <table aria-label={title}>
        <thead>
          <tr>
            {heads.map((h, i) => (
              <th key={i} className={i < left ? "left" : ""}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {r.map((v, j) => (
                <td key={j} className={j < left ? "left" : ""}>
                  {v}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
export function DetailToggle({
  kind,
  open,
  toggle,
}: {
  kind: string;
  open: boolean;
  toggle: () => void;
}) {
  return (
    <button
      type="button"
      className="detail-toggle"
      aria-expanded={open}
      aria-controls={open ? kind + "-details" : undefined}
      onClick={toggle}
    >
      <ChevronDown size={16} />
      {open ? "Hide" : "View"} {kind} data
    </button>
  );
}
export function Csv({
  section,
  f,
  city,
}: {
  section: string;
  f: Filters;
  city?: string;
}) {
  return (
    <a
      download
      href={
        "/api/export/" +
        section +
        "?" +
        new URLSearchParams({ ...f, ...(city ? { inspect_city: city } : {}) })
      }
    >
      <Download size={15} /> CSV
    </a>
  );
}
export function Lines({ rows }: { rows: [string, number | null, boolean?][] }) {
  return (
    <div className="lines">
      {rows.map(([k, v, total]) => (
        <div key={k} className={total ? "sum" : ""}>
          <span>{k}</span>
          <strong className={total ? tone(v) : ""}>{money(v)}</strong>
        </div>
      ))}
    </div>
  );
}
