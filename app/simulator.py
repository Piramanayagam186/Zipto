"""Interactive night trading scenarios backed by the Phase 2 financial engine."""

from math import ceil

import numpy as np
import plotly.graph_objects as go
import streamlit as st

from app.components.charts import render_chart
from app.components.financial import render_contribution, render_receipt
from app.components.tables import table
from app.components.theme import PALETTE, fmt_inr, render_page_header, render_section_header
from app.data import database_revision, filter_metadata, simulator_baseline
from src.dashboard_data import FilterMetadata
from src.unit_economics import compute_break_even, compute_cm_per_order


ASSUMPTIONS = (
    ("orders_per_store_night", "Orders per store-night", 0.0, 1.0),
    ("avg_gmv", "Gross basket value per order (₹)", 0.0, 5.0),
    ("avg_discount", "Flat discount per order (₹)", 0.0, 1.0),
    ("avg_delivery_fee", "Delivery fee per order (₹)", 0.0, 1.0),
    ("avg_rider_cost", "Rider cost per order (₹)", 0.0, 1.0),
    ("packaging_cost", "Packaging cost per order (₹)", 0.0, 1.0),
    ("fixed_store_night_cost", "Fixed cost per store-night (₹)", 0.0, 50.0),
)
_VOLUME = "scenario_orders_per_store_night"
_SLIDER = "scenario_volume_slider"


def _reset_scenario(baseline: dict) -> None:
    for field, *_ in ASSUMPTIONS:
        st.session_state[f"scenario_{field}"] = baseline[field]
    st.session_state.scenario_margin_pct = 100 * baseline["gross_margin_pct"]
    st.session_state.scenario_refunds = False
    st.session_state[_SLIDER] = round(baseline["orders_per_store_night"], 2)


def _sync_volume(source: str, target: str) -> None:
    value = st.session_state[source]
    if value is not None:
        st.session_state[target] = round(float(value), 2)


def _volume_controls(baseline: dict) -> float | None:
    observed = baseline["orders_per_store_night"]
    volume = st.session_state.get(_VOLUME, observed)
    high = float(max(80, ceil(max(observed * 2, volume or 0) / 10) * 10))
    slider, exact = st.columns([2, 1])
    slider.slider(
        "Orders per store-night", min_value=0.0, max_value=high,
        value=None if _SLIDER in st.session_state else round(observed, 2), step=0.01,
        key=_SLIDER, on_change=_sync_volume, args=(_SLIDER, _VOLUME),
    )
    return exact.number_input(
        "Exact orders", min_value=0.0, value=None if _VOLUME in st.session_state else observed,
        step=1.0, format="%.2f", key=_VOLUME, on_change=_sync_volume, args=(_VOLUME, _SLIDER),
        help="Orders per store-night may be fractional when modeled as an average.",
    )


def _scenario_inputs(baseline: dict) -> tuple[dict, bool]:
    render_section_header("Scenario assumptions")
    st.button("Reset to observed baseline", key="reset_scenario", on_click=_reset_scenario, args=(baseline,))
    values = {"orders_per_store_night": _volume_controls(baseline)}
    columns = st.columns(2)
    for index, (key, label, minimum, step) in enumerate(ASSUMPTIONS[1:4]):
        values[key] = columns[index % 2].number_input(
            label, min_value=minimum, value=None if f"scenario_{key}" in st.session_state else baseline[key],
            step=step, format="%.2f", key=f"scenario_{key}",
        )
    with st.expander("Advanced assumptions"):
        advanced = st.columns(2)
        for index, (key, label, minimum, step) in enumerate(ASSUMPTIONS[4:]):
            values[key] = advanced[index % 2].number_input(
                label, min_value=minimum, value=None if f"scenario_{key}" in st.session_state else baseline[key],
                step=step, format="%.2f", key=f"scenario_{key}",
            )
        margin = advanced[1].number_input(
            "Merchandise gross margin (%)", min_value=0.01, max_value=100.0,
            value=None if "scenario_margin_pct" in st.session_state else 100 * baseline["gross_margin_pct"],
            step=0.1, format="%.2f", key="scenario_margin_pct",
        )
        refund_adjusted = st.toggle(
            "Apply observed refunds", key="scenario_refunds",
            help="Uses average refunded GMV per order from the observed baseline.",
        )
        values["gross_margin_pct"] = margin / 100 if margin is not None else None
        values["avg_refunded_gmv"] = baseline["avg_refunded_gmv"] if refund_adjusted else 0.0
        if refund_adjusted:
            st.caption(f"Observed refunded GMV averages {fmt_inr(baseline['avg_refunded_gmv'])} per night order.")
    return values, refund_adjusted


