"""Automated tests for Phase 1 data engineering pipeline (`src/cleaning.py`, `src/db.py`).

Tests cover:
1. Explicit UTC-to-IST conversion (`app` vs `legacy_pos`).
2. Night/day boundary classification (00:00-03:59 IST = night, else day).
3. Launch boundary classification (2026-09-28 00:00:00 IST).
4. City normalization (all 13 observed spellings -> 4 canonical cities + unknown failure).
5. Duplicate equivalence validation (passes for disguised copies, raises for conflicts)
   and exact deduplication counts (3,702 total / 3,685 non-test / 17 test).
6. Refund parent matching (`-R` suffix, inherited parent fields, orphan detection,
   6-hour lag, 2026-11-23 tail check).
7. Test-order exclusion (`is_test = True`, `C_TEST_QA`).
8. Store-night spine construction (16 × 56 = 896 records, excludes 2026-11-23,
   handles zero-order store-nights cleanly).
9. Raw file preservation (expected files present, SHA-256 unchanged).
10. Processed DuckDB tables & views integrity.
"""

from __future__ import annotations

from datetime import date, datetime

import duckdb
import pandas as pd
import pytest

from src.cleaning import (
    add_time_classification,
    build_store_night_spine,
    convert_timestamps_to_ist,
    deduplicate_orders,
    link_refunds_to_parents,
    normalize_city_series,
    normalize_orders,
)
from src.config import (
    DUCKDB_PATH,
    EXPECTED_STORE_NIGHT_RECORDS,
    OBSERVED_RAW_CITY_SPELLINGS,
    OPERATING_END_DATE,
    OPERATING_START_DATE,
    RAW_DATA_DIR,
    RAW_FILES,
)
from src.data_quality import verify_duplicate_equivalence
from src.db import run_phase1_pipeline
from src.ingestion import compute_raw_file_checksums


