import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Scale, ChartLine, Users, ClipboardList } from "lucide-react";
import { ExperimentPlot } from "./Charts";
import {
  api,
  dateLabel,
  dec,
  DetailToggle,
  money,
  num,
  Table,
  type Models,
} from "./shared";
import "./experiment.css";

type Result = Models["Experiment"];
type Effect = Models["Effect"];
const arms = [
  <span className="moon">Free delivery</span>,
  <span className="sun">Control</span>,
];
const signed = (n: number, places = 4) =>
  (n > 0 ? "+" : "") + n.toFixed(places);
const lift = (n: number | null) => (n == null ? "—" : signed(n, 2) + "%");
const probability = (n: number) => (n < 0.001 ? "< 0.001" : n.toFixed(4));
const pText = (n: number) => (n < 0.001 ? "p " : "p = ") + probability(n);
const rate = (n: number) => dec(n * 100) + "%";
const interval = (lo: number, hi: number, places = 4) =>
  lo.toFixed(places) + " to " + hi.toFixed(places);
const amount = (n: number) => (n > 0 ? "+" : "") + money(n);

function Summary({ d }: { d: Result }) {
  const s = d.split,
    [orders, conversion] = d.effects;
  return (
    <>
      <div className="row">
        <h1>Experiment Lab</h1>
        <small>
          {dateLabel(d.start_date)} – {dateLabel(d.end_date)}{" "}
          {d.end_date.slice(0, 4)} · All cities · 00:00–03:59 IST
        </small>
      </div>
      <div className="pair top">
        <section className="cohorts">
          <h2>
            <Users size={20} /> Free delivery at night
          </h2>
          <Table
            title="Assigned groups"
            heads={[
              "Group",
              "Assigned users",
              "Night orders",
              "Conversion",
              "Orders / user",
            ]}
            rows={[
              [
                <b className="moon">Free delivery</b>,
                num(s.free_delivery_n),
                num(d.treatment_orders),
                rate(conversion.treatment),
                orders.treatment.toFixed(6),
              ],
              [
                <b className="sun">Control</b>,
                num(s.control_n),
                num(d.control_orders),
                rate(conversion.control),
                orders.control.toFixed(6),
              ],
            ]}
          />
          <small>
            Intention to treat includes all {num(s.total_assigned_users)}{" "}
            assigned users, even those with zero orders. Conversion means at
            least one delivered order in the period.
          </small>
        </section>
        <section className="signals primary-effect">
          <h2>Night orders per assigned user</h2>
          <div className="stats">
            <div>
              <small>Relative lift</small>
              <b className="moon">{lift(orders.lift_pct)}</b>
              <small>95% CI {interval(d.lift_low, d.lift_high, 2)}%</small>
            </div>
            <div>
              <small>Absolute difference</small>
              <b>{signed(orders.difference, 6)}</b>
              <small>95% CI {interval(orders.low, orders.high, 6)}</small>
            </div>
          </div>
          <p>
            <b>
              {orders.p_value < 0.05
                ? "Statistically significant"
                : "Inconclusive"}{" "}
              at 5%
            </b>{" "}
            · Two-sided Welch test · {pText(orders.p_value)}
          </p>
        </section>
      </div>
    </>
  );
}