def _margin_status(margin: float) -> str:
    if abs(margin) < 1e-8:
        return "At break-even"
    return "Above break-even" if margin > 0 else "Below break-even"


def _volume_chart(values: dict, margin: float, break_even: float | None, observed: float) -> None:
    render_section_header("Contribution as order volume changes", "Scenario costs held constant")
    orders = values["orders_per_store_night"]
    marks = [orders, observed]
    if break_even and break_even <= max(marks) * 6:
        marks.append(break_even)
    lower = max(0.001, min(marks) * 0.5)
    upper = max(marks) * 1.35
    volumes = sorted(set(np.linspace(lower, upper, 64)).union(marks))
    curve = [
        compute_cm_per_order(**(values | {"orders_per_store_night": volume}))
        for volume in volumes
    ]
    hover = (
        "<b>%{customdata[0]}</b><br>Orders per store-night: %{x:,.2f}"
        "<br>Contribution per order: %{customdata[1]}<br>Status: %{customdata[2]}<extra></extra>"
    )
    figure = go.Figure(go.Scatter(
        x=volumes, y=curve, mode="lines", showlegend=False,
        line=dict(color=PALETTE["primary"], width=3),
        customdata=[["Modeled volume", fmt_inr(cm), _margin_status(cm)] for cm in curve],
        hovertemplate=hover,
    ))
    at_observed = compute_cm_per_order(**(values | {"orders_per_store_night": observed}))
    points = [
        ("Observed volume", observed, at_observed, "circle-open"),
        ("Scenario volume", orders, margin, "diamond"),
    ]
    if break_even and lower <= break_even <= upper:
        points.append(("Break-even", break_even, 0.0, "circle"))
    for label, volume, cm, symbol in points:
        hover_label = "Observed volume at scenario costs" if label == "Observed volume" else label
        figure.add_scatter(
            x=[volume], y=[cm], mode="markers", name=label,
            marker={"symbol": symbol, "size": 15 if symbol == "circle-open" else 9, "color": PALETTE["plum"],
                    "line": {"width": 1.7, "color": PALETTE["plum"]}},
            customdata=[[hover_label, fmt_inr(cm), _margin_status(cm)]], hovertemplate=hover,
        )
    figure.update_xaxes(title="Orders per store-night", nticks=6)
    figure.update_yaxes(title="Contribution per order (₹)", zeroline=True, nticks=5)
    render_chart(figure, key="scenario_volume_curve")
    if break_even and break_even > upper:
        st.caption(f"Break-even at {break_even:,.2f} orders per store-night is beyond the plotted range.")
    view = st.expander("View curve data", key="scenario_curve_data", on_change="rerun")
    if view.open:
        with view:
            table(
                "Scenario volume chart data", ["Series", "Orders / store-night", "Contribution / order", "Status"],
                [(label, f"{volume:,.2f}", fmt_inr(cm, signed=True), _margin_status(cm))
                 for label, volume, cm, _ in points]
                + [("Modeled volume", f"{volume:,.2f}", fmt_inr(cm, signed=True), _margin_status(cm))
                   for volume, cm in zip(volumes[::8], curve[::8])],
                numeric={1, 2},
            )


def _thresholds(results: dict, *, has_volume: bool, orders: float | None) -> None:
    render_section_header("Ways to reach break-even", "Change one assumption at a time")
    fee = results["breakeven_delivery_fee_inr"]
    rider = results["breakeven_rider_cost_inr"]
    rows = [
        ("Orders per store-night", "Unreachable" if orders is None else f"{orders:,.2f}"),
        ("Minimum whole orders", "Unreachable" if orders is None else f"{ceil(orders):,}"),
    ]
    if has_volume:
        rows.extend([
            ("Gross basket value per order", fmt_inr(results["breakeven_aov_inr"])),
            ("Delivery fee per order", fmt_inr(fee)),
            ("Maximum rider cost per order", fmt_inr(rider)),
        ])
    table("Scenario break-even thresholds", ("Input", "Threshold"), rows, numeric={1})
    if orders is None:
        st.caption("Variable contribution is zero or negative. More orders alone cannot reach break-even.")
    if not has_volume:
        st.caption("Basket, fee and rider-cost thresholds require a positive order volume.")
    elif fee < 0:
        st.caption("A zero delivery fee already covers costs at the selected volume and other assumptions.")
    if has_volume and rider < 0:
        st.caption("The scenario needs other changes to break even, even with zero rider cost.")


