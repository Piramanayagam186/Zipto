"""Verify chart and table projections against the dashboard aggregates."""

from datetime import date, timedelta

import duckdb
import pandas as pd
import pytest

from app.trading import hourly_view, weekly_view
from src.config import DUCKDB_PATH
from src.dashboard_data import EXPERIMENT_GROUP_OPTIONS, HOUR_BAND_OPTIONS, FilterState, fetch_overview_bundle, load_filter_metadata


def test_week_view_preserves_partial_dates_contribution_and_weighted_share() -> None:
    start = FilterState().start_date + timedelta(days=2)
    scope = FilterState(start_date=start, end_date=start + timedelta(days=9))
    bundle = fetch_overview_bundle(scope)
    weeks = weekly_view(bundle["weekly_pnl_df"], scope)
    assert [week.partial for week in weeks] == [True, True]
    assert weeks[0].start == start
    assert weeks[-1].end == scope.end_date
    assert sum(week.day_orders for week in weeks) == bundle["summary"]["day"]["delivered_orders"]
    assert sum(week.night_contribution for week in weeks) == pytest.approx(
        bundle["summary"]["night"]["total_cm_official_inr"]
    )
    for week in weeks:
        assert week.night_share == pytest.approx(week.night_orders / (week.night_orders + week.day_orders))


def test_hour_view_separates_excluded_zero_and_unavailable_hours() -> None:
    rows = pd.DataFrame({"ist_hour": [0, 2], "delivered_orders": [3, 1]})
    scope = FilterState(start_date=date(2026, 10, 1), end_date=date(2026, 10, 1), hour_band=HOUR_BAND_OPTIONS[1])
    hours = hourly_view(rows, scope, (0, 1, 2, 16))
    assert hours[0].label == "00:00–00:59"
    assert hours[0].share == pytest.approx(0.75)
    assert hours[1].status == "Zero selected orders" and hours[1].orders == 0
    assert hours[3].status == "No available records" and hours[3].orders is None
    assert hours[16].status == "Excluded by filters" and hours[16].share is None


@pytest.mark.parametrize("band_index", range(len(HOUR_BAND_OPTIONS)))
@pytest.mark.parametrize("group", EXPERIMENT_GROUP_OPTIONS)
def test_hour_and_cohort_combinations_keep_city_store_date_scope(band_index, group) -> None:
    metadata = load_filter_metadata()
    city = metadata.cities[0]
    store = next(store for store in metadata.stores_by_city[city] if store in metadata.night_stores)
    start = metadata.operating_min_date
    end = start + timedelta(days=2)
    filters = FilterState(city, store, start, end, HOUR_BAND_OPTIONS[band_index], group)
    result = fetch_overview_bundle(filters)
    predicates = (
        "TRUE", "o.ist_hour BETWEEN 0 AND 3", "o.ist_hour BETWEEN 4 AND 23",
        "o.ist_hour = 0", "o.ist_hour = 1", "o.ist_hour = 2", "o.ist_hour = 3",
    )
    with duckdb.connect(str(DUCKDB_PATH), read_only=True) as db:
        expected = db.execute(
            f"""SELECT COUNT(*) FROM v_orders_delivered o
            LEFT JOIN experiment_assignment_clean a ON a.customer_id = o.customer_id
            WHERE o.order_date_ist BETWEEN ? AND ? AND o.city_clean = ? AND o.store_id = ?
            AND (? = 'All users' OR a.experiment_group = ?) AND {predicates[band_index]}""",
            [start, end, city, store, group, group],
        ).fetchone()[0]
    assert result["summary"]["total_orders"] == expected
    hours = hourly_view(result["hourly_df"], filters, result["available_hours"])
    assert sum(hour.orders or 0 for hour in hours) == expected
    assert sum(hour.share or 0 for hour in hours) == pytest.approx(1 if expected else 0)
