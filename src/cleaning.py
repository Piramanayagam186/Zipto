"""Deterministic, auditable data-cleaning pipeline for Night Owl Intelligence.

Pipeline order (following authoritative Decisions 2-5):
1. Normalize all 13 raw city spellings into the 4 canonical cities.
2. Convert timestamps explicitly by source system (`app` = IST, `legacy_pos` = UTC -> IST).
3. Validate duplicate equivalence across ALL business/financial fields.
4. Deduplicate deterministically on `order_id` (3,702 extra raw rows removed;
   3,685 non-test + 17 test audited separately).
5. Separate test orders (`is_test = True`) from business-ready analytical tables.
6. Separate refund rows (`status = 'REFUNDED'`), match each to its parent order
   via the `-R` suffix, and inherit parent date, city, and night/day attributes.
7. Validate referential integrity & city consistency against dimension tables.
8. Build the explicit store-night spine: 16 night-enabled stores × 56 operating
   nights (2026-09-28 through 2026-11-22) = 896 records.
9. Attach reference unit-cost lookup fields (rider cost & packaging cost)
   without baking final Q1-Q12 KPI aggregations into the cleaning layer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from src.config import (
    CANONICAL_CITY_MAP,
    LAUNCH_TIMESTAMP_IST,
    NIGHT_HOURS,
    OPERATING_END_DATE,
    OPERATING_START_DATE,
    REFUND_ID_SUFFIX,
    SOURCE_APP,
    SOURCE_LEGACY_POS,
    STATUS_DELIVERED,
    STATUS_REFUNDED,
    VALID_SOURCE_SYSTEMS,
)
from src.data_quality import (
    verify_city_consistency,
    verify_duplicate_equivalence,
)
from src.ingestion import RawDataset


@dataclass(frozen=True)
class CleanedDataset:
    """Outputs of Phase 1 cleaning, preserving full audit trails."""

    orders_clean: pd.DataFrame          # Non-test unique DELIVERED + CANCELLED orders
    refunds_clean: pd.DataFrame         # Non-test unique REFUNDED rows with parent lineage
    store_night_spine: pd.DataFrame     # Explicit 16 × 56 = 896 store-night records
    orders_test_excluded: pd.DataFrame  # Unique test orders removed from analytics
    orders_duplicates_removed: pd.DataFrame  # Removed duplicate rows (audit trail)
    customers_clean: pd.DataFrame
    stores_clean: pd.DataFrame
    riders_clean: pd.DataFrame
    experiment_assignment_clean: pd.DataFrame
    cost_rider_by_hour: pd.DataFrame
    cost_sheet: dict[str, Any]
    audit: dict[str, Any]


def normalize_city_series(city_series: pd.Series) -> pd.Series:
    """Standardize raw city spellings into canonical names; fail on unknowns."""
    stripped_lower = city_series.astype("string").str.strip().str.lower()
    unknown_mask = stripped_lower.isna() | (~stripped_lower.isin(CANONICAL_CITY_MAP.keys()))
    if unknown_mask.any():
        unknown_vals = sorted(
            {"<NULL>" if pd.isna(v) else repr(str(v)) for v in city_series[unknown_mask].unique()}
        )
        raise ValueError(f"Unmapped city spelling(s) found: {unknown_vals}")
    return stripped_lower.map(CANONICAL_CITY_MAP).astype("string")


def convert_timestamps_to_ist(
    created_at: pd.Series,
    source_system: pd.Series,
) -> tuple[pd.Series, pd.Series, dict[str, int]]:
    """Explicitly convert timestamps to naive IST wall-clock datetime64[ns].

    Rules:
    - `app` rows are stamped directly in IST (`YYYY-MM-DD HH:MM:SS`).
    - `legacy_pos` rows are stamped in UTC (`YYYY-MM-DDTHH:MM:SSZ`) and converted
      to IST by adding +05:30.

    Returns:
        (created_at_ist, is_utc_raw, shift_stats)
    """
    unknown_sources = sorted(
        set(source_system.dropna().unique()) - VALID_SOURCE_SYSTEMS
    )
    if unknown_sources or source_system.isna().any():
        raise ValueError(f"Unknown or null source_system values: {unknown_sources}")

    is_utc = (source_system == SOURCE_LEGACY_POS).astype(bool)
    is_app = (source_system == SOURCE_APP).astype(bool)

    result = pd.Series(pd.NaT, index=created_at.index, dtype="datetime64[ns]")

    # 1. `app` timestamps: naive IST wall-clock
    app_vals = created_at[is_app]
    if not app_vals.empty:
        if app_vals.str.endswith("Z", na=False).any():
            raise ValueError("Found 'Z' UTC suffix on an 'app' source_system row.")
        parsed_app = pd.to_datetime(app_vals, format="%Y-%m-%d %H:%M:%S", errors="raise")
        result.loc[is_app] = parsed_app

    # 2. `legacy_pos` timestamps: UTC -> IST (+05:30), then drop tzinfo to keep
    # unambiguous IST wall-clock timestamps for Parquet and DuckDB.
    pos_vals = created_at[is_utc]
    raw_utc_naive = pd.Series(pd.NaT, index=pos_vals.index, dtype="datetime64[ns]")
    if not pos_vals.empty:
        if (~pos_vals.str.endswith("Z", na=False)).any():
            raise ValueError("Found 'legacy_pos' row missing trailing 'Z' UTC indicator.")
        parsed_utc = pd.to_datetime(
            pos_vals, format="%Y-%m-%dT%H:%M:%SZ", utc=True, errors="raise"
        )
        raw_utc_naive = parsed_utc.dt.tz_convert("UTC").dt.tz_localize(None)
        converted_ist = parsed_utc.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
        result.loc[is_utc] = converted_ist

    if result.isna().any():
        raise ValueError("Timestamp conversion produced unexpected null values.")

    # Measure exact impact of UTC -> IST conversion on boundary classifications
    utc_crossed_date = 0
    utc_crossed_night_day = 0
    utc_crossed_launch = 0
    if not pos_vals.empty:
        ist_slice = result.loc[is_utc]
        utc_crossed_date = int((raw_utc_naive.dt.date != ist_slice.dt.date).sum())
        utc_night = raw_utc_naive.dt.hour.isin(NIGHT_HOURS)
        ist_night = ist_slice.dt.hour.isin(NIGHT_HOURS)
        utc_crossed_night_day = int((utc_night != ist_night).sum())
        utc_crossed_launch = int(
            ((raw_utc_naive < LAUNCH_TIMESTAMP_IST) & (ist_slice >= LAUNCH_TIMESTAMP_IST)).sum()
        )

    stats = {
        "raw_rows_stamped_utc": int(is_utc.sum()),
        "raw_rows_ist_app": int(is_app.sum()),
        "utc_crossed_calendar_date": utc_crossed_date,
        "utc_crossed_night_day_boundary": utc_crossed_night_day,
        "utc_crossed_launch_boundary": utc_crossed_launch,
    }
    return result, is_utc, stats


def add_time_classification(df: pd.DataFrame, ts_col: str = "created_at_ist") -> pd.DataFrame:
    """Derive IST date, hour, night/day flag, and launch-window flag."""
    out = df.copy()
    out["order_date_ist"] = out[ts_col].dt.date
    out["ist_hour"] = out[ts_col].dt.hour.astype("int64")
    out["is_night"] = out["ist_hour"].isin(NIGHT_HOURS).astype(bool)
    out["period_bucket"] = np.where(out["is_night"], "night", "day")
    out["is_post_launch"] = (out[ts_col] >= LAUNCH_TIMESTAMP_IST).astype(bool)
    return out


def normalize_orders(orders_raw: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Apply city normalization, UTC->IST conversion, and time classification."""
    df = orders_raw.copy()
    df["city_raw"] = df["city"]
    df["city_clean"] = normalize_city_series(df["city"])
    city_spelling_changed = int((df["city_raw"] != df["city_clean"]).sum())

    df["created_at_raw"] = df["created_at"]
    created_at_ist, is_utc_raw, tz_stats = convert_timestamps_to_ist(
        df["created_at"], df["source_system"]
    )
    df["created_at_ist"] = created_at_ist
    df["is_utc_raw"] = is_utc_raw
    df = add_time_classification(df, "created_at_ist")

    # Preserve clean column name `city` as canonical while keeping `city_raw`.
    df["city"] = df["city_clean"]

    stats = {
        "rows_with_city_spelling_changed": city_spelling_changed,
        "timestamp_conversion": tz_stats,
    }
    return df, stats


