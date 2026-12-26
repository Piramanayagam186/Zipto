"""Shared demand projections for both dashboard clients."""
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from src.dashboard_data import HOUR_BAND_OPTIONS, FilterState


def _date_range(first: date, last: date) -> str:
    if first == last:
        return f"{first.day} {first:%b}"
    if first.month == last.month and first.year == last.year:
        return f"{first.day}–{last.day} {last:%b}"
    return f"{first.day} {first:%b}–{last.day} {last:%b}"


@dataclass(frozen=True)
class Week:
    start: date
    end: date
    label: str
    partial: bool
    day_orders: int | None
    night_orders: int | None
    night_share: float | None
    day_contribution: float | None
    night_contribution: float | None


def allowed_periods(scope: FilterState) -> tuple[str, ...]:
    if scope.is_day_only_filter:
        return ("Day",)
    if scope.hour_band == HOUR_BAND_OPTIONS[1] or scope.hour_band in HOUR_BAND_OPTIONS[3:]:
        return ("Night",)
    return "Day", "Night"


def weekly_view(rows: pd.DataFrame, scope: FilterState) -> tuple[Week, ...]:
    periods = allowed_periods(scope)
    weeks = []
    for week_start, values in rows.groupby("week_start", sort=True):
        start = pd.Timestamp(week_start).date()
        end = start + timedelta(days=6)
        first, last = max(start, scope.start_date), min(end, scope.end_date)
        by_period = values.set_index("period_bucket")
        counts, contribution = {}, {}
        for period in ("Day", "Night"):
            if period in periods:
                key = period.lower()
                counts[period] = int(by_period.loc[key, "delivered_orders"]) if key in by_period.index else 0
                contribution[period] = float(by_period.loc[key, "total_cm_official_inr"]) if key in by_period.index else 0.0
            else:
                counts[period] = contribution[period] = None
        day, night = counts["Day"], counts["Night"]
        share = night / (night + day) if night is not None and day is not None and night + day else None
        weeks.append(Week(first, last, _date_range(first, last), (first, last) != (start, end),
                          day, night, share, contribution["Day"], contribution["Night"]))
    return tuple(weeks)


@dataclass(frozen=True)
class Hour:
    hour: int
    label: str
    period: str
    orders: int | None
    share: float | None
    status: str


def hourly_view(rows: pd.DataFrame, scope: FilterState, available_hours: tuple[int, ...]) -> tuple[Hour, ...]:
    by_hour = {int(row.ist_hour): int(row.delivered_orders) for row in rows.itertuples(index=False)}
    denominator = sum(by_hour.values())
    chosen_hour = int(scope.hour_band[:2]) if scope.hour_band in HOUR_BAND_OPTIONS[3:] else None
    periods = allowed_periods(scope)
    hours = []
    for hour in range(24):
        period = "Night" if hour < 4 else "Day"
        interval = f"{hour:02d}:00–{hour:02d}:59"
        orders = None
        if period not in periods or (chosen_hour is not None and hour != chosen_hour):
            status = "Excluded by filters"
        elif hour in by_hour:
            orders, status = by_hour[hour], "Recorded"
        elif hour in available_hours:
            orders, status = 0, "Zero selected orders"
        else:
            status = "No available records"
        hours.append(Hour(hour, interval, period, orders,
                          orders / denominator if denominator and orders is not None else None, status))
    return tuple(hours)
