"""Aggregate-only bonus views, independent of the database and FastAPI."""
import plotly.graph_objects as go
import streamlit as st

from app.components.charts import render_chart
from app.components.tables import count, table
from app.components.theme import PALETTE, render_page_header, render_section_header
from src.demand_view import load_demand


def interval(e):
    return f"{e.value:+.3f} ({e.low:+.3f} to {e.high:+.3f})"


def relative(p):
    return "—" if p is None else f"{p:+.2f}%"


try:
    data = load_demand()
except (ValueError, OSError):
    st.error("Demand report unavailable. Restore the verified snapshot.")
    st.stop()

render_page_header("Demand Insights", "All cities · Delivered orders · IST")
customers, forecast = st.tabs(["Customer Behaviour", "Demand Forecast"])
with customers:
    b = data.behaviour
    render_section_header("Do night users order more during the day too?")
    st.markdown(f"**No clear difference.** The post-launch gap was {b.post_gap.value:+.3f} "
                f"daytime orders per customer ({relative(b.post_gap_pct)}).")
    st.caption("Night users had at least one delivered order from 00:00 to 03:59 IST after launch. "
               "Both 56-day windows include customers with zero daytime orders.")
    groups = [("Night users", b.night), ("No night orders", b.other)]
    fig = go.Figure()
    for (name, group), color in zip(groups, ("primary", "positive")):
        fig.add_bar(name=name, x=["3 Aug – 27 Sep", "28 Sep – 22 Nov"],
                    y=[group.pre.value, group.post.value], marker_color=PALETTE[color],
                    hovertemplate="%{y:.3f} orders per customer")
    fig.update_layout(barmode="group")
    render_chart(fig, key="daytime_frequency")
    table("Daytime orders per customer", ["Cohort", "Customers", "Pre", "Post", "Change (95% CI)", "Relative"],
          [[name, count(g.customers), f"{g.pre.value:.3f}", f"{g.post.value:.3f}",
            interval(g.change), relative(g.change_pct)] for name, g in groups], numeric={1, 2, 3, 4, 5})
    st.write(f"Night users minus other customers, with 95% intervals. Before launch {interval(b.pre_gap)} "
             f"({relative(b.pre_gap_pct)}), after launch {interval(b.post_gap)}. "
             f"Descriptive difference-in-differences {interval(b.did)}.")
    st.caption("Customers self-selected into night ordering. These differences cannot establish causation "
               "or habit formation. Change intervals use paired customer observations.")

with forecast:
    f = data.forecast
    network = f.series[0]
    render_section_header("Night deliveries", "23 Nov – 20 Dec 2026")
    st.markdown(f"**{count(network.total.orders)} expected orders** · Approximate 95% prediction interval "
                f"{count(network.total.low)} to {count(network.total.high)}.")
    fig = go.Figure()
    fig.add_scatter(x=f.observed_weeks, y=network.history, name="Observed",
                    line=dict(color=PALETTE["primary"]), mode="lines+markers")
    fig.add_scatter(x=[f.observed_weeks[-1], *f.dates[::7]],
                    y=[network.history[-1], *[w.orders for w in network.weeks]], name="Forecast",
                    line=dict(color=PALETTE["positive"], dash="dash"), mode="lines+markers")
    render_chart(fig, key="projected_demand")
    table("Weekly night demand", ["Week of", *[s.name for s in f.series], "Network 95% interval"],
          [[d.strftime("%d %b"), *[count(s.weeks[i].orders) for s in f.series],
            f"{count(network.weeks[i].low)} – {count(network.weeks[i].high)}"]
           for i, d in enumerate(f.dates[::7])], numeric=set(range(1, 7)))
    st.write(f"Selected by network daily WAPE across {len(f.cutoffs)} rolling cutoffs · {f.selected}")
    table("Daily network backtests", ["Model", "MAE", "WAPE"],
          [[s.model, f"{s.mae:.2f}", f"{s.wape_pct:.2f}%"] for s in network.scores], numeric={1, 2})
    st.caption("Only eight observed weeks. Overlapping test windows limit validation. Prediction ranges "
               "assume independent weekly errors and a stable trend. Changes in fees or coverage can move "
               "demand outside these ranges.")