def render_simulator(metadata: FilterMetadata) -> None:
    render_page_header("Break-even Simulator", "Explore which assumptions bring a night shift to break-even.")
    scope, observed = st.columns([1, 3])
    city = scope.selectbox(
        "Baseline city", ("All cities", *metadata.cities), key="scenario_city",
    )
    revision = database_revision()
    baseline = simulator_baseline(city, revision)
    if not baseline["delivered_orders"] or not baseline["store_night_records"]:
        st.info(f"{city} has no observed night orders or operating shifts for a simulator baseline.")
        return
    baseline_key = (city, revision)
    previous = st.session_state.get("scenario_observed_scope")
    if previous is not None and previous != baseline_key:
        _reset_scenario(baseline)
    st.session_state.scenario_observed_scope = baseline_key
    with observed:
        render_section_header("Observed baseline", f"{metadata.operating_min_date:%d %b}–{metadata.operating_max_date:%d %b %Y} IST")
        st.caption(
            f"{baseline['delivered_orders']:,} delivered night orders across {baseline['store_night_records']:,} store-nights"
            f" · {baseline['orders_per_store_night']:.2f} orders per store-night"
        )
    _scenario_workbench(baseline)


@st.fragment
def _scenario_workbench(baseline: dict) -> None:
    title = st.container()
    with st.container(key="scenario_workbench"):
        input_column, output_column = st.columns([1, 1.15], gap="medium")
        with input_column:
            values, adjusted = _scenario_inputs(baseline)
        if any(value is None for value in values.values()):
            output_column.info("Enter a value for each assumption to calculate the scenario.")
            return
        _render_scenario(title, input_column, output_column, baseline, values, adjusted)


def _render_scenario(title, input_column, output_column, baseline: dict, values: dict, adjusted: bool) -> None:
    definition = "refund_adjusted_sensitivity" if adjusted else "official_cost_sheet"
    order_volume = values["orders_per_store_night"]
    fixed = values["fixed_store_night_cost"]
    # The volume threshold is independent of the current order volume.
    observed_volume = baseline["orders_per_store_night"]
    reference = values if order_volume else values | {"orders_per_store_night": observed_volume}
    results = compute_break_even(**reference, definition_label=definition)
    variable = compute_cm_per_order(**(values | {"fixed_store_night_cost": 0.0}))
    break_even = fixed / variable if results["orders_breakeven_reachable"] else None
    baseline_cm = baseline["current_cm_refund_adj_per_order" if adjusted else "current_cm_official_per_order"]
    label = "Refund-adjusted contribution per order" if adjusted else "Official contribution per order"
    exact_cm = compute_cm_per_order(**values) if order_volume else None
    margin = results["current_cm_per_order_inr"] if order_volume else None
    shift_cm = exact_cm * order_volume if exact_cm is not None else -fixed
    if margin is None:
        status = "Zero orders per store-night"
    elif abs(margin) < 0.005:
        status = "At break-even"
    else:
        status = "Above break-even" if margin > 0 else "Below break-even"
    title_detail = (
        f"Simulated {fmt_inr(shift_cm)} per store-night. Observed {fmt_inr(baseline_cm)} per order"
    )
    if exact_cm is not None:
        title_detail += f" · {fmt_inr(exact_cm - baseline_cm, signed=True)} simulated change per order"
    with title:
        render_contribution(label, margin, status, title_detail)
        volume_summary = f"Observed volume {observed_volume:,.2f} · Scenario volume {order_volume:,.2f}"
        if break_even is not None:
            gap = break_even - order_volume
            outcome = f"{abs(gap):,.2f} below target" if gap > 0.005 else f"{abs(gap):,.2f} above target" if gap < -0.005 else "at target"
            volume_summary += f" · Target {break_even:,.2f} orders per store-night ({outcome})"
        else:
            volume_summary += " · Volume alone cannot reach break-even"
        st.caption(volume_summary)
    with input_column:
        receipt_lines = (
            [
                ("Variable contribution", results["current_variable_cm_per_order_inr"], ""),
                ("Fixed overnight cost", -results["current_fixed_cost_per_order_inr"], ""),
                (label, margin, "total"),
            ]
            if order_volume else [
                ("Variable contribution", 0.0, ""),
                ("Fixed overnight cost", -fixed, ""),
                ("Contribution per store-night", shift_cm, "total"),
            ]
        )
        units = "Per order" if order_volume else "Per store-night"
        render_receipt(
            "Zippto · Scenario receipt",
            f"{order_volume:,.2f} orders per store-night · {units} · INR",
            receipt_lines,
            "Refund-adjusted sensitivity" if adjusted else "Official cost-sheet definition with scenario inputs.",
        )
    with output_column:
        _thresholds(results, has_volume=bool(order_volume), orders=break_even)
        if exact_cm is not None:
            _volume_chart(values, exact_cm, break_even, observed_volume)


if __name__ == "__main__":
    render_simulator(filter_metadata(database_revision()))