# ---------------------------------------------------------------------------
# Helpers for independently verifiable synthetic unit tests
# ---------------------------------------------------------------------------
def _make_sample_order(**overrides) -> dict:
    base = {
        "order_id": "O9000001",
        "customer_id": "C000001",
        "store_id": "SBEN00",
        "rider_id": "RBEN000",
        "city": "Bengaluru",
        "created_at": "2026-09-28 00:15:00",
        "source_system": "app",
        "status": "DELIVERED",
        "gmv": 500.0,
        "discount": 50.0,
        "delivery_fee": 25.0,
        "promo_code": pd.NA,
        "promised_minutes": 15,
        "delivered_minutes": 12.0,
        "is_test": False,
        "_raw_row_num": 0,
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# 1. Timezone conversion & boundaries (unit tests)
# ---------------------------------------------------------------------------
def test_utc_to_ist_conversion_unit() -> None:
    created_at = pd.Series(
        [
            "2026-09-28 00:15:00",      # app (already IST)
            "2026-09-27T18:45:00Z",     # legacy_pos (UTC -> 2026-09-28 00:15:00 IST)
            "2026-10-10T22:29:59Z",     # legacy_pos (UTC -> 2026-10-11 03:59:59 IST)
            "2026-10-10T22:30:00Z",     # legacy_pos (UTC -> 2026-10-11 04:00:00 IST)
        ],
        dtype="string",
    )
    source = pd.Series(["app", "legacy_pos", "legacy_pos", "legacy_pos"], dtype="string")

    ist_ts, is_utc, stats = convert_timestamps_to_ist(created_at, source)

    assert list(is_utc) == [False, True, True, True]
    assert ist_ts.iloc[0] == pd.Timestamp("2026-09-28 00:15:00")
    assert ist_ts.iloc[1] == pd.Timestamp("2026-09-28 00:15:00")
    assert ist_ts.iloc[2] == pd.Timestamp("2026-10-11 03:59:59")
    assert ist_ts.iloc[3] == pd.Timestamp("2026-10-11 04:00:00")
    assert stats["raw_rows_stamped_utc"] == 3
    assert stats["utc_crossed_calendar_date"] == 3
    assert stats["utc_crossed_launch_boundary"] == 1


def test_utc_conversion_rejects_mismatched_source_format() -> None:
    with pytest.raises(ValueError, match="missing trailing 'Z'"):
        convert_timestamps_to_ist(
            pd.Series(["2026-09-28 00:15:00"], dtype="string"),
            pd.Series(["legacy_pos"], dtype="string"),
        )
    with pytest.raises(ValueError, match="Found 'Z' UTC suffix"):
        convert_timestamps_to_ist(
            pd.Series(["2026-09-28T00:15:00Z"], dtype="string"),
            pd.Series(["app"], dtype="string"),
        )


def test_night_day_boundary_ist() -> None:
    df = pd.DataFrame(
        {
            "created_at_ist": pd.to_datetime(
                [
                    "2026-09-28 23:59:59",  # day
                    "2026-09-29 00:00:00",  # night
                    "2026-09-29 03:59:59",  # night
                    "2026-09-29 04:00:00",  # day
                    "2026-09-29 06:00:00",  # day
                ]
            )
        }
    )
    out = add_time_classification(df)
    assert out["is_night"].tolist() == [False, True, True, False, False]
    assert out["period_bucket"].tolist() == ["day", "night", "night", "day", "day"]


def test_launch_boundary_ist_and_utc() -> None:
    raw_df = pd.DataFrame(
        [
            _make_sample_order(order_id="O1", created_at="2026-09-27 23:59:59", source_system="app"),
            _make_sample_order(order_id="O2", created_at="2026-09-28 00:00:00", source_system="app"),
            _make_sample_order(order_id="O3", created_at="2026-09-27T18:29:59Z", source_system="legacy_pos"),
            _make_sample_order(order_id="O4", created_at="2026-09-27T18:30:00Z", source_system="legacy_pos"),
        ]
    )
    norm, _ = normalize_orders(raw_df)
    assert norm["is_post_launch"].tolist() == [False, True, False, True]
    assert norm.loc[norm["order_id"] == "O3", "created_at_ist"].iloc[0] == pd.Timestamp(
        "2026-09-27 23:59:59"
    )
    assert norm.loc[norm["order_id"] == "O4", "created_at_ist"].iloc[0] == pd.Timestamp(
        "2026-09-28 00:00:00"
    )


# ---------------------------------------------------------------------------
# 2. City normalization (unit tests)
# ---------------------------------------------------------------------------
def test_city_normalization_all_13_observed_spellings() -> None:
    raw_cities = pd.Series(list(OBSERVED_RAW_CITY_SPELLINGS), dtype="string")
    clean = normalize_city_series(raw_cities)
    expected = [
        "Bengaluru", "Bengaluru", "Bengaluru", "Bengaluru",
        "Mumbai", "Mumbai", "Mumbai",
        "Gurugram", "Gurugram", "Gurugram",
        "Hyderabad", "Hyderabad", "Hyderabad",
    ]
    assert clean.tolist() == expected


def test_city_normalization_rejects_unknown_city() -> None:
    with pytest.raises(ValueError, match="Unmapped city spelling"):
        normalize_city_series(pd.Series(["Bengaluru", "Pune"], dtype="string"))


# ---------------------------------------------------------------------------
# 3. Duplicate equivalence & deduplication (unit tests)
# ---------------------------------------------------------------------------
def test_duplicate_equivalence_passes_for_disguised_copy() -> None:
    df = pd.DataFrame(
        [
            _make_sample_order(
                order_id="O123",
                city="Bengaluru",
                created_at="2026-09-28 00:15:00",
                source_system="app",
                _raw_row_num=0,
            ),
            _make_sample_order(
                order_id="O123",
                city="BLR",
                created_at="2026-09-27T18:45:00Z",
                source_system="legacy_pos",
                _raw_row_num=1,
            ),
        ]
    )
    norm, _ = normalize_orders(df)
    deduped, removed, stats = deduplicate_orders(norm)
    assert len(deduped) == 1
    assert len(removed) == 1
    assert stats["equivalence_check"]["all_pairs_equivalent"] is True
    assert stats["exact_raw_duplicate_extra_rows"] == 0
    assert stats["disguised_duplicate_extra_rows"] == 1
    # Deterministic tie-breaker keeps 'app'
    assert deduped.iloc[0]["source_system"] == "app"


def test_duplicate_equivalence_fails_on_financial_mismatch() -> None:
    df = pd.DataFrame(
        [
            _make_sample_order(order_id="O999", gmv=500.0, _raw_row_num=0),
            _make_sample_order(order_id="O999", gmv=550.0, _raw_row_num=1),
        ]
    )
    norm, _ = normalize_orders(df)
    with pytest.raises(ValueError, match="Duplicate equivalence check FAILED"):
        verify_duplicate_equivalence(norm)


# ---------------------------------------------------------------------------
# 4. Refund parent matching (unit tests)
# ---------------------------------------------------------------------------
def test_refund_inherits_parent_date_city_and_night_day() -> None:
    # Parent placed at 2026-09-27 22:00 IST (pre-launch DAY),
    # Refund occurs 6 hours later at 2026-09-28 04:00 IST (post-launch date!).
    df = pd.DataFrame(
        [
            _make_sample_order(
                order_id="O500",
                city="Bombay",
                store_id="SMUM04",
                created_at="2026-09-27 22:00:00",
                status="DELIVERED",
                gmv=400.0,
                discount=0.0,
                delivery_fee=15.0,
                promised_minutes=10,
                delivered_minutes=9.0,
                _raw_row_num=0,
            ),
            _make_sample_order(
                order_id="O500-R",
                city="mumbai",
                store_id="SMUM04",
                created_at="2026-09-28 04:00:00",
                status="REFUNDED",
                gmv=-150.0,
                discount=0.0,
                delivery_fee=0.0,
                promised_minutes=10,
                delivered_minutes=None,
                _raw_row_num=1,
            ),
        ]
    )
    norm, _ = normalize_orders(df)
    parents, refunds, stats = link_refunds_to_parents(norm)

    assert len(parents) == 1
    assert len(refunds) == 1
    assert stats["matched_to_parent"] == 1
    assert refunds.iloc[0]["parent_order_id"] == "O500"
    assert refunds.iloc[0]["parent_city_clean"] == "Mumbai"
    assert refunds.iloc[0]["parent_order_date_ist"] == date(2026, 9, 27)
    assert bool(refunds.iloc[0]["parent_is_post_launch"]) is False
    assert bool(refunds.iloc[0]["parent_is_night"]) is False
    assert refunds.iloc[0]["refund_date_ist"] == date(2026, 9, 28)
    assert bool(refunds.iloc[0]["refund_crossed_date"]) is True
    assert bool(refunds.iloc[0]["refund_crossed_launch"]) is True
    assert parents.iloc[0]["net_gmv_after_refund"] == pytest.approx(250.0)


def test_refund_orphan_raises_error() -> None:
    df = pd.DataFrame(
        [
            _make_sample_order(
                order_id="O_MISSING-R",
                status="REFUNDED",
                gmv=-100.0,
                delivered_minutes=None,
            )
        ]
    )
    norm, _ = normalize_orders(df)
    with pytest.raises(ValueError, match="Orphan refund"):
        link_refunds_to_parents(norm)


# ---------------------------------------------------------------------------
# 5. Store-night spine zero-order handling (unit test)
# ---------------------------------------------------------------------------
def test_store_night_spine_preserves_zero_order_nights() -> None:
    stores = pd.DataFrame(
        [
            {"store_id": "S1", "city": "Bengaluru", "night_enabled": True},
            {"store_id": "S2", "city": "Bengaluru", "night_enabled": True},
            {"store_id": "S3", "city": "Bengaluru", "night_enabled": False},
        ]
    )
    orders = pd.DataFrame(
        [
            {
                "store_id": "S1",
                "status": "DELIVERED",
                "is_night": True,
                "order_date_ist": date(2026, 9, 28),
            },
            {
                "store_id": "S1",
                "status": "DELIVERED",
                "is_night": True,
                "order_date_ist": date(2026, 9, 28),
            },
        ]
    )
    cost_sheet = {"night_store_cost_per_store_per_night_inr": 2300.0}
    spine = build_store_night_spine(
        stores_clean=stores,
        orders_clean=orders,
        cost_sheet=cost_sheet,
        start_date="2026-09-28",
        end_date="2026-09-29",
    )
    # 2 night-enabled stores × 2 nights = 4 rows (S3 excluded)
    assert len(spine) == 4
    s1_day1 = spine[(spine["store_id"] == "S1") & (spine["night_date_ist"] == date(2026, 9, 28))].iloc[0]
    assert s1_day1["delivered_night_orders"] == 2
    assert bool(s1_day1["is_zero_order_night"]) is False
    assert s1_day1["allocated_cost_per_order_inr"] == pytest.approx(1150.0)

    s2_day1 = spine[(spine["store_id"] == "S2") & (spine["night_date_ist"] == date(2026, 9, 28))].iloc[0]
    assert s2_day1["delivered_night_orders"] == 0
    assert bool(s2_day1["is_zero_order_night"]) is True
    assert s2_day1["fixed_night_cost_inr"] == pytest.approx(2300.0)
    assert pd.isna(s2_day1["allocated_cost_per_order_inr"])


# ---------------------------------------------------------------------------
# 6. Full end-to-end integration checks on actual challenge dataset
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def pipeline_result():
    before = compute_raw_file_checksums(RAW_DATA_DIR)
    cleaned, raw_report = run_phase1_pipeline()
    after = compute_raw_file_checksums(RAW_DATA_DIR)
    return cleaned, raw_report, before, after


def test_raw_files_preserved_and_unchanged(pipeline_result) -> None:
    _, _, before, after = pipeline_result
    expected_names = set(RAW_FILES.values())
    assert set(before.keys()) == expected_names
    assert before == after


def test_full_dataset_dedup_and_reconciliation(pipeline_result) -> None:
    cleaned, raw_report, _, _ = pipeline_result
    rec = cleaned.audit["row_reconciliation"]
    dedup = cleaned.audit["deduplication"]

    assert rec["raw_orders_rows"] == 340249
    assert dedup["duplicate_rows_removed_total"] == 3702
    assert dedup["duplicate_rows_removed_non_test"] == 3685
    assert dedup["duplicate_rows_removed_test"] == 17
    assert dedup["exact_raw_duplicate_extra_rows"] == 1133
    assert dedup["disguised_duplicate_extra_rows"] == 2569
    assert dedup["exact_raw_duplicate_extra_rows"] == raw_report["orders_duplicates_raw"]["exact_raw_duplicate_extra_rows"]
    assert dedup["disguised_duplicate_extra_rows"] == raw_report["orders_duplicates_raw"]["disguised_duplicate_extra_rows"]
    assert dedup["equivalence_check"]["all_pairs_equivalent"] is True
    assert rec["reconciles_exactly"] is True
    assert cleaned.orders_clean["order_id"].is_unique
    assert raw_report["timestamps_raw"]["raw_rows_stamped_utc"] == 102224


def test_full_dataset_test_orders_excluded(pipeline_result) -> None:
    cleaned, _, _, _ = pipeline_result
    assert (cleaned.orders_clean["is_test"] == False).all()  # noqa: E712
    assert (cleaned.orders_clean["customer_id"] != "C_TEST_QA").all()
    assert (cleaned.orders_clean["discount"] <= cleaned.orders_clean["gmv"]).all()
    assert len(cleaned.orders_test_excluded) == 900
    assert cleaned.audit["test_orders_excluded"]["total_raw_test_rows"] == 917


def test_full_dataset_refund_lineage_and_tail(pipeline_result) -> None:
    cleaned, _, _, _ = pipeline_result
    ref_stats = cleaned.audit["refunds"]
    assert ref_stats["unique_refund_rows"] == 10005
    assert ref_stats["matched_to_parent"] == 10005
    assert ref_stats["orphan_refunds"] == 0
    assert ref_stats["refund_lag_hours_min"] == pytest.approx(6.0)
    assert ref_stats["refund_lag_hours_max"] == pytest.approx(6.0)
    assert ref_stats["refund_tail_after_operating_end_count"] == 36
    assert ref_stats["refund_tail_dates"] == ["2026-11-23"]
    assert (cleaned.refunds_clean["parent_status"] == "DELIVERED").all()


def test_full_dataset_store_night_spine(pipeline_result) -> None:
    cleaned, _, _, _ = pipeline_result
    spine = cleaned.store_night_spine
    assert len(spine) == EXPECTED_STORE_NIGHT_RECORDS == 896
    assert spine["night_date_ist"].min() == datetime.strptime(OPERATING_START_DATE, "%Y-%m-%d").date()
    assert spine["night_date_ist"].max() == datetime.strptime(OPERATING_END_DATE, "%Y-%m-%d").date()
    assert date(2026, 11, 23) not in set(spine["night_date_ist"])
    assert spine["delivered_night_orders"].min() >= 10
    assert (spine["fixed_night_cost_inr"] == 2300.0).all()
    assert cleaned.audit["non_enabled_store_night_delivered_orders"] == 0


def test_full_dataset_city_and_duckdb_integrity(pipeline_result) -> None:
    cleaned, _, _, _ = pipeline_result
    assert cleaned.audit["city_consistency_check"] == {
        "store_city_mismatch": 0,
        "rider_city_mismatch": 0,
        "customer_city_mismatch": 0,
    }
    assert set(cleaned.orders_clean["city_clean"].unique()) == {
        "Bengaluru", "Mumbai", "Gurugram", "Hyderabad"
    }

    assert DUCKDB_PATH.exists()
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        assert con.execute("SELECT COUNT(*) FROM orders_clean").fetchone()[0] == len(
            cleaned.orders_clean
        )
        assert con.execute("SELECT COUNT(*) FROM refunds_clean").fetchone()[0] == 10005
        assert con.execute("SELECT COUNT(*) FROM store_night_spine").fetchone()[0] == 896
        assert con.execute("SELECT COUNT(*) FROM experiment_assignment_clean").fetchone()[0] == 42000
        assert con.execute("SELECT COUNT(*) FROM cost_sheet").fetchone()[0] == 1
        assert con.execute("SELECT COUNT(*) FROM orders_clean WHERE is_test = TRUE").fetchone()[0] == 0
        # Verify on-time flag compares against promised_minutes (never hardcoded 10)
        mismatched_sla = con.execute(
            """
            SELECT COUNT(*) FROM v_orders_delivered
            WHERE is_on_time != (delivered_minutes <= promised_minutes)
            """
        ).fetchone()[0]
        assert mismatched_sla == 0
    finally:
        con.close()
