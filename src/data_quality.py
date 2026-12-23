"""Data-quality profiling and validation checks for Night Owl Intelligence.

Every function here is read-only: it measures, validates, and reports anomalies
or raises clear errors when a data-integrity assumption is violated.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from src.config import (
    CANONICAL_CITY_MAP,
    DUPLICATE_EQUIVALENCE_COLUMNS,
    REFUND_ID_SUFFIX,
    SOURCE_LEGACY_POS,
    STATUS_DELIVERED,
    STATUS_REFUNDED,
)
from src.ingestion import RawDataset


def _count_dict(series: pd.Series) -> dict[str, int]:
    """Convert value_counts() to a plain JSON-serializable dict."""
    counts = series.value_counts(dropna=False)
    return {("<NULL>" if pd.isna(k) else str(k)): int(v) for k, v in counts.items()}


def profile_table(df: pd.DataFrame, name: str, pk_col: str | None = None) -> dict[str, Any]:
    """Compute basic schema, null, and primary-key uniqueness diagnostics."""
    nulls = {col: int(cnt) for col, cnt in df.isna().sum().items() if cnt > 0}
    info: dict[str, Any] = {
        "table": name,
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "column_names": list(df.columns),
        "nulls": nulls,
    }
    if pk_col is not None:
        unique_pk = int(df[pk_col].nunique(dropna=False))
        info["primary_key"] = pk_col
        info["unique_pk"] = unique_pk
        info["duplicate_pk_extra_rows"] = int(len(df) - unique_pk)
    return info


def audit_raw_dataset(raw: RawDataset) -> dict[str, Any]:
    """Generate a complete JSON-serializable quality report of the raw data."""
    orders = raw.orders
    business_cols = [c for c in orders.columns if c != "_raw_row_num"]

    # Raw duplicate diagnostics (before normalization vs. by order_id)
    exact_raw_dup_extra = int(orders.duplicated(subset=business_cols, keep="first").sum())
    order_id_dup_mask = orders.duplicated(subset=["order_id"], keep="first")
    order_id_dup_extra = int(order_id_dup_mask.sum())
    non_test_dup_extra = int((order_id_dup_mask & ~orders["is_test"]).sum())
    test_dup_extra = int((order_id_dup_mask & orders["is_test"]).sum())

    # City spellings audit
    raw_city_counts = _count_dict(orders["city"])
    unmapped_cities = sorted(
        {
            str(c)
            for c in orders["city"].dropna().unique()
            if str(c).strip().lower() not in CANONICAL_CITY_MAP
        }
    )

    # Timestamp / UTC audit (Decision / Q11: raw rows!)
    is_utc_raw = orders["source_system"] == SOURCE_LEGACY_POS
    ts_ends_with_z = orders["created_at"].str.endswith("Z", na=False)
    utc_source_mismatch = int((is_utc_raw != ts_ends_with_z).sum())

    # Numeric anomalies
    non_refund = orders["status"] != STATUS_REFUNDED
    discount_gt_gmv_all = int((non_refund & (orders["discount"] > orders["gmv"])).sum())
    discount_gt_gmv_non_test = int(
        (non_refund & ~orders["is_test"] & (orders["discount"] > orders["gmv"])).sum()
    )
    refund_rows = orders[orders["status"] == STATUS_REFUNDED]
    refund_non_neg_gmv = int((refund_rows["gmv"] >= 0).sum())
    refund_missing_suffix = int(
        (~refund_rows["order_id"].str.endswith(REFUND_ID_SUFFIX, na=False)).sum()
    )

    # Referential integrity on raw orders
    cust_ids = set(raw.customers["customer_id"])
    exp_ids = set(raw.experiment_assignment["customer_id"])
    store_ids = set(raw.stores["store_id"])
    rider_ids = set(raw.riders["rider_id"])

    missing_cust_all = int((~orders["customer_id"].isin(cust_ids)).sum())
    missing_cust_non_test = int(
        ((~orders["is_test"]) & (~orders["customer_id"].isin(cust_ids))).sum()
    )
    missing_exp_non_test = int(
        ((~orders["is_test"]) & (~orders["customer_id"].isin(exp_ids))).sum()
    )
    missing_store = int((~orders["store_id"].isin(store_ids)).sum())
    missing_rider = int((~orders["rider_id"].isin(rider_ids)).sum())

    return {
        "tables": {
            "orders": profile_table(orders[business_cols], "orders", pk_col="order_id"),
            "customers": profile_table(raw.customers, "customers", pk_col="customer_id"),
            "stores": profile_table(raw.stores, "stores", pk_col="store_id"),
            "riders": profile_table(raw.riders, "riders", pk_col="rider_id"),
            "experiment_assignment": profile_table(
                raw.experiment_assignment,
                "experiment_assignment",
                pk_col="customer_id",
            ),
            "cost_rider_by_hour": profile_table(
                raw.cost_rider_by_hour, "cost_rider_by_hour", pk_col="hour"
            ),
        },
        "orders_duplicates_raw": {
            "exact_raw_duplicate_extra_rows": exact_raw_dup_extra,
            "duplicate_order_id_extra_rows_total": order_id_dup_extra,
            "disguised_duplicate_extra_rows": order_id_dup_extra - exact_raw_dup_extra,
            "duplicate_order_id_non_test_extra_rows": non_test_dup_extra,
            "duplicate_order_id_test_extra_rows": test_dup_extra,
            "duplicate_order_id_by_status": _count_dict(orders.loc[order_id_dup_mask, "status"]),
        },
        "city_spellings_raw": {
            "distinct_raw_city_spellings": int(orders["city"].nunique(dropna=False)),
            "counts": raw_city_counts,
            "unmapped_spellings": unmapped_cities,
        },
        "timestamps_raw": {
            "source_system_counts": _count_dict(orders["source_system"]),
            "raw_rows_stamped_utc": int(ts_ends_with_z.sum()),
            "raw_rows_naive_ist": int((~ts_ends_with_z).sum()),
            "source_vs_z_suffix_mismatch_count": utc_source_mismatch,
        },
        "status_and_test_raw": {
            "status_counts": _count_dict(orders["status"]),
            "is_test_counts": _count_dict(orders["is_test"]),
            "test_rows_total": int(orders["is_test"].sum()),
            "promo_code_counts": _count_dict(orders["promo_code"]),
            "promised_minutes_counts": _count_dict(orders["promised_minutes"]),
        },
        "anomalies_raw": {
            "discount_gt_gmv_all": discount_gt_gmv_all,
            "discount_gt_gmv_non_test": discount_gt_gmv_non_test,
            "refund_non_negative_gmv": refund_non_neg_gmv,
            "refund_missing_minus_R_suffix": refund_missing_suffix,
            "delivered_missing_minutes": int(
                (
                    (orders["status"] == STATUS_DELIVERED)
                    & orders["delivered_minutes"].isna()
                ).sum()
            ),
            "non_delivered_with_minutes": int(
                (
                    (orders["status"] != STATUS_DELIVERED)
                    & orders["delivered_minutes"].notna()
                ).sum()
            ),
        },
        "referential_integrity_raw": {
            "missing_customer_all_rows": missing_cust_all,
            "missing_customer_non_test_rows": missing_cust_non_test,
            "missing_experiment_non_test_rows": missing_exp_non_test,
            "missing_store_rows": missing_store,
            "missing_rider_rows": missing_rider,
            "customers_without_experiment": int(len(cust_ids - exp_ids)),
            "experiment_without_customer": int(len(exp_ids - cust_ids)),
        },
        "experiment_balance": {
            "group_counts": _count_dict(raw.experiment_assignment["experiment_group"]),
            "assigned_at_counts": _count_dict(raw.experiment_assignment["assigned_at"]),
        },
    }


def verify_duplicate_equivalence(orders_normalized: pd.DataFrame) -> dict[str, Any]:
    """Assert that every duplicate `order_id` pair agrees on all business fields.

    Must be called AFTER city standardization and UTC->IST conversion so that
    disguised duplicates (e.g., 'BLR' vs 'Bengaluru', or UTC vs IST representing
    the exact same instant) are compared on equal footing.

    Raises ValueError if any duplicated order_id disagrees on a business or
    financial column.
    """
    dup_mask = orders_normalized.duplicated(subset=["order_id"], keep=False)
    dup_df = orders_normalized.loc[dup_mask]

    if dup_df.empty:
        return {
            "duplicate_order_id_groups": 0,
            "duplicate_extra_rows": 0,
            "all_pairs_equivalent": True,
            "conflicting_order_ids": [],
            "conflicting_columns": {},
        }

    # Check multiplicity and column-wise uniqueness within each order_id group.
    # Use a sentinel for nulls so NaN == NaN evaluates as equal (no false mismatch).
    sentinel = "__NULL_SENTINEL__"
    check_df = dup_df[["order_id", *DUPLICATE_EQUIVALENCE_COLUMNS]].copy()
    for col in DUPLICATE_EQUIVALENCE_COLUMNS:
        check_df[col] = check_df[col].astype(object).where(check_df[col].notna(), sentinel)

    nunique_per_order = check_df.groupby("order_id", sort=False)[
        list(DUPLICATE_EQUIVALENCE_COLUMNS)
    ].nunique(dropna=False)

    conflict_mask = (nunique_per_order > 1).any(axis=1)
    conflicting_ids = nunique_per_order.index[conflict_mask].tolist()

    if conflicting_ids:
        conflicting_cols = {
            col: int((nunique_per_order[col] > 1).sum())
            for col in DUPLICATE_EQUIVALENCE_COLUMNS
            if (nunique_per_order[col] > 1).any()
        }
        sample_rows = dup_df[dup_df["order_id"].isin(conflicting_ids[:3])].sort_values(
            "order_id"
        )
        raise ValueError(
            f"Duplicate equivalence check FAILED for {len(conflicting_ids)} order_id(s). "
            f"Conflicting columns: {conflicting_cols}. "
            f"Sample rows:\n{sample_rows[['order_id', *DUPLICATE_EQUIVALENCE_COLUMNS]].to_string(index=False)}"
        )

    max_group_size = int(dup_df.groupby("order_id", sort=False).size().max())
    return {
        "duplicate_order_id_groups": int(nunique_per_order.shape[0]),
        "duplicate_extra_rows": int(len(dup_df) - nunique_per_order.shape[0]),
        "max_multiplicity": max_group_size,
        "all_pairs_equivalent": True,
        "conflicting_order_ids": [],
        "conflicting_columns": {},
    }


def verify_city_consistency(
    orders_clean: pd.DataFrame,
    customers: pd.DataFrame,
    stores: pd.DataFrame,
    riders: pd.DataFrame,
) -> dict[str, int]:
    """Verify cleaned non-test orders agree with store, rider, and customer cities."""
    merged = (
        orders_clean[["order_id", "city_clean", "store_id", "rider_id", "customer_id"]]
        .merge(stores[["store_id", "city"]].rename(columns={"city": "store_city"}), on="store_id", how="left")
        .merge(riders[["rider_id", "city"]].rename(columns={"city": "rider_city"}), on="rider_id", how="left")
        .merge(customers[["customer_id", "city"]].rename(columns={"city": "customer_city"}), on="customer_id", how="left")
    )

    store_mismatch = int((merged["city_clean"] != merged["store_city"]).sum())
    rider_mismatch = int((merged["city_clean"] != merged["rider_city"]).sum())
    customer_mismatch = int((merged["city_clean"] != merged["customer_city"]).sum())

    if store_mismatch or rider_mismatch or customer_mismatch:
        raise ValueError(
            "City consistency check FAILED: "
            f"store_mismatch={store_mismatch}, "
            f"rider_mismatch={rider_mismatch}, "
            f"customer_mismatch={customer_mismatch}"
        )

    return {
        "store_city_mismatch": store_mismatch,
        "rider_city_mismatch": rider_mismatch,
        "customer_city_mismatch": customer_mismatch,
    }


def verify_raw_files_unchanged(
    before_checksums: dict[str, str],
    after_checksums: dict[str, str],
) -> None:
    """Assert that zero raw files were added, removed, or modified."""
    if before_checksums != after_checksums:
        raise RuntimeError(
            "RAW DATA INTEGRITY VIOLATION: SHA-256 checksums changed during pipeline execution!"
        )
