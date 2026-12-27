"""Report-backed experiment readout, independent of the API and Overview scope."""
import plotly.graph_objects as go
import streamlit as st

from app.components.charts import render_chart
from app.components.tables import count, table
from app.components.theme import PALETTE, fmt_inr, render_page_header, render_section_header
from src.experiment_view import Effect, ReportUnavailable, load_experiment


def p_value(p: float) -> str:
    return "< 0.001" if p < .001 else f"{p:.4f}"


def lift(p: float | None) -> str:
    return "—" if p is None else f"{p:+.2f}%"


def effect_row(row: Effect) -> list[str]:
    def fmt(n: float, difference=False) -> str:
        if row.metric == "Conversion":
            return f"{n * 100:+.3f} pp" if difference else f"{n:.2%}"
        if row.metric == "Orders / user":
            return f"{n:+.6f}" if difference else f"{n:.6f}"
        return fmt_inr(n, signed=difference)

    return [f"{row.scope} · {row.metric}", fmt(row.treatment), fmt(row.control), fmt(row.difference, True),
            lift(row.lift_pct), f"{fmt(row.low, True)} to {fmt(row.high, True)}", p_value(row.p_value),
            p_value(row.holm_p) if row.holm_p is not None else "—"]


try:
    d = load_experiment()
except ReportUnavailable as exc:
    st.error(str(exc))
    if st.button("Retry"):
        st.rerun()
    st.stop()

s = d.split
orders, conversion, night_cm, night_aov, _, _, total_cm, total_aov = d.effects
render_page_header("Experiment Lab", f"{d.start_date:%d %b} – {d.end_date:%d %b %Y} · All cities · Night 00:00–03:59 IST")
with st.container(border=True):
    render_section_header("Free delivery at night", f"{count(s.total_assigned_users)} assigned users")
    table("Experiment summary", ["Group", "Assigned", "Night deliveries", "Conversion", "Orders / user"], [
        ["Free delivery", count(s.free_delivery_n), count(d.treatment_orders),
         f"{conversion.treatment:.2%}", f"{orders.treatment:.6f}"],
        ["Control", count(s.control_n), count(d.control_orders),
         f"{conversion.control:.2%}", f"{orders.control:.6f}"],
    ], numeric={1, 2, 3, 4})
    status = "Statistically significant" if orders.p_value < .05 else "Inconclusive"
    st.markdown(f"**{lift(orders.lift_pct)} lift** · {orders.difference:+.6f} night orders per assigned user "
                f"(95% CI {orders.low:.6f} to {orders.high:.6f}). {status} at 5% (Welch p {p_value(orders.p_value)}).")
    st.caption("Intention to treat includes every assigned user, including those with zero orders. "
               "Conversion means at least one delivered order.")

with st.container(border=True):
    render_section_header("Weekly treatment effect", "Night orders per assigned user")
    weeks = d.panel.weekly_metrics
    x = [w.exp_week for w in weeks]
    fig = go.Figure()
    for bound in ("boot_diff_ci_low", "boot_diff_ci_high"):
        upper = bound == "boot_diff_ci_high"
        fig.add_scatter(x=x, y=[getattr(w, bound) for w in weeks], mode="lines",
                        line=dict(width=0), fill="tonexty" if upper else None, fillcolor=PALETTE["lavender"],
                        name="95% CI", showlegend=upper, hoverinfo="skip")
    fig.add_scatter(x=x, y=[w.abs_diff_orders_per_user for w in weeks], name="Free delivery minus control",
                    mode="lines+markers", line=dict(color=PALETTE["primary"], width=3),
                    customdata=[[w.boot_diff_ci_low, w.boot_diff_ci_high] for w in weeks],
                    hovertemplate="Week %{x} · %{y:.6f}<br>95% CI %{customdata[0]:.6f} to %{customdata[1]:.6f}<extra></extra>")
    fig.update_xaxes(dtick=1, tickprefix="W")
    fig.add_hline(y=0, line_color=PALETTE["muted"], line_width=1)
    render_chart(fig, key="experiment_weeks", height=305)
    n = d.panel.novelty_diagnostics
    st.write(f"Average weekly difference was {n.early_avg_diff_orders_per_user_per_week:+.6f} in weeks 1–4 "
             f"and {n.late_avg_diff_orders_per_user_per_week:+.6f} in weeks 5–8. "
             f"Late minus early was {n.late_minus_early_diff_in_effect:+.6f} "
             f"(95% CI {n.late_minus_early_cluster_boot_ci_low:.6f} to {n.late_minus_early_cluster_boot_ci_high:.6f}, "
             f"Welch p {p_value(n.late_minus_early_p_value)} on customer changes).")
    st.caption(f"Each of {count(d.panel.bootstrap_n_resamples)} joint bootstrap samples keeps all eight weeks "
               "together per customer. The bands show pointwise 95% intervals.")
    if weeks[-1].boot_diff_ci_low <= 0 <= weeks[-1].boot_diff_ci_high:
        st.caption("Week 8 allows small changes in either direction. Eight weeks cannot establish lasting habits.")

with st.container(border=True):
    render_section_header("Treatment effects", "Free delivery minus control")
    table("Treatment effects", ["Metric", "Free delivery", "Control", "Difference", "Relative", "95% CI",
                                "p-value", "Holm p"], map(effect_row, d.effects), numeric=set(range(1, 8)))
    st.caption("Overall includes day and night. Conversion uses Newcombe intervals and z-tests. "
               "Other intervals resample customers. Means use Welch tests. Holm adjusts secondary p-values only. "
               "Conditional AOV uses a cluster-bootstrap Wald test among ordering users. "
               "Selection effects make it diagnostic. Variable CM excludes shared fixed costs.")
    st.write(f"Conditional AOV differed by {fmt_inr(night_aov.difference, signed=True)} at night and "
             f"{fmt_inr(total_aov.difference, signed=True)} overall. Variable contribution changed by "
             f"{fmt_inr(night_cm.difference, signed=True)} per assigned user at night and "
             f"{fmt_inr(total_cm.difference, signed=True)} overall (Holm p {p_value(total_cm.holm_p)}).")
    st.markdown("**CFO** · Require a contribution gain before expanding the subsidy. "
                "**Growth** · Test a basket threshold with a holdout and measure purchases after the offer ends.")

with st.container(border=True):
    render_section_header("Randomization audit")
    mismatch = s.srm_detected or any(c.srm_detected for c in s.by_city)
    st.write(f"Free delivery share {s.free_delivery_share_pct:.2f}% against {s.expected_split}. "
             f"{'Sample ratio mismatch flagged' if mismatch else 'No sample ratio mismatch detected overall or by city'} "
             f"(α = {s.alpha}, overall p = {s.p_value:.4f}). City mix p = {d.city_mix_p:.4f}.")
    table("Historical balance", ["Before launch", "Free delivery", "Control", "SMD", "Welch p"],
          ([m.label, f"{m.free_delivery_mean:.4f}", f"{m.control_mean:.4f}", f"{m.smd:.4f}",
            p_value(m.welch_p_value)] for m in d.baseline), numeric={1, 2, 3, 4})
    st.caption("Check absolute standardized differences against 0.10. Small differences cannot prove perfect randomization.")
    if d.tenure:
        st.caption(f"Mean account age at assignment from DuckDB was {d.tenure.free_delivery_days:.2f} days "
                   f"versus {d.tenure.control_days:.2f} days.")
st.caption(f"Phase 2 · reports/experiment_report.json · SHA-256 {d.report_sha256[:12]}…")
