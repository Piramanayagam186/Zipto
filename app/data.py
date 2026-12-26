"""Cache dashboard aggregates for an identified DuckDB snapshot."""

from pathlib import Path

import streamlit as st

from src.config import DUCKDB_PATH
from src.dashboard_data import FilterState, fetch_overview_bundle, get_simulator_baseline, load_filter_metadata

DatabaseRevision = tuple[Path, int, int, int]


def database_revision(path: Path = DUCKDB_PATH) -> DatabaseRevision:
    stat = path.stat()
    return path, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


@st.cache_data(show_spinner=False, max_entries=8)
def filter_metadata(revision: DatabaseRevision):
    return load_filter_metadata(revision[0])


@st.cache_data(show_spinner="Reading trading results…", max_entries=64)
def overview_data(filters: FilterState, revision: DatabaseRevision) -> dict:
    return fetch_overview_bundle(filters, db_path=revision[0])


@st.cache_data(show_spinner="Reading observed baseline…", max_entries=16)
def simulator_baseline(city: str, revision: DatabaseRevision) -> dict:
    return get_simulator_baseline(city, db_path=revision[0])