def deduplicate_orders(
    orders_norm: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Validate duplicate equivalence, then remove duplicate `order_id` rows.

    Tie-breaking rule (deterministic): prefer `app` over `legacy_pos`, then
    earliest original CSV row number.
    """
    equiv_stats = verify_duplicate_equivalence(orders_norm)

    # Sort deterministically so re-runs always keep the exact same record.
    work = orders_norm.copy()
    work["_source_rank"] = np.where(work["source_system"] == SOURCE_APP, 0, 1)
    sort_cols = ["order_id", "_source_rank"]
    if "_raw_row_num" in work.columns:
        sort_cols.append("_raw_row_num")
    work = work.sort_values(sort_cols, kind="mergesort")

    is_dup_extra = work.duplicated(subset=["order_id"], keep="first")
    removed = work.loc[is_dup_extra].drop(columns=["_source_rank"]).copy()
    deduped = work.loc[~is_dup_extra].drop(columns=["_source_rank"]).copy()

    if "_raw_row_num" in deduped.columns:
        deduped = deduped.sort_values("_raw_row_num", kind="mergesort").reset_index(drop=True)
    else:
        deduped = deduped.reset_index(drop=True)
    removed = removed.reset_index(drop=True)

    # Exact raw duplicates (compare true raw city & timestamp strings before
    # normalization so disguised city-only / timestamp-only copies are counted
    # accurately as disguised, matching `raw_quality_report.json`).
    raw_city_col = "city_raw" if "city_raw" in orders_norm.columns else "city"
    raw_ts_col = "created_at_raw" if "created_at_raw" in orders_norm.columns else "created_at"
    audit_cols = [
        "order_id",
        "customer_id",
        "store_id",
        "rider_id",
        raw_city_col,
        raw_ts_col,
        "source_system",
        "status",
        "gmv",
        "discount",
        "delivery_fee",
        "promo_code",
        "promised_minutes",
        "delivered_minutes",
        "is_test",
    ]
    exact_raw_dup_count = int(orders_norm.duplicated(subset=audit_cols, keep="first").sum())

    status_breakdown = {
        str(k): int(v) for k, v in removed["status"].value_counts().items()
    }
    stats = {
        "rows_before_dedup": int(len(orders_norm)),
        "rows_after_dedup": int(len(deduped)),
        "duplicate_rows_removed_total": int(len(removed)),
        "duplicate_rows_removed_non_test": int((~removed["is_test"]).sum()),
        "duplicate_rows_removed_test": int(removed["is_test"].sum()),
        "exact_raw_duplicate_extra_rows": exact_raw_dup_count,
        "disguised_duplicate_extra_rows": int(len(removed)) - exact_raw_dup_count,
        "removed_by_status": status_breakdown,
        "equivalence_check": equiv_stats,
    }
    return deduped, removed, stats


def link_refunds_to_parents(
    orders_non_test: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Split refunds from non-refund orders and link via the `-R` suffix.

    Refund rows keep their own refund timestamps (`refund_created_at_ist`,
    `refund_date_ist`, `refund_ist_hour`) AND inherit their parent order's
    original date, city, store, customer, and night/day / launch classification
    (Decision 5).
    """
    is_refund = orders_non_test["status"] == STATUS_REFUNDED
    refunds_raw = orders_non_test.loc[is_refund].copy()
    parents = orders_non_test.loc[~is_refund].copy().reset_index(drop=True)

    # Validate every refund ID ends with '-R'
    missing_suffix = ~refunds_raw["order_id"].str.endswith(REFUND_ID_SUFFIX, na=False)
    if missing_suffix.any():
        bad_ids = refunds_raw.loc[missing_suffix, "order_id"].head(5).tolist()
        raise ValueError(f"Refund row(s) missing '{REFUND_ID_SUFFIX}' suffix: {bad_ids}")

    # Derive parent_order_id by stripping the trailing '-R'
    refunds_raw["parent_order_id"] = refunds_raw["order_id"].str[: -len(REFUND_ID_SUFFIX)]

    # Verify refund GMV is strictly negative
    if (refunds_raw["gmv"] >= 0).any():
        bad = refunds_raw.loc[refunds_raw["gmv"] >= 0, ["order_id", "gmv"]].head(5)
        raise ValueError(f"Found refund rows with non-negative GMV:\n{bad}")

    parent_lookup = parents[
        [
            "order_id",
            "customer_id",
            "store_id",
            "city_clean",
            "created_at_ist",
            "order_date_ist",
            "ist_hour",
            "is_night",
            "period_bucket",
            "is_post_launch",
            "status",
            "gmv",
            "discount",
        ]
    ].rename(
        columns={
            "order_id": "parent_order_id",
            "customer_id": "parent_customer_id",
            "store_id": "parent_store_id",
            "city_clean": "parent_city_clean",
            "created_at_ist": "parent_created_at_ist",
            "order_date_ist": "parent_order_date_ist",
            "ist_hour": "parent_ist_hour",
            "is_night": "parent_is_night",
            "period_bucket": "parent_period_bucket",
            "is_post_launch": "parent_is_post_launch",
            "status": "parent_status",
            "gmv": "parent_gmv",
            "discount": "parent_discount",
        }
    )

    refunds = refunds_raw.merge(parent_lookup, on="parent_order_id", how="left", validate="many_to_one")

    # Fail fast if any refund cannot be matched to a parent order
    orphans = refunds["parent_status"].isna()
    if orphans.any():
        bad_ids = refunds.loc[orphans, ["order_id", "parent_order_id"]].head(5)
        raise ValueError(f"Orphan refund row(s) with no matching parent order:\n{bad_ids}")

    # Rename refund's own timestamps explicitly so they are never confused with parent's
    refunds = refunds.rename(
        columns={
            "order_id": "refund_order_id",
            "created_at_ist": "refund_created_at_ist",
            "order_date_ist": "refund_date_ist",
            "ist_hour": "refund_ist_hour",
            "is_night": "refund_event_is_night",
            "period_bucket": "refund_event_period_bucket",
            "is_post_launch": "refund_event_is_post_launch",
            "gmv": "refund_amount_signed",
        }
    )
    refunds["refunded_gmv_abs"] = refunds["refund_amount_signed"].abs()
    refunds["refund_lag_hours"] = (
        (refunds["refund_created_at_ist"] - refunds["parent_created_at_ist"]).dt.total_seconds()
        / 3600.0
    )
    refunds["refund_is_full"] = (
        (refunds["refunded_gmv_abs"] - refunds["parent_gmv"]).abs() < 0.02
    ).astype(bool)
    refunds["refund_crossed_date"] = (
        refunds["refund_date_ist"] != refunds["parent_order_date_ist"]
    ).astype(bool)
    refunds["refund_crossed_night_day"] = (
        refunds["refund_event_is_night"] != refunds["parent_is_night"]
    ).astype(bool)
    refunds["refund_crossed_launch"] = (
        refunds["refund_event_is_post_launch"] != refunds["parent_is_post_launch"]
    ).astype(bool)

    # Check if any refund spilled past OPERATING_END_DATE (e.g. 2026-11-23 tail)
    op_end_date = pd.to_datetime(OPERATING_END_DATE).date()
    refund_tail_mask = refunds["refund_date_ist"] > op_end_date

    # Aggregate refund impact onto parent orders (for convenient SQL/BI joins)
    refund_agg = (
        refunds.groupby("parent_order_id", as_index=False)
        .agg(
            refund_count=("refund_order_id", "count"),
            refund_amount_signed=("refund_amount_signed", "sum"),
            refunded_gmv_abs=("refunded_gmv_abs", "sum"),
            refund_order_id=("refund_order_id", "first"),
        )
        .rename(columns={"parent_order_id": "order_id"})
    )

    parents = parents.merge(refund_agg, on="order_id", how="left", validate="one_to_one")
    parents["refund_count"] = parents["refund_count"].fillna(0).astype("int64")
    parents["has_refund"] = (parents["refund_count"] > 0).astype(bool)
    parents["refund_amount_signed"] = parents["refund_amount_signed"].fillna(0.0).astype("float64")
    parents["refunded_gmv_abs"] = parents["refunded_gmv_abs"].fillna(0.0).astype("float64")
    parents["net_gmv_after_refund"] = (parents["gmv"] + parents["refund_amount_signed"]).astype(
        "float64"
    )

    # Order clean columns neatly and drop internal tracking column
    if "_raw_row_num" in parents.columns:
        parents = parents.drop(columns=["_raw_row_num"])
    if "_raw_row_num" in refunds.columns:
        refunds = refunds.drop(columns=["_raw_row_num"])

    # Keep inherited parent classifications as the primary columns on refunds_clean
    refunds = refunds.reset_index(drop=True)

    # Validate non-refund date bounds vs operating end date
    max_parent_date = parents["order_date_ist"].max()
    parent_after_op_end = int((parents["order_date_ist"] > op_end_date).sum())
    if parent_after_op_end > 0:
        raise ValueError(
            f"Found {parent_after_op_end} non-refund order(s) after OPERATING_END_DATE "
            f"({OPERATING_END_DATE}); max date is {max_parent_date}."
        )

    stats = {
        "unique_refund_rows": int(len(refunds)),
        "matched_to_parent": int((~orphans).sum()),
        "orphan_refunds": int(orphans.sum()),
        "parent_status_counts": {
            str(k): int(v) for k, v in refunds["parent_status"].value_counts().items()
        },
        "full_refunds": int(refunds["refund_is_full"].sum()),
        "partial_refunds": int((~refunds["refund_is_full"]).sum()),
        "exceeds_parent_gmv": int((refunds["refunded_gmv_abs"] > refunds["parent_gmv"] + 0.02).sum()),
        "refund_crossed_calendar_date": int(refunds["refund_crossed_date"].sum()),
        "refund_crossed_night_day": int(refunds["refund_crossed_night_day"].sum()),
        "refund_crossed_launch_boundary": int(refunds["refund_crossed_launch"].sum()),
        "refund_lag_hours_min": float(refunds["refund_lag_hours"].min()) if not refunds.empty else None,
        "refund_lag_hours_max": float(refunds["refund_lag_hours"].max()) if not refunds.empty else None,
        "refund_tail_after_operating_end_count": int(refund_tail_mask.sum()),
        "refund_tail_dates": sorted({str(d) for d in refunds.loc[refund_tail_mask, "refund_date_ist"]}),
    }
    return parents, refunds, stats


def build_store_night_spine(
    stores_clean: pd.DataFrame,
    orders_clean: pd.DataFrame,
    cost_sheet: dict[str, Any],
    start_date: str = OPERATING_START_DATE,
    end_date: str = OPERATING_END_DATE,
) -> pd.DataFrame:
    """Build the explicit store-night spine for fixed night store cost allocation.

    Per Decision 3:
    - 16 night-enabled stores × 56 operating nights (2026-09-28..2026-11-22) = 896 rows.
    - Each store-night carries the fixed cost (INR 2,300 from cost_sheet.json).
    - Zero-order nights are PRESERVED (never dropped!) with
      `allocated_cost_per_order_inr = NaN` and `is_zero_order_night = True`.
    """
    night_stores = stores_clean.loc[stores_clean["night_enabled"], ["store_id", "city"]].copy()
    night_dates = pd.date_range(start=start_date, end=end_date, freq="D").date

    # Explicit Cartesian product (CROSS JOIN)
    spine = night_stores.assign(_key=1).merge(
        pd.DataFrame({"night_date_ist": night_dates, "_key": 1}),
        on="_key",
        how="inner",
    ).drop(columns=["_key"])

    fixed_cost = float(cost_sheet["night_store_cost_per_store_per_night_inr"])
    spine["fixed_night_cost_inr"] = fixed_cost

    # Count cleaned DELIVERED night orders inside the operating window
    start_d = pd.to_datetime(start_date).date()
    end_d = pd.to_datetime(end_date).date()
    delivered_night = orders_clean.loc[
        (orders_clean["status"] == STATUS_DELIVERED)
        & (orders_clean["is_night"])
        & (orders_clean["order_date_ist"] >= start_d)
        & (orders_clean["order_date_ist"] <= end_d)
    ]

    counts = (
        delivered_night.groupby(["store_id", "order_date_ist"], as_index=False)
        .size()
        .rename(
            columns={
                "order_date_ist": "night_date_ist",
                "size": "delivered_night_orders",
            }
        )
    )

    spine = spine.merge(
        counts,
        on=["store_id", "night_date_ist"],
        how="left",
        validate="one_to_one",
    )
    spine["delivered_night_orders"] = spine["delivered_night_orders"].fillna(0).astype("int64")
    spine["is_zero_order_night"] = (spine["delivered_night_orders"] == 0).astype(bool)
    spine["allocated_cost_per_order_inr"] = np.where(
        spine["delivered_night_orders"] > 0,
        spine["fixed_night_cost_inr"] / spine["delivered_night_orders"],
        np.nan,
    )

    spine = spine.sort_values(["night_date_ist", "store_id"]).reset_index(drop=True)
    return spine


def run_cleaning_pipeline(raw: RawDataset) -> CleanedDataset:
    """Execute the full Phase 1 cleaning pipeline and return cleaned tables + audit."""
    # Step 1 & 2: City standardization & explicit UTC -> IST conversion
    orders_norm, norm_stats = normalize_orders(raw.orders)

    # Step 3 & 4: Validate duplicate equivalence & deduplicate deterministically
    orders_dedup, dup_removed, dedup_stats = deduplicate_orders(orders_norm)
    del orders_norm
    dedup_count = len(orders_dedup)

    # Step 5: Exclude test orders from analytical tables (preserve for audit)
    is_test_mask = orders_dedup["is_test"]
    orders_test_excluded = (
        orders_dedup.loc[is_test_mask].drop(columns=["_raw_row_num"], errors="ignore").reset_index(drop=True)
    )
    orders_non_test = orders_dedup.loc[~is_test_mask].copy()

    # Step 6: Separate refunds & link to parents via '-R' suffix
    orders_clean, refunds_clean, refund_stats = link_refunds_to_parents(orders_non_test)
    del orders_non_test, orders_dedup, is_test_mask

    # Step 7: Dimension table prep & integrity checks
    customers_clean = raw.customers.copy()
    stores_clean = raw.stores.copy()
    riders_clean = raw.riders.copy()
    exp_clean = raw.experiment_assignment.copy()

    city_check = verify_city_consistency(
        orders_clean, customers_clean, stores_clean, riders_clean
    )

    # Attach clean reference lookups (store night_enabled, rider cost, packaging cost)
    # so Phase 2 SQL/unit-economics queries remain simple and consistent.
    orders_clean = orders_clean.merge(
        stores_clean[["store_id", "night_enabled"]],
        on="store_id",
        how="left",
        validate="many_to_one",
    )
    orders_clean = orders_clean.merge(
        raw.cost_rider_by_hour.rename(columns={"hour": "ist_hour"}),
        on="ist_hour",
        how="left",
        validate="many_to_one",
    )
    orders_clean["packaging_cost_per_order"] = float(raw.cost_sheet["packaging_cost_per_order"])
    orders_clean["is_on_time"] = np.where(
        orders_clean["delivered_minutes"].notna(),
        orders_clean["delivered_minutes"] <= orders_clean["promised_minutes"],
        pd.NA,
    )

    # Step 8: Build explicit store-night spine (16 × 56 = 896 records)
    store_night_spine = build_store_night_spine(
        stores_clean=stores_clean,
        orders_clean=orders_clean,
        cost_sheet=raw.cost_sheet,
        start_date=OPERATING_START_DATE,
        end_date=OPERATING_END_DATE,
    )

    # Verify non-night-enabled stores have zero delivered night orders
    non_enabled_night_delivered = int(
        (
            (orders_clean["status"] == STATUS_DELIVERED)
            & (orders_clean["is_night"])
            & (~orders_clean["night_enabled"])
        ).sum()
    )

    audit: dict[str, Any] = {
        "row_reconciliation": {
            "raw_orders_rows": int(len(raw.orders)),
            "minus_duplicate_rows_removed_total": int(len(dup_removed)),
            "after_dedup_unique_order_ids": dedup_count,
            "minus_test_orders_excluded_unique": int(len(orders_test_excluded)),
            "minus_unique_refund_rows_separated": int(len(refunds_clean)),
            "final_orders_clean_rows": int(len(orders_clean)),
            "final_orders_clean_by_status": {
                str(k): int(v) for k, v in orders_clean["status"].value_counts().items()
            },
            "reconciles_exactly": (
                len(raw.orders)
                - len(dup_removed)
                - len(orders_test_excluded)
                - len(refunds_clean)
                == len(orders_clean)
            ),
        },
        "normalization": norm_stats,
        "deduplication": dedup_stats,
        "test_orders_excluded": {
            "unique_test_orders_removed": int(len(orders_test_excluded)),
            "duplicate_test_rows_removed_earlier": int(dedup_stats["duplicate_rows_removed_test"]),
            "total_raw_test_rows": int(raw.orders["is_test"].sum()),
            "by_status": {
                str(k): int(v) for k, v in orders_test_excluded["status"].value_counts().items()
            },
        },
        "refunds": refund_stats,
        "city_consistency_check": city_check,
        "non_enabled_store_night_delivered_orders": non_enabled_night_delivered,
        "date_bounds_orders_clean": {
            "min_created_at_ist": str(orders_clean["created_at_ist"].min()),
            "max_created_at_ist": str(orders_clean["created_at_ist"].max()),
            "min_order_date_ist": str(orders_clean["order_date_ist"].min()),
            "max_order_date_ist": str(orders_clean["order_date_ist"].max()),
            "pre_launch_days": int(
                orders_clean.loc[~orders_clean["is_post_launch"], "order_date_ist"].nunique()
            ),
            "post_launch_days": int(
                orders_clean.loc[orders_clean["is_post_launch"], "order_date_ist"].nunique()
            ),
        },
        "store_night_spine": {
            "start_date": OPERATING_START_DATE,
            "end_date": OPERATING_END_DATE,
            "night_enabled_stores": int(stores_clean["night_enabled"].sum()),
            "operating_nights": int(store_night_spine["night_date_ist"].nunique()),
            "total_records": int(len(store_night_spine)),
            "zero_order_nights": int(store_night_spine["is_zero_order_night"].sum()),
            "min_delivered_orders_per_store_night": int(
                store_night_spine["delivered_night_orders"].min()
            ),
            "max_delivered_orders_per_store_night": int(
                store_night_spine["delivered_night_orders"].max()
            ),
            "total_fixed_night_cost_inr": float(store_night_spine["fixed_night_cost_inr"].sum()),
        },
        "raw_file_checksums_sha256": raw.checksums,
    }

    return CleanedDataset(
        orders_clean=orders_clean,
        refunds_clean=refunds_clean,
        store_night_spine=store_night_spine,
        orders_test_excluded=orders_test_excluded,
        orders_duplicates_removed=dup_removed,
        customers_clean=customers_clean,
        stores_clean=stores_clean,
        riders_clean=riders_clean,
        experiment_assignment_clean=exp_clean,
        cost_rider_by_hour=raw.cost_rider_by_hour.copy(),
        cost_sheet=raw.cost_sheet,
        audit=audit,
    )
