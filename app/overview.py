"""Executive Overview for delivered orders in the post-launch operating window."""

from datetime import timedelta
from html import escape

import pandas as pd
import streamlit as st

from app.components.charts import render_chart
from app.components.financial import render_contribution, render_receipt
from app.components.tables import count, percent, table
from app.components.theme import fmt_inr, fmt_inr_compact, render_page_header, render_section_header
from app.data import database_revision, filter_metadata, overview_data
from app.trading import allowed_periods, city_figure, hourly_figure, hourly_view, weekly_figure, weekly_view
from src.dashboard_data import (
    EXPERIMENT_GROUP_OPTIONS,
    HOUR_BAND_OPTIONS,
    FilterMetadata,
    FilterState,
)

_GROUP_NAMES = {"All users": "All users", "free_delivery": "Free delivery", "control": "Control"}
_SCOPE_KEY = "overview_applied_scope"


def _scope_widget_values(scope: FilterState) -> dict:
    return {
        "overview_city": scope.city, "overview_store": scope.store_id,
        "overview_dates": (scope.start_date, scope.end_date), "overview_hours": scope.hour_band,
        "overview_group": scope.experiment_group,
    }


def _reset_filters(defaults: FilterState) -> None:
    st.session_state.update(_scope_widget_values(defaults))
    st.session_state[_SCOPE_KEY] = defaults


def _drill_city(city: str) -> None:
    st.session_state.overview_city = city
    st.session_state.overview_store = "All stores"


def _scope_controls(metadata: FilterMetadata) -> FilterState | None:
    defaults = FilterState(start_date=metadata.operating_min_date, end_date=metadata.operating_max_date)
    applied = st.session_state.get(_SCOPE_KEY, defaults)
    for key, value in _scope_widget_values(applied).items():
        if key not in st.session_state:
            st.session_state[key] = value
    city_options = ("All cities", *metadata.cities)
    if st.session_state.overview_city not in city_options:
        st.session_state.overview_city = "All cities"

    with st.container(key="overview_filters"):
        city_control, store_control, date_control, reset_control = st.columns([1, 1, 1.55, 0.75])
        city = city_control.selectbox("City", city_options, key="overview_city")
        store_options = ("All stores", *metadata.stores_by_city.get(city, metadata.all_stores))
        if st.session_state.overview_store not in store_options:
            st.session_state.overview_store = "All stores"
        store = store_control.selectbox("Store", store_options, key="overview_store")
        dates = date_control.date_input(
            "Operating dates (IST)", value="today", min_value=metadata.operating_min_date,
            max_value=metadata.operating_max_date, format="DD/MM/YYYY", key="overview_dates",
        )
        reset_control.button("Reset filters", on_click=_reset_filters, args=(defaults,), key="overview_reset")
        with st.expander("Advanced filters"):
            hour, cohort = st.columns(2)
            hour_band = hour.selectbox("Hour band (IST)", HOUR_BAND_OPTIONS, key="overview_hours")
            group = cohort.selectbox("Experiment group", EXPERIMENT_GROUP_OPTIONS, format_func=_GROUP_NAMES.get, key="overview_group")
    if not isinstance(dates, tuple) or len(dates) != 2:
        return None
    scope = FilterState(
        city=city, store_id=store, start_date=dates[0], end_date=dates[1],
        hour_band=hour_band, experiment_group=group,
    )
    st.session_state[_SCOPE_KEY] = scope
    return scope


def _percentage(value: float | None) -> str:
    return "—" if value is None else f"{value:.1f}%"


def _kpi_strip(summary: dict) -> None:
    metrics = (
        ("Delivered orders", f"{summary['total_orders']:,}", "Active scope"),
        ("Net GMV", fmt_inr_compact(summary["total_net_gmv_inr"]), "Gross GMV less refunds"),
        ("Night order share", _percentage(summary["night_order_share_pct"]), f"{summary['night']['delivered_orders']:,} night orders"),
        ("Avg. basket value", fmt_inr(summary["total_aov_inr"]), "Gross GMV per order"),
        ("On-time delivery", _percentage(summary["total_on_time_pct"]), "Against order promises"),
        ("Night repeat rate", _percentage(summary["night_repeat_rate_pct"]), "2+ delivered night orders"),
    )
    cells = [
        f'<div class="no-kpi-cell"><dt class="no-kpi-label"><abbr title="{escape(context)}">{label}</abbr></dt>'
        f'<dd class="no-kpi-value">{value}<span class="no-kpi-sub">{context}</span></dd></div>'
        for label, value, context in metrics
    ]
    st.html(f'<dl class="no-kpi-strip" aria-label="Overview metrics">{"".join(cells)}</dl>')


