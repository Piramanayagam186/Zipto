"""Processed-layer persistence (Parquet + DuckDB) and Phase 1 pipeline runner.

Run with:
    .\\.venv\\Scripts\\python.exe -m src.db
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from src.cleaning import CleanedDataset, run_cleaning_pipeline
from src.config import (
    CLEANING_AUDIT_PATH,
    DUCKDB_PATH,
    PROCESSED_DATA_DIR,
    RAW_DATA_DIR,
    RAW_QUALITY_REPORT_PATH,
)
from src.data_quality import audit_raw_dataset, verify_raw_files_unchanged
from src.ingestion import compute_raw_file_checksums, load_all_raw


def save_processed_parquet(
    cleaned: CleanedDataset,
    output_dir: Path = PROCESSED_DATA_DIR,
) -> dict[str, Path]:
    """Write all cleaned and audit tables to Parquet files inside `output_dir`."""
    output_dir.mkdir(parents=True, exist_ok=True)
    tables: dict[str, pd.DataFrame] = {
        "orders_clean": cleaned.orders_clean,
        "refunds_clean": cleaned.refunds_clean,
        "store_night_spine": cleaned.store_night_spine,
        "orders_test_excluded": cleaned.orders_test_excluded,
        "orders_duplicates_removed": cleaned.orders_duplicates_removed,
        "customers_clean": cleaned.customers_clean,
        "stores_clean": cleaned.stores_clean,
        "riders_clean": cleaned.riders_clean,
        "experiment_assignment_clean": cleaned.experiment_assignment_clean,
        "cost_rider_by_hour": cleaned.cost_rider_by_hour,
    }
    saved: dict[str, Path] = {}
    for name, df in tables.items():
        path = output_dir / f"{name}.parquet"
        df.to_parquet(path, index=False, engine="pyarrow")
        saved[name] = path
    return saved


def build_duckdb_database(
    cleaned: CleanedDataset,
    parquet_paths: dict[str, Path],
    db_path: Path = DUCKDB_PATH,
) -> Path:
    """Create/refresh the local DuckDB database from processed Parquet tables."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    con = duckdb.connect(str(db_path))
    try:
        for table_name, parquet_path in parquet_paths.items():
            escaped_path = str(parquet_path).replace("\\", "/").replace("'", "''")
            con.execute(
                f"CREATE OR REPLACE TABLE {table_name} AS "
                f"SELECT * FROM read_parquet('{escaped_path}')"
            )

        # Store cost_sheet.json parameters as a single-row DuckDB table
        cost_df = pd.DataFrame(
            [
                {
                    "gross_margin_on_goods": float(cleaned.cost_sheet["gross_margin_on_goods"]),
                    "packaging_cost_per_order": float(
                        cleaned.cost_sheet["packaging_cost_per_order"]
                    ),
                    "night_store_cost_per_store_per_night_inr": float(
                        cleaned.cost_sheet["night_store_cost_per_store_per_night_inr"]
                    ),
                    "notes": str(cleaned.cost_sheet.get("notes", "")),
                }
            ]
        )
        con.register("_cost_sheet_df", cost_df)
        con.execute("CREATE OR REPLACE TABLE cost_sheet AS SELECT * FROM _cost_sheet_df")
        con.unregister("_cost_sheet_df")

        # Convenience read-only analytical views (no final Q1-Q12 KPIs yet)
        con.execute(
            """
            CREATE OR REPLACE VIEW v_orders_delivered AS
            SELECT *
            FROM orders_clean
            WHERE status = 'DELIVERED'
            """
        )
        con.execute(
            """
            CREATE OR REPLACE VIEW v_orders_post_launch_delivered AS
            SELECT *
            FROM orders_clean
            WHERE status = 'DELIVERED'
              AND is_post_launch = TRUE
            """
        )
        con.execute(
            """
            CREATE OR REPLACE VIEW v_orders_post_launch_night_delivered AS
            SELECT *
            FROM orders_clean
            WHERE status = 'DELIVERED'
              AND is_post_launch = TRUE
              AND is_night = TRUE
            """
        )
    finally:
        con.close()

    return db_path


def _write_json(data: dict[str, Any], path: Path) -> Path:
    """Write formatted JSON artifact to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, default=str)
    return path


def run_phase1_pipeline(
    raw_dir: Path = RAW_DATA_DIR,
    output_dir: Path = PROCESSED_DATA_DIR,
    db_path: Path = DUCKDB_PATH,
) -> tuple[CleanedDataset, dict[str, Any]]:
    """Run ingestion -> quality audit -> cleaning -> persistence -> integrity check."""
    raw = load_all_raw(raw_dir)
    raw_report = audit_raw_dataset(raw)
    cleaned = run_cleaning_pipeline(raw)

    parquet_paths = save_processed_parquet(cleaned, output_dir)
    build_duckdb_database(cleaned, parquet_paths, db_path)

    _write_json(raw_report, output_dir / RAW_QUALITY_REPORT_PATH.name)
    _write_json(cleaned.audit, output_dir / CLEANING_AUDIT_PATH.name)

    # Confirm zero raw files changed during execution
    after_checksums = compute_raw_file_checksums(raw_dir)
    verify_raw_files_unchanged(raw.checksums, after_checksums)

    return cleaned, raw_report


def main() -> None:
    """CLI entrypoint for Phase 1 data engineering pipeline."""
    cleaned, _ = run_phase1_pipeline()
    rec = cleaned.audit["row_reconciliation"]
    dedup = cleaned.audit["deduplication"]
    tz = cleaned.audit["normalization"]["timestamp_conversion"]
    ref = cleaned.audit["refunds"]
    spine = cleaned.audit["store_night_spine"]

    print("=== Zippto Night Owl — Phase 1 Pipeline Complete ===")
    print(f"Raw orders rows:               {rec['raw_orders_rows']:,}")
    print(f"Duplicate rows removed (total):{dedup['duplicate_rows_removed_total']:,}")
    print(f"  - Non-test duplicates:       {dedup['duplicate_rows_removed_non_test']:,}")
    print(f"  - Test duplicates:           {dedup['duplicate_rows_removed_test']:,}")
    print(f"  - Exact raw duplicates:      {dedup['exact_raw_duplicate_extra_rows']:,}")
    print(f"  - Disguised duplicates:      {dedup['disguised_duplicate_extra_rows']:,}")
    print(f"Test orders excluded (unique): {cleaned.audit['test_orders_excluded']['unique_test_orders_removed']:,}")
    print(f"Unique refunds matched (-R):   {ref['matched_to_parent']:,} / {ref['unique_refund_rows']:,}")
    print(f"Final orders_clean rows:       {rec['final_orders_clean_rows']:,}")
    print(f"Reconciles exactly:            {rec['reconciles_exactly']}")
    print(f"Raw UTC rows converted to IST: {tz['raw_rows_stamped_utc']:,}")
    print(f"  - Crossed date boundary:     {tz['utc_crossed_calendar_date']:,}")
    print(f"  - Crossed night/day:         {tz['utc_crossed_night_day_boundary']:,}")
    print(f"  - Crossed launch boundary:   {tz['utc_crossed_launch_boundary']:,}")
    print(f"Store-night spine records:     {spine['total_records']:,} ({spine['night_enabled_stores']} stores x {spine['operating_nights']} nights)")
    print(f"Zero-order nights in spine:    {spine['zero_order_nights']:,}")
    print(f"DuckDB written to:             {DUCKDB_PATH}")
    print("Raw data integrity:            VERIFIED UNCHANGED (SHA-256 match)")


if __name__ == "__main__":
    main()