function Weekly({ panel }: { panel: Models["Panel"] }) {
  const [open, toggle] = useState(false);
  const { weekly_metrics: weeks, novelty_diagnostics: n } = panel,
    last = weeks[7];
  return (
    <section>
      <div className="weekly-effect">
        <div>
          <h2>
            <ChartLine size={21} /> Weekly treatment effect
          </h2>
          <div className="legend">
            <span>Extra night orders per assigned user</span>
            <span className="band">95% CI</span>
          </div>
          <ExperimentPlot weeks={weeks} />
          <small>
            Pointwise intervals from {num(panel.bootstrap_n_resamples)} joint
            bootstrap samples. Each sampled customer keeps all eight weeks
            together, including inactive weeks.
          </small>
        </div>
        <aside>
          <h3>
            {n.late_minus_early_cluster_boot_ci_high < 0
              ? "The lift was smaller in weeks 5–8"
              : "Early versus late effect"}
          </h3>
          <small>Average difference per user per week</small>
          <div className="stats">
            <div>
              <small>Weeks 1–4</small>
              <b>{signed(n.early_avg_diff_orders_per_user_per_week, 6)}</b>
            </div>
            <div>
              <small>Weeks 5–8</small>
              <b>{signed(n.late_avg_diff_orders_per_user_per_week, 6)}</b>
            </div>
          </div>
          <p>
            Late minus early{" "}
            <b>{signed(n.late_minus_early_diff_in_effect, 6)}</b>
            <br />
            95% CI{" "}
            {interval(
              n.late_minus_early_cluster_boot_ci_low,
              n.late_minus_early_cluster_boot_ci_high,
              6,
            )}{" "}
            · {pText(n.late_minus_early_p_value)}
          </p>
          <p>
            The week 8 difference was{" "}
            <b>{signed(last.abs_diff_orders_per_user, 6)}</b> orders per user
            (95% CI {interval(last.boot_diff_ci_low, last.boot_diff_ci_high, 6)}
            ).{" "}
            {last.boot_diff_ci_low <= 0 &&
              last.boot_diff_ci_high >= 0 &&
              "The interval includes zero and allows a small effect in either direction."}
          </p>
          <small>Eight weeks cannot establish lasting habit formation.</small>
        </aside>
      </div>
      <DetailToggle
        kind="experiment"
        open={open}
        toggle={() => toggle(!open)}
      />
      {open && (
        <div id="experiment-details">
          <Table
            title="Weekly treatment estimates"
            heads={["Week", ...arms, "Difference", "Lift", "95% CI"]}
            rows={weeks.map((w) => [
              w.exp_week,
              w.free_delivery_orders_per_user.toFixed(6),
              w.control_orders_per_user.toFixed(6),
              signed(w.abs_diff_orders_per_user, 6),
              lift(w.lift_pct),
              interval(w.boot_diff_ci_low, w.boot_diff_ci_high, 6),
            ])}
          />
          <small>
            Customer-clustered treatment × week slope{" "}
            {signed(n.linear_treat_x_week_slope, 6)} per week ·{" "}
            {pText(n.linear_treat_x_week_p_value)}. The early versus late test
            compares each customer’s change using Welch’s test.
          </small>
        </div>
      )}
    </section>
  );
}

function effectRow(r: Effect) {
  const binary = r.metric === "Conversion",
    orders = r.metric === "Orders / user";
  const group = binary ? rate : orders ? (n: number) => n.toFixed(6) : money;
  const change = binary
    ? (n: number) => signed(n * 100, 3) + " pp"
    : orders
      ? (n: number) => signed(n, 6)
      : amount;
  return [
    <>
      <small>{r.scope}</small> {r.metric}
    </>,
    <span className="moon">{group(r.treatment)}</span>,
    <span className="sun">{group(r.control)}</span>,
    <b>{change(r.difference)}</b>,
    lift(r.lift_pct),
    change(r.low) + " to " + change(r.high),
    probability(r.p_value),
    r.holm_p == null ? "—" : probability(r.holm_p),
  ];
}
function Comparison({ d }: { d: Result }) {
  return (
    <section className="effects">
      <h2>
        <Scale size={21} /> Treatment effects
      </h2>
      <small>
        Free delivery minus control across eight weeks. Overall includes day and
        night. Differences use unrounded values. Conversion differences are in
        percentage points (pp).
        <span className="scroll-hint">
          {" "}
          Scroll across for intervals and p-values.
        </span>
      </small>
      <Table
        title="Treatment effects"
        heads={[
          "Metric",
          ...arms,
          "Difference",
          "Relative",
          "95% CI for difference",
          "p-value",
          "Holm p",
        ]}
        rows={d.effects.map(effectRow)}
      />
      <small>
        <b>Inference</b> · Conversion uses Newcombe intervals and two-proportion
        z-tests. Other intervals resample customers. Means use Welch tests. Holm
        p adjusts secondary tests for multiple comparisons. Intervals are
        unadjusted.
      </small>
      <small>
        <b>Conditional AOV</b> · Gross basket value per delivered order uses
        ordering customers only, with a cluster-bootstrap Wald test. The offer
        may change who orders, so this diagnostic is subject to selection
        effects.
      </small>
      <small>
        <b>Variable contribution margin (CM)</b> · The official calculation
        excludes shared fixed store costs from both groups. Allocating overhead
        by order would charge more to the higher-volume group.
      </small>
    </section>
  );
}