@st.fragment
def _receipt(order: dict, fixed: bool, gross_margin_pct: float) -> None:
    period = order["bucket"].title()
    render_section_header("Financial receipt", period)
    n_orders = order["delivered_orders"]
    units = "Total"
    if n_orders:
        units = st.segmented_control(
            "Receipt units", ("Per order", "Total"), default="Per order",
            selection_mode="single", required=True, key="overview_receipt_units", label_visibility="collapsed",
        )
    divisor = n_orders if units == "Per order" else 1
    is_variable = period == "Night" and not fixed
    label = "Variable contribution" if is_variable else "Official contribution"
    note = "Official contribution excludes refunds."
    if is_variable:
        note = "Variable contribution excludes fixed store overhead and refunds."
    elif not n_orders and fixed:
        note = "Scheduled store-nights carry fixed cost even with zero deliveries."

    lines = [
        ("Gross basket value", order["gross_gmv_inr"] / divisor, ""),
        ("Order discounts", -order["discount_inr"] / divisor, ""),
        (f"Merchandise margin ({gross_margin_pct:.1%})", order["net_merch_official_inr"] / divisor, "sub"),
        ("Delivery fees", order["delivery_fee_inr"] / divisor, ""),
        ("Rider cost", -order["rider_cost_inr"] / divisor, ""),
        ("Packaging cost", -order["packaging_cost_inr"] / divisor, ""),
    ]
    if period == "Night" and fixed:
        lines.extend([
            ("Variable contribution", order["variable_cm_official_inr"] / divisor, "sub"),
            ("Fixed overnight cost", -order["fixed_night_cost_inr"] / divisor, ""),
        ])
    lines.append((label, order["total_cm_official_inr"] / divisor, "total"))
    if n_orders:
        lines.append(("Refund-adjusted sensitivity", order["total_cm_refund_adj_inr"] / divisor, "sub"))
    render_receipt(f"Zippto · {period} trading", f"{n_orders:,} delivered orders · {units} · INR", lines, note)


def _download(label: str, rows: pd.DataFrame, file_name: str) -> None:
    st.download_button(label, rows.to_csv(index=False).encode("utf-8-sig"), file_name, "text/csv", on_click="ignore")


@st.fragment
def _weekly_chart(weekly: pd.DataFrame, scope: FilterState, *, full_margin: bool) -> None:
    render_section_header("Weekly demand and contribution", "Weeks start Monday · IST")
    weeks = weekly_view(weekly, scope)
    if not weeks:
        st.caption("Weekly results are unavailable for this selection.")
        return
    periods = allowed_periods(scope)
    if len(periods) == 1:
        st.caption(f"{periods[0]} orders are in scope. The other period is excluded by the hour filter.")
    else:
        st.caption("Starts with night demand. Use the chart menu for both periods, night share, or contribution.")
    render_chart(weekly_figure(weeks, periods, full_margin), key="weekly_trading")
    detail = st.expander("View weekly data", key="weekly_data_detail", on_change="rerun")
    if detail.open:
        with detail:
            contribution = "Contribution" if full_margin else "Variable contribution"
            view = st.segmented_control("Weekly data metric", ("Orders", "Contribution"), default="Orders", required=True)
            show_money = view == "Contribution"
            headings = ["Week range"]
            headings.extend(f"{period} {contribution.lower() if show_money else 'orders'}" for period in periods)
            if not show_money and len(periods) == 2:
                headings.append("Night share")
            values = []
            for week in weeks:
                cells = [week.label + (" (partial)" if week.partial else "")]
                for period in periods:
                    col = f"{period.lower()}_contribution" if show_money else f"{period.lower()}_orders"
                    value = getattr(week, col)
                    cells.append(fmt_inr(value, signed=True) if show_money else count(value))
                if len(headings) == len(cells) + 1:
                    cells.append(percent(week.night_share))
                values.append(cells)
            table("Weekly comparison", headings, values, numeric=set(range(1, len(headings))))
            export = weekly.assign(
                week_start=pd.to_datetime(weekly["week_start"]).dt.date,
                period_bucket=weekly["period_bucket"].str.title(),
            ).rename(columns={
                "week_start": "Week start (IST)", "period_bucket": "Period", "delivered_orders": "Orders",
                "gross_gmv_inr": "Gross GMV (INR)", "refunded_gmv_inr": "Refunded GMV (INR)",
                "variable_cm_official_inr": "Variable contribution (INR)", "fixed_night_cost_inr": "Fixed night cost (INR)",
                "total_cm_official_inr": f"Total {contribution.lower()} (INR)",
                "cm_official_per_order_inr": f"{contribution} per order (INR)", "refund_gmv_rate_pct": "Refunded GMV (%)",
            })
            export["Selected start (IST)"] = export["Week start (IST)"].map(lambda start: max(start, scope.start_date))
            export["Selected end (IST)"] = export["Week start (IST)"].map(
                lambda start: min(start + timedelta(days=6), scope.end_date)
            )
            _download("Download weekly detail CSV", export, "night-owl-weekly.csv")


