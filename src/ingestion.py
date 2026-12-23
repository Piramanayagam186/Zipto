"""Read-only data ingestion layer for Zippto Night Owl Intelligence.

Reads every source file from `data/raw/` with explicit data types so Pandas
does not silently strip whitespace, convert timestamps to the wrong timezone,
or turn empty promo codes into unexpected values.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from src.config import RAW_DATA_DIR, RAW_FILES


@dataclass(frozen=True)
class RawDataset:
    """In-memory container holding all raw source tables plus file checksums."""

    orders: pd.DataFrame
    customers: pd.DataFrame
    stores: pd.DataFrame
    riders: pd.DataFrame
    experiment_assignment: pd.DataFrame
    cost_rider_by_hour: pd.DataFrame
    cost_sheet: dict[str, Any]
    checksums: dict[str, str]


def _sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file without loading it all into RAM."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compute_raw_file_checksums(raw_dir: Path = RAW_DATA_DIR) -> dict[str, str]:
    """Return SHA-256 checksums for every file inside `raw_dir`."""
    if not raw_dir.exists():
        raise FileNotFoundError(f"Raw data directory not found: {raw_dir}")
    checksums: dict[str, str] = {}
    for file_path in sorted(raw_dir.iterdir()):
        if file_path.is_file():
            checksums[file_path.name] = _sha256_file(file_path)
    return checksums


def _parse_bool_series(series: pd.Series, col_name: str) -> pd.Series:
    """Strictly parse CSV string booleans ('True'/'False') into bool dtype."""
    mapping = {"true": True, "false": False}
    normalized = series.astype(str).str.strip().str.lower()
    unknown = sorted(set(normalized.unique()) - set(mapping.keys()))
    if unknown:
        raise ValueError(f"Unexpected boolean values in '{col_name}': {unknown}")
    return normalized.map(mapping).astype(bool)


def load_orders_raw(path: Path | None = None) -> pd.DataFrame:
    """Load `orders.csv` preserving exact raw strings for city & timestamps."""
    file_path = path or (RAW_DATA_DIR / RAW_FILES["orders"])
    df = pd.read_csv(
        file_path,
        dtype={
            "order_id": "string",
            "customer_id": "string",
            "store_id": "string",
            "rider_id": "string",
            "city": "string",
            "created_at": "string",
            "source_system": "string",
            "status": "string",
            "gmv": "float64",
            "discount": "float64",
            "delivery_fee": "float64",
            "promo_code": "string",
            "promised_minutes": "int64",
            "delivered_minutes": "float64",
            "is_test": "string",
        },
        keep_default_na=True,
    )
    df["is_test"] = _parse_bool_series(df["is_test"], "is_test")
    # Track original CSV line order (0-indexed) for deterministic deduplication.
    df["_raw_row_num"] = range(len(df))
    return df


def load_customers_raw(path: Path | None = None) -> pd.DataFrame:
    """Load `customers.csv` with explicit string IDs and parsed signup date."""
    file_path = path or (RAW_DATA_DIR / RAW_FILES["customers"])
    df = pd.read_csv(
        file_path,
        dtype={"customer_id": "string", "city": "string", "signup_date": "string"},
    )
    df["signup_date"] = pd.to_datetime(df["signup_date"], format="%Y-%m-%d").dt.date
    return df


def load_stores_raw(path: Path | None = None) -> pd.DataFrame:
    """Load `stores.csv` with strict boolean parsing for `night_enabled`."""
    file_path = path or (RAW_DATA_DIR / RAW_FILES["stores"])
    df = pd.read_csv(
        file_path,
        dtype={"store_id": "string", "city": "string", "night_enabled": "string"},
    )
    df["night_enabled"] = _parse_bool_series(df["night_enabled"], "night_enabled")
    return df


def load_riders_raw(path: Path | None = None) -> pd.DataFrame:
    """Load `riders.csv` with explicit string columns."""
    file_path = path or (RAW_DATA_DIR / RAW_FILES["riders"])
    return pd.read_csv(file_path, dtype={"rider_id": "string", "city": "string"})


def load_experiment_assignment_raw(path: Path | None = None) -> pd.DataFrame:
    """Load `experiment_assignment.csv` with parsed assignment date."""
    file_path = path or (RAW_DATA_DIR / RAW_FILES["experiment_assignment"])
    df = pd.read_csv(
        file_path,
        dtype={
            "customer_id": "string",
            "experiment_group": "string",
            "assigned_at": "string",
        },
    )
    df["assigned_at"] = pd.to_datetime(df["assigned_at"], format="%Y-%m-%d").dt.date
    return df


def load_cost_rider_by_hour_raw(path: Path | None = None) -> pd.DataFrame:
    """Load `cost_rider_by_hour.csv` mapping IST hour (0..23) -> rider payout."""
    file_path = path or (RAW_DATA_DIR / RAW_FILES["cost_rider_by_hour"])
    df = pd.read_csv(
        file_path,
        dtype={"hour": "int64", "rider_cost_per_order": "float64"},
    )
    if sorted(df["hour"].tolist()) != list(range(24)):
        raise ValueError("cost_rider_by_hour.csv must contain exact unique hours 0..23.")
    return df


def load_cost_sheet_raw(path: Path | None = None) -> dict[str, Any]:
    """Load `cost_sheet.json` containing margin, packaging, and night store costs."""
    file_path = path or (RAW_DATA_DIR / RAW_FILES["cost_sheet"])
    with file_path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    required_keys = {
        "gross_margin_on_goods",
        "packaging_cost_per_order",
        "night_store_cost_per_store_per_night_inr",
    }
    missing = required_keys - set(data.keys())
    if missing:
        raise ValueError(f"cost_sheet.json is missing required keys: {sorted(missing)}")
    return data


def load_all_raw(raw_dir: Path = RAW_DATA_DIR) -> RawDataset:
    """Load every raw dataset file and capture pre-run SHA-256 checksums."""
    checksums = compute_raw_file_checksums(raw_dir)
    return RawDataset(
        orders=load_orders_raw(raw_dir / RAW_FILES["orders"]),
        customers=load_customers_raw(raw_dir / RAW_FILES["customers"]),
        stores=load_stores_raw(raw_dir / RAW_FILES["stores"]),
        riders=load_riders_raw(raw_dir / RAW_FILES["riders"]),
        experiment_assignment=load_experiment_assignment_raw(
            raw_dir / RAW_FILES["experiment_assignment"]
        ),
        cost_rider_by_hour=load_cost_rider_by_hour_raw(
            raw_dir / RAW_FILES["cost_rider_by_hour"]
        ),
        cost_sheet=load_cost_sheet_raw(raw_dir / RAW_FILES["cost_sheet"]),
        checksums=checksums,
    )