function Audit({ d }: { d: Result }) {
  const s = d.split;
  const mismatch = s.srm_detected || s.by_city.some((c) => c.srm_detected);
  const largest = Math.max(...d.baseline.map((m) => Math.abs(m.smd)));
  const conversion = d.baseline.find((m) => m.metric === "pre_converted")!;
  return (
    <section>
      <h2>
        <ClipboardList size={21} /> Randomization audit
      </h2>
      <div className="audit">
        <div>
          <h3>Assignment balance</h3>
          <p>
            {dec(s.free_delivery_share_pct)}% were assigned to free delivery.{" "}
            {mismatch
              ? "Sample ratio mismatch detected"
              : "No sample ratio mismatch detected overall or by city"}{" "}
            against {s.expected_split} (χ², α = {s.alpha}).
          </p>
          <Table
            title="Sample ratio mismatch"
            heads={["Location", ...arms, "SRM p"]}
            rows={[{ ...s, city: "All cities" }, ...s.by_city].map((c) => [
              c.city,
              num(c.free_delivery_n),
              num(c.control_n),
              probability(c.p_value),
            ])}
          />
          <small>
            City composition χ² {pText(d.city_mix_p)}.{" "}
            {d.tenure
              ? "Mean account age at assignment from DuckDB was " +
                dec(d.tenure.free_delivery_days) +
                " days versus " +
                dec(d.tenure.control_days) +
                " days (descriptive only)."
              : "Account age unavailable."}
          </small>
        </div>
        <div>
          <h3>Eight weeks before launch</h3>
          <p>
            The largest absolute standardized mean difference (SMD) was{" "}
            {largest.toFixed(4)}, {largest < 0.1 ? "below" : "at or above"} the
            0.10 threshold. Prior conversion differed by{" "}
            {signed(
              (conversion.free_delivery_mean - conversion.control_mean) * 100,
              2,
            )}{" "}
            pp ({pText(conversion.welch_p_value)}).
          </p>
          <Table
            title="Pre-launch balance"
            heads={["Per user", ...arms, "SMD", "Welch p"]}
            rows={d.baseline.map((m) => {
              const show =
                m.metric === "pre_converted"
                  ? rate
                  : m.metric === "pre_orders"
                    ? (n: number) => n.toFixed(4)
                    : money;
              return [
                m.label
                  .replace("Pre-treatment ", "")
                  .split(" per user")[0]
                  .replace("ordering rate (binary)", "conversion"),
                show(m.free_delivery_mean),
                show(m.control_mean),
                m.smd.toFixed(4),
                probability(m.welch_p_value),
              ];
            })}
          />
          <small>
            These historical checks cover observed characteristics only. Small
            differences do not prove perfect randomization.
          </small>
        </div>
      </div>
    </section>
  );
}

function Decision({ d }: { d: Result }) {
  const [orders, conversion, night, aov, , , overall, overallAov] = d.effects;
  const verdict = (r: Effect) =>
    (r.holm_p ?? r.p_value) >= 0.05
      ? "showed no clear change"
      : r.difference > 0
        ? "rose"
        : "fell";
  return (
    <section className="decision">
      <h2>What this means for the offer</h2>
      <p>
        Night orders per user {verdict(orders)} ({lift(orders.lift_pct)}), while
        conversion {verdict(conversion)}.{" "}
        {aov.p_value >= 0.05 && overallAov.p_value >= 0.05
          ? "Neither basket comparison showed a clear difference"
          : "Conditional basket differences"}{" "}
        ({amount(aov.difference)} at night, {amount(overallAov.difference)}{" "}
        overall).
      </p>
      <p>
        Variable contribution per assigned user {verdict(night)} at night (
        <b>{amount(night.difference)}</b>). The overall estimate was{" "}
        {amount(overall.difference)} and {verdict(overall)} after Holm
        adjustment ({pText(overall.holm_p!)}).
      </p>
      <p>
        <b>CFO</b> · Require incremental contribution to cover the subsidy
        before a broad rollout. <b>Growth</b> · Test a minimum basket threshold
        against a holdout and track purchases after the offer ends.
      </p>
    </section>
  );
}

export default function ExperimentLab() {
  const q = useQuery({
    queryKey: ["experiment"],
    queryFn: ({ signal }) => api<Result>("experiment", signal),
    staleTime: 30000,
    retry: false,
  });
  if (q.isPending) return <main role="status">Loading experiment…</main>;
  if (q.isError || !q.data)
    return (
      <main>
        <section role="alert">
          <h1>Experiment Lab</h1>
          <p>{q.error?.message ?? "Experiment data unavailable."}</p>
          <button className="primary" onClick={() => q.refetch()}>
            Retry
          </button>
        </section>
      </main>
    );
  const d = q.data;
  return (
    <main className="lab">
      <Summary d={d} />
      <Weekly panel={d.panel} />
      <Comparison d={d} />
      <Decision d={d} />
      <Audit d={d} />
      <details>
        <summary>Source and reproducibility</summary>
        <p>
          Phase 2 · reports/experiment_report.json · SHA-256{" "}
          <code>{d.report_sha256}</code>
        </p>
        <p>
          Primary bootstrap and permutation seed {d.bootstrap_seed} ·{" "}
          {num(d.bootstrap_n_resamples)} resamples ·{" "}
          {num(d.permutation_n_resamples)} permutations (
          {pText(d.permutation_p_value)}). Weekly panel of{" "}
          {num(d.panel.panel_rows)} customer-weeks · seed{" "}
          {d.panel.bootstrap_seed}.
        </p>
      </details>
    </main>
  );
}
