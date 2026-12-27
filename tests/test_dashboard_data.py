"""Reconcile dashboard aggregates with the validated read-only analytical sources."""

from datetime import timedelta

import duckdb
import pandas as pd
import pytest

from app.data import database_revision, overview_data
from src.analytics_sql import run_query_file
from src.config import DUCKDB_PATH
from src.dashboard_data import HOUR_BAND_OPTIONS, FilterState, fetch_overview_bundle, load_filter_metadata


def test_default_overview_reconciles_with_phase_two_sql() -> None:
    bundle = fetch_overview_bundle(FilterState())
    summary = bundle["summary"]
    share = run_query_file("q03_night_order_share.sql").iloc[0]
    assert summary["total_orders"] == share["total_orders"]
    assert summary["night_order_share_pct"] == pytest.approx(share["night_order_share_pct"], abs=0.00005)

    gmv = run_query_file("q02_net_gmv_by_city.sql")
    assert summary["total_net_gmv_inr"] == pytest.approx(gmv["net_gmv_inr"].sum(), abs=0.02)
    repeats = run_query_file("q08_night_repeat_rate.sql").iloc[0]
    assert summary["night_customers"] == repeats["night_customers"]
    assert summary["night_repeat_customers"] == repeats["repeat_customers"]

    margins = run_query_file("q06_contribution_margin_night_vs_day.sql").set_index("period_bucket")
    assert summary["spine_records"] == margins.loc["night", "store_night_records"]
    for period in ("night", "day"):
        bucket = summary[period]
        cm = margins.loc[period]
        assert bucket["cm_official_per_order_inr"] == pytest.approx(cm["cm_official_per_order_inr"], abs=0.005)
        assert bucket["total_cm_official_inr"] == pytest.approx(cm["total_cm_official_inr"], abs=0.005)

    city = bundle["city_night_df"].set_index("city")
    official = run_query_file("q07_city_night_contribution_margin.sql").set_index("city")
    assert list(city.index) == list(official.index)
    assert city["cm_official_per_order_inr"].round(2).to_dict() == official["cm_official_per_order_inr"].to_dict()
    assert bundle["store_night_df"]["total_cm_official_inr"].sum() == pytest.approx(
        summary["night"]["total_cm_official_inr"]
    )


def test_city_store_dates_hour_and_cohort_intersect() -> None:
    metadata = load_filter_metadata()
    city = metadata.cities[0]
    store = next(store for store in metadata.stores_by_city[city] if store in metadata.night_stores)
    start = metadata.operating_min_date
    end = start + timedelta(days=6)
    filters = FilterState(city, store, start, end, HOUR_BAND_OPTIONS[3], "control")
    bundle = fetch_overview_bundle(filters)
    summary = bundle["summary"]
    with duckdb.connect(str(DUCKDB_PATH), read_only=True) as db:
        count = db.execute(
            """
            SELECT COUNT(*)
            FROM v_orders_post_launch_night_delivered o
            JOIN experiment_assignment_clean a USING (customer_id)
            WHERE o.city_clean = ? AND o.store_id = ? AND o.order_date_ist BETWEEN ? AND ?
              AND o.ist_hour = 0 AND a.experiment_group = 'control'
            """,
            [city, store, start, end],
        ).fetchone()[0]
    assert count > 0
    assert summary["total_orders"] == count
    assert list(bundle["hourly_df"]["ist_hour"]) == [0]
    assert list(bundle["store_night_df"]["store_id"]) == [store]
    assert summary["night"]["fixed_night_cost_inr"] == 0
    assert summary["night_breakeven"] is None
    assert summary["night"]["total_cm_official_inr"] == pytest.approx(summary["night"]["variable_cm_official_inr"])

    shifts = fetch_overview_bundle(FilterState(city, store, start, end, HOUR_BAND_OPTIONS[1]))["summary"]
    assert shifts["spine_records"] == 7
    assert shifts["night"]["fixed_night_cost_inr"] > 0
    assert shifts["night_breakeven"] is not None


def test_overview_retains_a_full_zero_order_week_in_duckdb(tmp_path) -> None:
    db_path = tmp_path / "zero-orders.duckdb"
    with duckdb.connect(str(db_path)) as db:
        source = str(DUCKDB_PATH).replace("'", "''")
        db.execute(f"ATTACH '{source}' AS production (READ_ONLY)")
        for table in ("cost_sheet", "cost_rider_by_hour", "experiment_assignment_clean"):
            db.execute(f"CREATE TABLE {table} AS SELECT * FROM production.{table}")
        db.execute("CREATE TABLE v_orders_delivered AS SELECT * FROM production.orders_clean LIMIT 0")
        db.execute("""
            CREATE TABLE store_night_spine AS
            SELECT * REPLACE (TRUE AS is_zero_order_night)
            FROM production.store_night_spine ORDER BY night_date_ist, store_id LIMIT 1
        """)
        cost = db.execute("SELECT fixed_night_cost_inr FROM store_night_spine").fetchone()[0]

    bundle = fetch_overview_bundle(FilterState(), db_path=db_path)
    assert bundle["summary"]["night"]["total_cm_official_inr"] == -cost
    assert bundle["summary"]["night"]["cm_official_per_order_inr"] is None
    assert bundle["summary"]["zero_order_nights"] == 1
    store = bundle["store_night_df"].iloc[0]
    assert store["city"] and store["total_cm_official_inr"] == -cost
    week = bundle["weekly_pnl_df"].iloc[0]
    assert (week["period_bucket"], week["delivered_orders"], week["total_cm_official_inr"]) == ("night", 0, -cost)
    assert pd.isna(week["cm_official_per_order_inr"])


def test_overview_cache_keys_include_filter_scope_and_database_revision(tmp_path, monkeypatch) -> None:
    snapshot = tmp_path / "snapshot.duckdb"
    snapshot.write_bytes(b"first")
    reads = []

    def fetch(filters, db_path):
        reads.append((filters, db_path))
        return {"scope": filters}

    monkeypatch.setattr("app.data.fetch_overview_bundle", fetch)
    full = FilterState()
    narrow = FilterState(city="Bengaluru", hour_band=HOUR_BAND_OPTIONS[1], experiment_group="control")
    revision = database_revision(snapshot)
    assert overview_data(full, revision)["scope"] == full
    assert overview_data(narrow, revision)["scope"] == narrow
    overview_data(full, revision)
    snapshot.write_bytes(b"second revision")
    overview_data(full, database_revision(snapshot))
    assert reads == [(full, snapshot), (narrow, snapshot), (full, snapshot)]
