"""Chart-ready views of the existing weekly, hourly and city aggregates."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app.components.tables import count, percent
from app.components.theme import PALETTE, fmt_inr
from src.trading_views import Hour, Week, allowed_periods, hourly_view, weekly_view


@st.cache_data(show_spinner=False, max_entries=32)
def weekly_figure(weeks: tuple[Week, ...], periods: tuple[str, ...], fixed: bool) -> go.Figure:
    labels = [week.label for week in weeks]
    week_ranges = [
        f"{week.label} {week.end.year}" + (" · partial week" if week.partial else "")
        for week in weeks
    ]
    figure = go.Figure()
    active_default = "Night volume" if "Night" in periods else "Order volume"
    contribution_label = "Total contribution" if fixed else "Total variable contribution"
    colors = {"Day": PALETTE["accent"], "Night": PALETTE["primary"]}
    views = []
    hover = (
        "<b>Week: %{customdata[0]}</b><br>Period: %{customdata[1]}"
        "<br>Delivered orders: %{customdata[2]}<br>"
        f"{contribution_label}: %{{customdata[3]}}<extra></extra>"
    )
    for period in periods:
        orders = [getattr(week, f"{period.lower()}_orders") for week in weeks]
        amounts = [getattr(week, f"{period.lower()}_contribution") for week in weeks]
        custom = [[dates, period, count(n), fmt_inr(cm)] for dates, n, cm in zip(week_ranges, orders, amounts)]
        if periods != ("Night",):
            figure.add_scatter(
                x=labels, y=orders, name=period, mode="lines+markers",
                line={"color": colors[period], "width": 3, "dash": "dot" if period == "Day" else "solid"},
                marker={"symbol": "square" if period == "Day" else "circle", "size": 8,
                        "line": {"width": 1, "color": PALETTE["plum"]}},
                customdata=custom, hovertemplate=hover,
            )
            views.append("Order volume")
        if period == "Night":
            figure.add_scatter(
                x=labels, y=orders, name="Night", mode="lines+markers",
                line={"color": colors[period], "width": 3}, marker={"size": 8},
                customdata=custom, hovertemplate=hover,
            )
            views.append("Night volume")
        signs = [PALETTE["negative"] if cm < 0 else PALETTE["positive"] if cm > 0 else PALETTE["muted"] for cm in amounts]
        figure.add_bar(
            x=labels, y=amounts, name=period, customdata=custom, hovertemplate=hover,
            marker={"color": signs, "pattern": {"shape": "/" if period == "Day" else ""}},
        )
        views.append("Contribution")
    if len(periods) == 2:
        figure.add_scatter(
            x=labels, y=[week.night_share * 100 if week.night_share is not None else None for week in weeks],
            name="Night share", mode="lines+markers", line={"color": PALETTE["plum"], "width": 3},
            customdata=[[dates, count(week.night_orders), count(week.day_orders + week.night_orders),
                         percent(week.night_share), fmt_inr(week.night_contribution)]
                        for dates, week in zip(week_ranges, weeks)],
            hovertemplate="<b>Week: %{customdata[0]}</b><br>Night orders: %{customdata[1]} of %{customdata[2]}"
                          f"<br>Night share: %{{customdata[3]}}<br>Night {contribution_label.lower()}: %{{customdata[4]}}<extra></extra>",
        )
        views.append("Night share")

    options = {
        "Order volume": ("Delivered orders", "", ""),
        "Night volume": ("Delivered night orders", "", ""),
        "Contribution": (f"{contribution_label} (₹)", "₹", ""),
        "Night share": ("Share of weekly orders", "", "%"),
    }
    buttons = [
        dict(label=view, method="update", args=[
            {"visible": [kind == view for kind in views]},
            {"yaxis.title.text": axis, "yaxis.tickprefix": prefix, "yaxis.ticksuffix": suffix,
             "yaxis.autorange": True, "yaxis.zeroline": view == "Contribution",
             "yaxis.rangemode": "normal" if view in ("Night volume", "Contribution") else "tozero"},
        ])
        for view, (axis, prefix, suffix) in options.items() if view in views
    ]
    for trace, view in zip(figure.data, views):
        trace.visible = view == active_default
    tick_labels = labels[::2] if len(labels) > 6 else labels
    figure.update_layout(
        barmode="group", margin={"t": 46},
        updatemenus=[{"type": "dropdown", "buttons": buttons,
                      "active": next(i for i, button in enumerate(buttons) if button["label"] == active_default),
                      "x": 0, "y": 1.20, "xanchor": "left", "yanchor": "top",
                      "bordercolor": PALETTE["border"], "font": {"size": 11}}],
        legend={"x": 1, "y": 1.10, "xanchor": "right"},
    )
    figure.update_xaxes(type="category", categoryorder="array", categoryarray=labels, tickvals=tick_labels,
                        title="Week in IST", tickangle=0)
    figure.update_yaxes(title=options[active_default][0], nticks=5, zeroline=False)
    return figure


@st.cache_data(show_spinner=False, max_entries=32)
def hourly_figure(hours: tuple[Hour, ...]) -> go.Figure:
    figure = go.Figure()
    hover = (
        "<b>%{customdata[0]} IST</b><br>Period: %{customdata[1]}<br>"
        "Delivered orders: %{customdata[2]}<br>Share of selected orders: %{customdata[3]}<extra></extra>"
    )
    for period, color in (("Night", PALETTE["primary"]), ("Day", PALETTE["accent"])):
        selected = [hour for hour in hours if hour.period == period and hour.orders is not None]
        if not selected:
            continue
        data = [[hour.label, period, count(hour.orders), percent(hour.share)] for hour in selected]
        figure.add_bar(
            x=[hour.hour for hour in selected], y=[hour.orders for hour in selected], width=0.78, name=period,
            marker={"color": color, "line": {"color": PALETTE["primary"], "width": 0.65}},
            customdata=data, hovertemplate=hover,
        )
        zeros = [i for i, hour in enumerate(selected) if hour.orders == 0]
        if zeros:
            figure.add_scatter(x=[selected[i].hour for i in zeros], y=[0] * len(zeros), mode="markers",
                               marker={"symbol": "line-ew", "size": 9, "color": color}, showlegend=False,
                               customdata=[data[i] for i in zeros], hovertemplate=hover)
    eligible = [hour.hour for hour in hours if hour.status != "Excluded by filters"]
    first, last = min(eligible), max(eligible)
    ticks = list(range(first, last + 1, 4))
    if last - ticks[-1] > 1:
        ticks.append(last)
    if first < 4:
        figure.add_vrect(x0=-0.5, x1=3.5, opacity=0.35, fillcolor=PALETTE["lavender"], line_width=0, layer="below")
    figure.update_xaxes(range=[first - 0.65, last + 0.65], tickvals=ticks, ticktext=[f"{hour:02d}:00" for hour in ticks],
                        title="Order hour (IST)")
    figure.update_yaxes(title="Delivered orders", nticks=5, rangemode="tozero")
    return figure


@st.cache_data(show_spinner=False, max_entries=32)
def city_figure(rows: pd.DataFrame, *, fixed: bool) -> go.Figure:
    label = "Contribution" if fixed else "Variable contribution"
    amounts = rows["cm_official_per_order_inr"].tolist()
    custom = [
        [row.city, count(int(row.night_orders)), fmt_inr(row.cm_official_per_order_inr), fmt_inr(row.total_cm_official_inr)]
        for row in rows.itertuples(index=False)
    ]
    figure = go.Figure(go.Bar(
        x=amounts, y=rows["city"].tolist(), orientation="h", width=0.58,
        marker={"color": [PALETTE["negative"] if amount < 0 else PALETTE["positive"] for amount in amounts]},
        text=[fmt_inr(amount) for amount in amounts], textposition="outside", cliponaxis=False,
        customdata=custom, hovertemplate=f"<b>%{{customdata[0]}}</b><br>Night orders: %{{customdata[1]}}"
        f"<br>{label} per order: %{{customdata[2]}}<br>Total {label.lower()}: %{{customdata[3]}}<extra></extra>",
    ))
    extent = max(abs(amount) for amount in amounts) or 1
    figure.update_xaxes(
        title=f"{label} per night order (₹)", nticks=5, zeroline=True,
        range=[min(0, min(amounts)) - extent * 0.34, max(0, max(amounts)) + extent * 0.34],
    )
    figure.update_yaxes(autorange="reversed", showgrid=False, zeroline=False, type="category", title=None)
    return figure