@st.fragment
def _hourly_chart(hourly: pd.DataFrame, scope: FilterState, available_hours: tuple[int, ...]) -> None:
    render_section_header("Demand by order hour", "Night window 00:00–04:00 IST")
    hours = hourly_view(hourly, scope, available_hours)
    recorded = [hour for hour in hours if hour.orders]
    if recorded:
        peak = max(recorded, key=lambda hour: hour.orders)
        early = sum(hour.orders for hour in recorded if hour.hour < 2)
        night = sum(hour.orders for hour in recorded if hour.period == "Night")
        text = f"Peak hour {peak.label} with {count(peak.orders)} deliveries."
        if night and scope.hour_band in HOUR_BAND_OPTIONS[:2]:
            text += f" {percent(early / night)} of selected night orders were placed before 02:00."
        st.caption(text)
        render_chart(hourly_figure(hours), key="orders_by_hour")
    else:
        st.caption("No delivered orders match the selected hours.")
    detail = st.expander("View hourly data", key="hourly_data_detail", on_change="rerun")
    if detail.open:
        with detail:
            screen = st.segmented_control("Hours in table", ("Night hours", "All hours"),
                                          default="All hours" if scope.is_day_only_filter else "Night hours",
                                          required=True)
            shown = hours[:4] if screen == "Night hours" else hours
            table(
                "Delivered orders by IST hour",
                ("Hour (IST)", "Period", "Orders", "Selected share", "Availability"),
                [(hour.label, hour.period, count(hour.orders), percent(hour.share), hour.status) for hour in shown],
                numeric={2, 3},
            )
            _download("Download hourly CSV", pd.DataFrame([
                {"Hour (IST)": hour.label, "Period": hour.period, "Delivered orders": hour.orders,
                 "Share of selected orders (%)": hour.share * 100 if hour.share is not None else None,
                 "Availability": hour.status}
                for hour in hours
            ]), "night-owl-hourly.csv")


def _location_table(rows: pd.DataFrame, *, fixed: bool) -> None:
    if rows.empty:
        st.caption("No night activity or scheduled overhead in this selection.")
        return
    is_store = "store_id" in rows
    location = "Store" if is_store else "City"
    sort_options = {"Lowest contribution": "cm_official_per_order_inr", "Most night orders": "night_orders"}
    ordering = "Lowest contribution"
    if len(rows) > 1:
        ordering = st.selectbox(f"Sort {location.lower()} results", list(sort_options), key=f"sort_night_{location}")
        rows = rows.sort_values(sort_options[ordering], ascending=ordering == "Lowest contribution", kind="stable")
    name = "Contribution" if fixed else "Variable contribution"
    headings = [location, "Night orders", f"{name} / order", f"Total {name.lower()}"]
    if fixed:
        headings += ["Orders / store-night", "Break-even orders"]
    values = []
    for row in rows.itertuples(index=False):
        cells = [
            f"{row.store_id} · {row.city}" if is_store else row.city,
            count(int(row.night_orders)),
            fmt_inr(row.cm_official_per_order_inr, signed=True),
            fmt_inr(row.total_cm_official_inr, signed=True),
        ]
        if fixed:
            volume = row.orders_per_store_night
            target = row.breakeven_orders_per_store_night
            cells.extend([
                f"{volume:,.1f}" if pd.notna(volume) else "—",
                f"{target:,.1f}" if pd.notna(target) else "Unreachable" if row.night_orders else "—",
            ])
        values.append(cells)
    table(f"{location} profitability sorted by {ordering.lower()}", headings, values, numeric=set(range(1, len(headings))))


def _period_comparison(summary: dict) -> None:
    render_section_header("Day and night comparison")
    metrics = ["Delivered orders", "Average basket value", "On-time delivery", "Delivery promise", "Refunded GMV / gross GMV"]
    periods = []
    for period in ("night", "day"):
        order = summary[period]
        low, high = order["min_promised_minutes"], order["max_promised_minutes"]
        promise = "—" if low is None else f"{low} min" if low == high else f"{low}–{high} min"
        periods.append([
            count(order["delivered_orders"]), fmt_inr(order["aov_inr"]), _percentage(order["on_time_pct"]),
            promise, _percentage(order["refund_gmv_rate_pct"]),
        ])
    table("Day and night metrics", ["Metric", "Night", "Day"], zip(metrics, *periods), numeric={1, 2})


