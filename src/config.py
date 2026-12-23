"""Central configuration and authoritative business definitions for Night Owl Intelligence.

All dates, timestamps, city mappings, and file paths live here so that every
module in the pipeline uses the exact same rules with zero magic strings.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Project directories & files
# ---------------------------------------------------------------------------
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
RAW_DATA_DIR: Path = PROJECT_ROOT / "data" / "raw"
PROCESSED_DATA_DIR: Path = PROJECT_ROOT / "data" / "processed"
DUCKDB_PATH: Path = PROCESSED_DATA_DIR / "night_owl.duckdb"
CLEANING_AUDIT_PATH: Path = PROCESSED_DATA_DIR / "cleaning_audit.json"
RAW_QUALITY_REPORT_PATH: Path = PROCESSED_DATA_DIR / "raw_quality_report.json"

RAW_FILES: dict[str, str] = {
    "orders": "orders.csv",
    "customers": "customers.csv",
    "stores": "stores.csv",
    "riders": "riders.csv",
    "experiment_assignment": "experiment_assignment.csv",
    "cost_rider_by_hour": "cost_rider_by_hour.csv",
    "cost_sheet": "cost_sheet.json",
    "questions": "questions.md",
    "readme": "README.md",
}

# ---------------------------------------------------------------------------
# Authoritative time & business-window definitions (Decisions 3 & 5)
# ---------------------------------------------------------------------------
IST_TZ = timezone(timedelta(hours=5, minutes=30), name="IST")
IST_OFFSET = timedelta(hours=5, minutes=30)

# Night delivery launched at 2026-09-28 00:00:00 IST.
# Stored as naive IST wall-clock string/timestamp for unambiguous comparison
# against `created_at_ist` across Pandas, Parquet, and DuckDB.
LAUNCH_TIMESTAMP_IST_STR: str = "2026-09-28 00:00:00"
LAUNCH_TIMESTAMP_IST: datetime = datetime(2026, 9, 28, 0, 0, 0)

# Night = 00:00:00 through 03:59:59 IST. Everything else is Day.
NIGHT_HOURS: frozenset[int] = frozenset({0, 1, 2, 3})

# Authoritative operating window for the post-launch store-night spine (Decision 3).
# 2026-09-28 through 2026-11-22 inclusive = 56 nights × 16 night-enabled stores = 896 records.
# Excludes the 2026-11-23 refund-tail date (which has zero non-refund orders).
OPERATING_START_DATE: str = "2026-09-28"
OPERATING_END_DATE: str = "2026-11-22"
EXPECTED_OPERATING_NIGHTS: int = 56
EXPECTED_NIGHT_ENABLED_STORES: int = 16
EXPECTED_STORE_NIGHT_RECORDS: int = EXPECTED_OPERATING_NIGHTS * EXPECTED_NIGHT_ENABLED_STORES

# ---------------------------------------------------------------------------
# Source systems & timezone rules
# ---------------------------------------------------------------------------
SOURCE_APP: str = "app"  # Naive timestamps stamped directly in IST
SOURCE_LEGACY_POS: str = "legacy_pos"  # ISO-8601 UTC timestamps ending in 'Z'
VALID_SOURCE_SYSTEMS: frozenset[str] = frozenset({SOURCE_APP, SOURCE_LEGACY_POS})

# ---------------------------------------------------------------------------
# Canonical city normalization (all 13 observed raw spellings -> 4 cities)
# ---------------------------------------------------------------------------
OBSERVED_RAW_CITY_SPELLINGS: tuple[str, ...] = (
    "Bengaluru",
    "bengaluru ",
    "Bangalore",
    "BLR",
    "Mumbai",
    "Bombay",
    "mumbai",
    "Gurugram",
    "Gurgaon",
    "gurugram",
    "Hyderabad",
    "hyderabad ",
    "Hyd",
)

# Keys are lowercased + stripped raw city strings.
CANONICAL_CITY_MAP: dict[str, str] = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}

CANONICAL_CITIES: frozenset[str] = frozenset(
    {"Bengaluru", "Mumbai", "Gurugram", "Hyderabad"}
)

# ---------------------------------------------------------------------------
# Order statuses & duplicate-equivalence comparison columns
# ---------------------------------------------------------------------------
STATUS_DELIVERED: str = "DELIVERED"
STATUS_CANCELLED: str = "CANCELLED"
STATUS_REFUNDED: str = "REFUNDED"
REFUND_ID_SUFFIX: str = "-R"

# Fields that MUST agree across every duplicate `order_id` pair after city
# normalization and UTC->IST conversion (ignores raw city, raw timestamp string,
# and source_system).
DUPLICATE_EQUIVALENCE_COLUMNS: tuple[str, ...] = (
    "customer_id",
    "store_id",
    "rider_id",
    "city_clean",
    "created_at_ist",
    "status",
    "gmv",
    "discount",
    "delivery_fee",
    "promo_code",
    "promised_minutes",
    "delivered_minutes",
    "is_test",
)