def _city_comparison(rows: pd.DataFrame, scope: FilterState, *, fixed: bool) -> None:
    unit = "Contribution per order" if fixed else "Variable contribution per order"
    render_section_header("Night profitability by city", unit)
    if rows.empty:
        st.caption("No night deliveries or scheduled overhead in this scope.")
        return
    defined = rows.dropna(subset=["cm_official_per_order_inr"])
    if len(defined) > 1:
        render_chart(city_figure(defined, fixed=fixed), key="city_profitability")
    elif not defined.empty:
        city = defined.iloc[0]
        st.markdown(f"**{city['city']}** recorded **{fmt_inr(city['cm_official_per_order_inr'])}** per night order.")
    else:
        st.caption("Contribution per order is unavailable for cities with zero deliveries.")
    if scope.city == "All cities" and scope.store_id == "All stores" and len(rows) > 1:
        with st.container(key="city_rows", horizontal=True, gap="small"):
            st.caption("Inspect stores")
            for city in rows["city"]:
                st.button(city, key=f"drill_city_{city}", on_click=_drill_city, args=(city,))
    detail = st.expander("View city data", key="city_data_detail", on_change="rerun")
    if detail.open:
        with detail:
            _location_table(rows, fixed=fixed)


def render_overview() -> None:
    revision = database_revision()
    with st.container(key="overview_page_heading"):
        title, scope_summary = st.columns([1, 1.2], vertical_alignment="center")
        with title:
            render_page_header("Executive Overview")
    filters = _scope_controls(filter_metadata(revision))
    if filters is None:
        st.info("Choose both a start and an end date to update the overview.")
        return

    bundle = overview_data(filters, revision)
    filters = bundle["filters"]
    summary = bundle["summary"]
    scope_label = filters.scope_label.replace("Group: free_delivery", "Free delivery").replace("Group: control", "Control")
    scope_summary.html(f'<div class="no-scope-line"><strong>Reporting scope</strong>{escape(scope_label)}</div>')
    fixed = summary["fixed_cost_applied"]
    night = summary["night"]
    day = summary["day"]
    shown = day if not night["delivered_orders"] and not fixed and day["delivered_orders"] else night

    if fixed and not night["delivered_orders"]:
        render_contribution(
            "Total night contribution", night["total_cm_official_inr"],
            "Scheduled shifts incurred fixed overhead",
            f"{summary['spine_records']:,} scheduled store-nights had zero matched deliveries.",
        )
    elif shown["delivered_orders"]:
        title = f"{shown['bucket'].title()} contribution per order"
        detail = "Official cost-sheet definition."
        if shown is night:
            if fixed:
                detail = (
                    f"{fmt_inr(night['variable_cm_official_per_order_inr'])} before fixed overhead. "
                    f"Overnight shifts cost {fmt_inr(night['fixed_cost_per_order_inr'])} per order."
                )
            else:
                title = "Night variable contribution per order"
                detail = "Excludes fixed store overhead. Full night shifts across all users carry those costs."
        margin = shown["cm_official_per_order_inr"]
        status = "Positive contribution" if margin > 0 else "Negative contribution" if margin < 0 else "Break-even"
        render_contribution(title, margin, status, detail)

    _kpi_strip(summary)
    if not summary["total_orders"] and not fixed:
        st.info("No delivered orders match these filters. Try a broader selection.")
        return

    with st.container(key="overview_lead"):
        locations, receipt = st.columns([1.34, 1], gap="medium")
        with locations:
            with st.container(key="city_comparison"):
                _city_comparison(bundle["city_night_df"], filters, fixed=fixed)
            stores = bundle["store_night_df"]
            if filters.store_id != "All stores" or filters.city != "All cities":
                render_section_header("Store performance", filters.city if filters.store_id == "All stores" else filters.store_id)
                _location_table(stores, fixed=fixed)
            elif not stores.empty:
                detail = st.expander("Store performance", key="overview_store_detail", on_change="rerun")
                if detail.open:
                    with detail:
                        _location_table(stores, fixed=fixed)
        with receipt:
            _receipt(shown, fixed, bundle["cost_params"].gross_margin_on_goods)

    full_margin = fixed or filters.is_day_only_filter
    with st.container(key="overview_trends"):
        weekly, hourly = st.columns(2, gap="medium")
        with weekly:
            _weekly_chart(bundle["weekly_pnl_df"], filters, full_margin=full_margin)
        with hourly:
            _hourly_chart(bundle["hourly_df"], filters, bundle["available_hours"])
    _period_comparison(summary)
    if bundle["insights"]:
        render_section_header("Operating signals")
        notes = [
            f'<article class="no-insight-item {insight["tone"]}">'
            f'<div class="no-insight-title">{escape(insight["title"])}</div>'
            f'<p class="no-insight-body">{escape(insight["body"])}</p></article>'
            for insight in bundle["insights"]
        ]
        st.html(f'<div class="no-insight-list">{"".join(notes)}</div>')


if __name__ == "__main__":
    render_overview()
