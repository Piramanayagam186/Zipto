"""Read-only analytical data access and filter engine for the Night Owl dashboard.

All numbers are computed dynamically from `data/processed/night_owl.duckdb` using the
validated Phase 1/2 business definitions and `src/unit_economics.py`.

Fixed-cost accounting rules:
- Night store fixed cost is anchored on `store_night_spine` filtered by city, store, and IST dates.
- Zero-order store-nights retain their fixed cost in totals and per-order rates.
- When filtered by **Hour Band** (a subset of 00:00-03:59) or **Experiment Group**
  (`free_delivery` / `control`), fixed store-night cost is NOT double-counted and is
  explicitly flagged as **shift-level / unallocated** (variable CM shown clearly).
- Ratios (AOV, on-time %, refund %, repeat %, CM/order) are ALWAYS computed from aggregated
  numerators and denominators — never averaged from precomputed ratios.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from src.config import DUCKDB_PATH, OPERATING_END_DATE, OPERATING_START_DATE
from src.unit_economics import CostParams, compute_break_even, read_cost_params

DEFAULT_START_DATE: date = date.fromisoformat(OPERATING_START_DATE)
DEFAULT_END_DATE: date = date.fromisoformat(OPERATING_END_DATE)

HOUR_BAND_OPTIONS: tuple[str, ...] = (
    "All hours (00:00–23:59)",
    "Night (00:00–03:59)",
    "Day (04:00–23:59)",
    "00:00–00:59 IST",
    "01:00–01:59 IST",
    "02:00–02:59 IST",
    "03:00–03:59 IST",
)

EXPERIMENT_GROUP_OPTIONS: tuple[str, ...] = (
    "All users",
    "free_delivery",
    "control",
)


@dataclass(frozen=True)
class FilterState:
    """Global dashboard filter selection."""

    city: str = "All cities"
    store_id: str = "All stores"
    start_date: date = DEFAULT_START_DATE
    end_date: date = DEFAULT_END_DATE
    hour_band: str = HOUR_BAND_OPTIONS[0]
    experiment_group: str = EXPERIMENT_GROUP_OPTIONS[0]

    @property
    def is_partial_night_slice(self) -> bool:
        """True when filtering breaks full store-night shift attribution."""
        return (
            self.hour_band in HOUR_BAND_OPTIONS[3:]
            or self.experiment_group != "All users"
        )

    @property
    def is_day_only_filter(self) -> bool:
        return self.hour_band == HOUR_BAND_OPTIONS[2]

    @property
    def scope_label(self) -> str:
        parts = [f"{self.start_date.strftime('%d %b %Y')} – {self.end_date.strftime('%d %b %Y')} IST"]
        parts.append(self.city if self.city != "All cities" else "All cities")
        if self.store_id != "All stores":
            parts.append(self.store_id)
        if self.hour_band != HOUR_BAND_OPTIONS[0]:
            parts.append(self.hour_band)
        if self.experiment_group != "All users":
            parts.append(f"Group: {self.experiment_group}")
        return " · ".join(parts)


@dataclass(frozen=True)
class FilterMetadata:
    """Valid filter choices read directly from DuckDB."""

    cities: tuple[str, ...]
    stores_by_city: dict[str, tuple[str, ...]]
    all_stores: tuple[str, ...]
    night_stores: tuple[str, ...]
    min_date: date
    max_date: date
    operating_min_date: date
    operating_max_date: date


def load_filter_metadata(db_path: Path = DUCKDB_PATH) -> FilterMetadata:
    """Fetch valid cities, stores, and date bounds strictly read-only."""
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        stores_df = con.execute(
            "SELECT store_id, city, night_enabled FROM stores_clean ORDER BY city, store_id"
        ).fetchdf()
        bounds = con.execute(
            "SELECT MIN(order_date_ist), MAX(order_date_ist) FROM v_orders_delivered"
        ).fetchone()
    finally:
        con.close()

    cities = tuple(sorted(stores_df["city"].unique().tolist()))
    stores_by_city: dict[str, tuple[str, ...]] = {}
    for c in cities:
        stores_by_city[c] = tuple(
            stores_df.loc[stores_df["city"] == c, "store_id"].tolist()
        )
    all_stores = tuple(stores_df["store_id"].tolist())
    night_stores = tuple(stores_df.loc[stores_df["night_enabled"], "store_id"].tolist())
    return FilterMetadata(
        cities=cities,
        stores_by_city=stores_by_city,
        all_stores=all_stores,
        night_stores=night_stores,
        min_date=bounds[0],
        max_date=bounds[1],
        operating_min_date=DEFAULT_START_DATE,
        operating_max_date=DEFAULT_END_DATE,
    )


def _build_order_where_clause(f: FilterState) -> tuple[str, list[Any]]:
    """Build parameterized SQL WHERE clause for `v_orders_delivered`."""
    clauses: list[str] = ["o.order_date_ist BETWEEN ? AND ?"]
    params: list[Any] = [f.start_date, f.end_date]

    if f.city != "All cities":
        clauses.append("o.city_clean = ?")
        params.append(f.city)
    if f.store_id != "All stores":
        clauses.append("o.store_id = ?")
        params.append(f.store_id)

    if f.hour_band == HOUR_BAND_OPTIONS[1]:
        clauses.append("o.is_night = TRUE")
    elif f.is_day_only_filter:
        clauses.append("o.is_night = FALSE")
    elif f.hour_band in HOUR_BAND_OPTIONS[3:]:
        clauses.append("o.ist_hour = ?")
        params.append(int(f.hour_band[:2]))

    if f.experiment_group != "All users":
        clauses.append("ea.experiment_group = ?")
        params.append(f.experiment_group)

    return " AND ".join(clauses), params


def _build_spine_where_clause(f: FilterState) -> tuple[str, list[Any]]:
    """Build parameterized SQL WHERE clause for `store_night_spine`."""
    clauses: list[str] = ["s.night_date_ist BETWEEN ? AND ?"]
    params: list[Any] = [f.start_date, f.end_date]
    if f.city != "All cities":
        clauses.append("s.city = ?")
        params.append(f.city)
    if f.store_id != "All stores":
        clauses.append("s.store_id = ?")
        params.append(f.store_id)
    return " AND ".join(clauses), params


def _prepare_order_scope(con: duckdb.DuckDBPyConnection, filters: FilterState) -> None:
    where, params = _build_order_where_clause(filters)
    assignment = ""
    if filters.experiment_group != "All users":
        assignment = "JOIN experiment_assignment_clean ea ON ea.customer_id = o.customer_id"
    con.execute(
        f"""
        CREATE TEMP TABLE dashboard_orders AS
        SELECT o.customer_id, o.store_id, o.city_clean, o.order_date_ist, o.ist_hour,
               o.period_bucket, o.is_night, o.gmv, o.discount, o.refunded_gmv_abs,
               o.refund_amount_signed, o.delivery_fee, o.delivered_minutes, o.promised_minutes, o.has_refund
        FROM v_orders_delivered o
        {assignment}
        WHERE {where}
        """,
        params,
    )


def _fetch_period_totals(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    base_sql = """
        SELECT
            o.period_bucket,
            COUNT(*) AS delivered_orders,
            COUNT(DISTINCT o.customer_id) AS distinct_customers,
            SUM(o.gmv) AS gross_gmv_inr,
            SUM(o.discount) AS discount_inr,
            SUM(o.refunded_gmv_abs) AS refunded_gmv_inr,
            SUM(o.gmv + o.refund_amount_signed) AS net_gmv_inr,
            SUM(o.delivery_fee) AS delivery_fee_inr,
            SUM(cr.rider_cost_per_order) AS rider_cost_inr,
            SUM(cs.packaging_cost_per_order) AS packaging_cost_inr,
            SUM(cs.gross_margin_on_goods * (o.gmv - o.discount)) AS net_merch_official_inr,
            SUM(cs.gross_margin_on_goods * (o.gmv - o.discount - o.refunded_gmv_abs)) AS net_merch_refund_adj_inr,
            SUM(CASE WHEN o.delivered_minutes <= o.promised_minutes THEN 1 ELSE 0 END) AS on_time_orders,
            MIN(o.promised_minutes) AS min_promised_minutes,
            MAX(o.promised_minutes) AS max_promised_minutes,
            AVG(o.delivered_minutes) AS avg_delivered_minutes,
            SUM(CASE WHEN o.has_refund THEN 1 ELSE 0 END) AS refunded_orders
        FROM dashboard_orders o
        INNER JOIN cost_rider_by_hour cr ON o.ist_hour = cr.hour
        CROSS JOIN cost_sheet cs
        GROUP BY o.period_bucket
    """
    return con.execute(base_sql).fetchdf()



def _fetch_fixed_totals(con: duckdb.DuckDBPyConnection, spine_where: str, spine_params: list[Any]) -> tuple[int, int, float]:
    spine_sql = f"""
        SELECT
            COUNT(*) AS store_night_records,
            COALESCE(SUM(CASE WHEN s.is_zero_order_night THEN 1 ELSE 0 END), 0) AS zero_order_nights,
            COALESCE(SUM(s.fixed_night_cost_inr), 0.0) AS fixed_night_cost_inr
        FROM store_night_spine s
        WHERE {spine_where}
    """
    records, zero_orders, cost = con.execute(spine_sql, spine_params).fetchone()
    return int(records), int(zero_orders), float(cost)


def fetch_overview_bundle(
    filters: FilterState,
    db_path: Path = DUCKDB_PATH,
) -> dict[str, Any]:
    """Compute every KPI, receipt line, city/store table, and chart series for Overview."""
    spine_where, spine_params = _build_spine_where_clause(filters)

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        cost_params = read_cost_params(con)
        _prepare_order_scope(con, filters)
        period_df = _fetch_period_totals(con)

        # A single customer rollup serves both repeat rates and the frequency distribution.
        con.execute("""
            CREATE TEMP TABLE dashboard_customers AS
            SELECT customer_id, COUNT(*) AS all_orders, COUNT(*) FILTER (WHERE is_night) AS night_orders
            FROM dashboard_orders
            GROUP BY customer_id
        """)
        repeat_sql = """
            SELECT
                COUNT(*) AS all_customers,
                COUNT(*) FILTER (WHERE all_orders >= 2) AS all_repeat_customers,
                COUNT(*) FILTER (WHERE night_orders >= 1) AS night_customers,
                COUNT(*) FILTER (WHERE night_orders >= 2) AS night_repeat_customers
            FROM dashboard_customers
        """
        repeat_row = con.execute(repeat_sql).fetchone()

        fixed_allowed = not filters.is_day_only_filter and not filters.is_partial_night_slice
        spine_records, zero_order_nights, fixed_night_cost = (
            _fetch_fixed_totals(con, spine_where, spine_params) if fixed_allowed else (0, 0, 0.0)
        )

        # 4. City-level night profitability (anchored on spine when fixed_allowed!)
        city_night_df = _fetch_grouped_night_pnl(
            con, group_col="city",
            spine_where=spine_where, spine_params=spine_params,
            fixed_allowed=fixed_allowed, cost_params=cost_params,
        )
        # 5. Store-level night profitability
        store_night_df = _fetch_grouped_night_pnl(
            con, group_col="store_id",
            spine_where=spine_where, spine_params=spine_params,
            fixed_allowed=fixed_allowed, cost_params=cost_params,
        )

        # 6. Trend charts: Weekly volume & share
        weekly_sql = """
            SELECT
                DATE_TRUNC('week', o.order_date_ist)::DATE AS week_start,
                o.period_bucket,
                COUNT(*) AS delivered_orders,
                SUM(o.gmv) AS gross_gmv_inr,
                SUM(o.refunded_gmv_abs) AS refunded_gmv_inr,
                SUM(
                    cs.gross_margin_on_goods * (o.gmv - o.discount)
                    + o.delivery_fee
                    - cr.rider_cost_per_order
                    - cs.packaging_cost_per_order
                ) AS variable_cm_official_inr
            FROM dashboard_orders o
            INNER JOIN cost_rider_by_hour cr ON o.ist_hour = cr.hour
            CROSS JOIN cost_sheet cs
            GROUP BY week_start, o.period_bucket
            ORDER BY week_start, o.period_bucket
        """
        weekly_df = con.execute(weekly_sql).fetchdf()

        # Weekly spine fixed cost so night weekly profitability reflects actual fixed cost
        weekly_spine_df = pd.DataFrame()
        if fixed_allowed:
            ws_sql = f"""
                SELECT
                    DATE_TRUNC('week', s.night_date_ist)::DATE AS week_start,
                    SUM(s.fixed_night_cost_inr) AS fixed_night_cost_inr
                FROM store_night_spine s
                WHERE {spine_where}
                GROUP BY week_start
                ORDER BY week_start
            """
            weekly_spine_df = con.execute(ws_sql, spine_params).fetchdf()

        # 7. Hourly demand & variable CM
        hourly_sql = """
            SELECT
                o.ist_hour,
                o.period_bucket,
                COUNT(*) AS delivered_orders,
                SUM(o.gmv) AS gross_gmv_inr,
                SUM(o.refunded_gmv_abs) AS refunded_gmv_inr,
                SUM(
                    cs.gross_margin_on_goods * (o.gmv - o.discount)
                    + o.delivery_fee
                    - cr.rider_cost_per_order
                    - cs.packaging_cost_per_order
                ) AS variable_cm_official_inr
            FROM dashboard_orders o
            INNER JOIN cost_rider_by_hour cr ON o.ist_hour = cr.hour
            CROSS JOIN cost_sheet cs
            GROUP BY o.ist_hour, o.period_bucket
            ORDER BY o.ist_hour
        """
        hourly_df = con.execute(hourly_sql).fetchdf()
        # Source coverage distinguishes an in-scope zero from an unobserved hour.
        available_hours = tuple(row[0] for row in con.execute(
            "SELECT DISTINCT ist_hour FROM v_orders_delivered WHERE order_date_ist BETWEEN ? AND ?",
            [filters.start_date, filters.end_date],
        ).fetchall())

        # 8. Repeat-order frequency distribution (night customers)
        repeat_dist_sql = """
            SELECT
                CASE
                    WHEN night_orders = 1 THEN '1 order'
                    WHEN night_orders = 2 THEN '2 orders'
                    WHEN night_orders BETWEEN 3 AND 4 THEN '3–4 orders'
                    WHEN night_orders BETWEEN 5 AND 7 THEN '5–7 orders'
                    ELSE '8+ orders'
                END AS order_bucket,
                CASE
                    WHEN night_orders = 1 THEN 1
                    WHEN night_orders = 2 THEN 2
                    WHEN night_orders BETWEEN 3 AND 4 THEN 3
                    WHEN night_orders BETWEEN 5 AND 7 THEN 4
                    ELSE 5
                END AS sort_order,
                COUNT(*) AS customers,
                SUM(night_orders) AS total_orders
            FROM dashboard_customers
            WHERE night_orders > 0
            GROUP BY order_bucket, sort_order
            ORDER BY sort_order
        """
        repeat_dist_df = con.execute(repeat_dist_sql).fetchdf()
    finally:
        con.close()

    # Build period summary dicts safely
    summary = _build_summary_metrics(
        period_df=period_df,
        repeat_row=repeat_row,
        spine_records=spine_records,
        zero_order_nights=zero_order_nights,
        fixed_night_cost=fixed_night_cost,
        fixed_allowed=fixed_allowed,
        cost_params=cost_params,
    )

    # Merge fixed weekly cost onto weekly night profitability
    weekly_pnl = _build_weekly_pnl(weekly_df, weekly_spine_df, fixed_allowed)

    # Generate deterministic, factual insights strictly from computed metrics
    insights = generate_executive_insights(summary, city_night_df)

    return {
        "filters": filters,
        "cost_params": cost_params,
        "summary": summary,
        "period_df": period_df,
        "city_night_df": city_night_df,
        "store_night_df": store_night_df,
        "weekly_pnl_df": weekly_pnl,
        "hourly_df": hourly_df,
        "available_hours": available_hours,
        "repeat_dist_df": repeat_dist_df,
        "insights": insights,
    }


def _fetch_grouped_night_pnl(
    con: duckdb.DuckDBPyConnection,
    *,
    group_col: str,
    spine_where: str,
    spine_params: list[Any],
    fixed_allowed: bool,
    cost_params: CostParams,
) -> pd.DataFrame:
    """Compute city- or store-level night profitability using spine when allowed."""
    order_group_expr = "o.city_clean" if group_col == "city" else "o.store_id"
    extra_city = "" if group_col == "city" else "MAX(o.city_clean) AS city,"
    spine_extra_city = "" if group_col == "city" else "MAX(s.city) AS city,"

    ord_sql = f"""
        SELECT
            {order_group_expr} AS {group_col},
            {extra_city}
            COUNT(*) AS night_orders,
            SUM(o.gmv) AS gross_gmv_inr,
            SUM(o.discount) AS discount_inr,
            SUM(o.refunded_gmv_abs) AS refunded_gmv_inr,
            SUM(o.delivery_fee) AS delivery_fee_inr,
            SUM(cr.rider_cost_per_order) AS rider_cost_inr,
            SUM(cs.packaging_cost_per_order) AS packaging_cost_inr,
            SUM(
                cs.gross_margin_on_goods * (o.gmv - o.discount)
                + o.delivery_fee
                - cr.rider_cost_per_order
                - cs.packaging_cost_per_order
            ) AS variable_cm_official_inr,
            SUM(
                cs.gross_margin_on_goods * (o.gmv - o.discount - o.refunded_gmv_abs)
                + o.delivery_fee
                - cr.rider_cost_per_order
                - cs.packaging_cost_per_order
            ) AS variable_cm_refund_adj_inr
        FROM dashboard_orders o
        INNER JOIN cost_rider_by_hour cr ON o.ist_hour = cr.hour
        CROSS JOIN cost_sheet cs
        WHERE o.is_night = TRUE
        GROUP BY {order_group_expr}
    """
    ord_df = con.execute(ord_sql).fetchdf()

    if fixed_allowed:
        sp_sql = f"""
            SELECT
                s.{group_col} AS {group_col},
                {spine_extra_city}
                COUNT(*) AS store_night_records,
                SUM(CASE WHEN s.is_zero_order_night THEN 1 ELSE 0 END) AS zero_order_nights,
                SUM(s.fixed_night_cost_inr) AS fixed_night_cost_inr
            FROM store_night_spine s
            WHERE {spine_where}
            GROUP BY s.{group_col}
        """
        sp_df = con.execute(sp_sql, spine_params).fetchdf()
        if group_col == "store_id":
            ord_df = ord_df.drop(columns=["city"])
        merged = sp_df.merge(ord_df, on=group_col, how="left")
    else:
        merged = ord_df.copy()
        merged["store_night_records"] = 0
        merged["zero_order_nights"] = 0
        merged["fixed_night_cost_inr"] = 0.0

    num_cols = [
        "night_orders", "gross_gmv_inr", "discount_inr", "refunded_gmv_inr",
        "delivery_fee_inr", "rider_cost_inr", "packaging_cost_inr",
        "variable_cm_official_inr", "variable_cm_refund_adj_inr",
    ]
    merged[num_cols] = merged[num_cols].fillna(0.0)
    merged["night_orders"] = merged["night_orders"].astype("int64")

    denom = merged["night_orders"].replace(0, np.nan).astype("float64")
    sn_denom = merged["store_night_records"].replace(0, np.nan).astype("float64")

    merged["orders_per_store_night"] = merged["night_orders"] / sn_denom
    merged["variable_cm_per_order_inr"] = merged["variable_cm_official_inr"] / denom
    merged["fixed_cost_per_order_inr"] = merged["fixed_night_cost_inr"] / denom
    merged["total_cm_official_inr"] = merged["variable_cm_official_inr"] - merged["fixed_night_cost_inr"]
    merged["total_cm_refund_adj_inr"] = merged["variable_cm_refund_adj_inr"] - merged["fixed_night_cost_inr"]
    merged["cm_official_per_order_inr"] = merged["total_cm_official_inr"] / denom
    merged["cm_refund_adj_per_order_inr"] = merged["total_cm_refund_adj_inr"] / denom

    # Exact per-group break-even orders/store-night using Phase 2 formula
    be_vals: list[float | None] = []
    for _, r in merged.iterrows():
        vcm = float(r["variable_cm_per_order_inr"]) if pd.notna(r["variable_cm_per_order_inr"]) else 0.0
        if vcm > 0 and fixed_allowed:
            be_vals.append(cost_params.night_store_cost_per_store_per_night_inr / vcm)
        else:
            be_vals.append(None)
    merged["breakeven_orders_per_store_night"] = be_vals

    merged = merged.sort_values("cm_official_per_order_inr", ascending=True, na_position="first").reset_index(drop=True)
    return merged


def _build_summary_metrics(
    *,
    period_df: pd.DataFrame,
    repeat_row: tuple[Any, ...],
    spine_records: int,
    zero_order_nights: int,
    fixed_night_cost: float,
    fixed_allowed: bool,
    cost_params: CostParams,
) -> dict[str, Any]:
    """Aggregate exact overall, night, and day KPIs from SQL numerator/denominator sums."""
    def _empty_bucket(name: str) -> dict[str, Any]:
        return {
            "bucket": name,
            "delivered_orders": 0,
            "gross_gmv_inr": 0.0,
            "discount_inr": 0.0,
            "refunded_gmv_inr": 0.0,
            "net_gmv_inr": 0.0,
            "delivery_fee_inr": 0.0,
            "rider_cost_inr": 0.0,
            "packaging_cost_inr": 0.0,
            "net_merch_official_inr": 0.0,
            "net_merch_refund_adj_inr": 0.0,
            "variable_cm_official_inr": 0.0,
            "variable_cm_refund_adj_inr": 0.0,
            "fixed_night_cost_inr": 0.0,
            "total_cm_official_inr": 0.0,
            "total_cm_refund_adj_inr": 0.0,
            "aov_inr": None,
            "avg_discount_inr": None,
            "avg_refunded_gmv_inr": None,
            "avg_delivery_fee_inr": None,
            "avg_rider_cost_inr": None,
            "avg_packaging_cost_inr": None,
            "fixed_cost_per_order_inr": None,
            "variable_cm_official_per_order_inr": None,
            "cm_official_per_order_inr": None,
            "cm_refund_adj_per_order_inr": None,
            "on_time_orders": 0,
            "on_time_pct": None,
            "min_promised_minutes": None,
            "max_promised_minutes": None,
            "avg_delivered_minutes": None,
            "refund_gmv_rate_pct": None,
            "refunded_orders": 0,
        }

    buckets: dict[str, dict[str, Any]] = {
        "night": _empty_bucket("night"),
        "day": _empty_bucket("day"),
    }

    for _, r in period_df.iterrows():
        bname = str(r["period_bucket"])
        orders = int(r["delivered_orders"])
        var_off = float(r["net_merch_official_inr"] + r["delivery_fee_inr"] - r["rider_cost_inr"] - r["packaging_cost_inr"])
        var_adj = float(r["net_merch_refund_adj_inr"] + r["delivery_fee_inr"] - r["rider_cost_inr"] - r["packaging_cost_inr"])
        f_cost = fixed_night_cost if bname == "night" else 0.0
        tot_off = var_off - f_cost
        tot_adj = var_adj - f_cost
        gross = float(r["gross_gmv_inr"])

        buckets[bname] = {
            "bucket": bname,
            "delivered_orders": orders,
            "gross_gmv_inr": gross,
            "discount_inr": float(r["discount_inr"]),
            "refunded_gmv_inr": float(r["refunded_gmv_inr"]),
            "net_gmv_inr": float(r["net_gmv_inr"]),
            "delivery_fee_inr": float(r["delivery_fee_inr"]),
            "rider_cost_inr": float(r["rider_cost_inr"]),
            "packaging_cost_inr": float(r["packaging_cost_inr"]),
            "net_merch_official_inr": float(r["net_merch_official_inr"]),
            "net_merch_refund_adj_inr": float(r["net_merch_refund_adj_inr"]),
            "variable_cm_official_inr": var_off,
            "variable_cm_refund_adj_inr": var_adj,
            "fixed_night_cost_inr": f_cost,
            "total_cm_official_inr": tot_off,
            "total_cm_refund_adj_inr": tot_adj,
            "aov_inr": gross / orders if orders else None,
            "avg_discount_inr": float(r["discount_inr"]) / orders if orders else None,
            "avg_refunded_gmv_inr": float(r["refunded_gmv_inr"]) / orders if orders else None,
            "avg_delivery_fee_inr": float(r["delivery_fee_inr"]) / orders if orders else None,
            "avg_rider_cost_inr": float(r["rider_cost_inr"]) / orders if orders else None,
            "avg_packaging_cost_inr": float(r["packaging_cost_inr"]) / orders if orders else None,
            "fixed_cost_per_order_inr": f_cost / orders if orders else None,
            "variable_cm_official_per_order_inr": var_off / orders if orders else None,
            "cm_official_per_order_inr": tot_off / orders if orders else None,
            "cm_refund_adj_per_order_inr": tot_adj / orders if orders else None,
            "on_time_orders": int(r["on_time_orders"]),
            "on_time_pct": (100.0 * int(r["on_time_orders"]) / orders) if orders else None,
            "min_promised_minutes": int(r["min_promised_minutes"]) if pd.notna(r["min_promised_minutes"]) else None,
            "max_promised_minutes": int(r["max_promised_minutes"]) if pd.notna(r["max_promised_minutes"]) else None,
            "avg_delivered_minutes": float(r["avg_delivered_minutes"]) if pd.notna(r["avg_delivered_minutes"]) else None,
            "refund_gmv_rate_pct": (100.0 * float(r["refunded_gmv_inr"]) / gross) if gross > 0 else None,
            "refunded_orders": int(r["refunded_orders"]),
        }

    # If night had 0 orders but fixed_allowed with spine records, keep fixed cost!
    if buckets["night"]["delivered_orders"] == 0 and fixed_allowed and fixed_night_cost > 0:
        buckets["night"]["fixed_night_cost_inr"] = fixed_night_cost
        buckets["night"]["total_cm_official_inr"] = -fixed_night_cost
        buckets["night"]["total_cm_refund_adj_inr"] = -fixed_night_cost

    n, d = buckets["night"], buckets["day"]
    total_orders = n["delivered_orders"] + d["delivered_orders"]
    total_gmv = n["gross_gmv_inr"] + d["gross_gmv_inr"]
    total_net_gmv = n["net_gmv_inr"] + d["net_gmv_inr"]
    total_ontime = n["on_time_orders"] + d["on_time_orders"]

    all_cust, all_rep, night_cust, night_rep = (int(x) for x in repeat_row)
    night_orders_per_sn = (
        n["delivered_orders"] / spine_records if (fixed_allowed and spine_records > 0) else None
    )

    # Break-even for current filtered night slice
    night_be: dict[str, Any] | None = None
    if (
        n["delivered_orders"] > 0
        and fixed_allowed
        and night_orders_per_sn is not None
        and night_orders_per_sn > 0
    ):
        night_be = compute_break_even(
            gross_margin_pct=cost_params.gross_margin_on_goods,
            avg_gmv=float(n["aov_inr"]),
            avg_discount=float(n["avg_discount_inr"]),
            avg_delivery_fee=float(n["avg_delivery_fee_inr"]),
            avg_rider_cost=float(n["avg_rider_cost_inr"]),
            packaging_cost=cost_params.packaging_cost_per_order,
            fixed_store_night_cost=cost_params.night_store_cost_per_store_per_night_inr,
            orders_per_store_night=night_orders_per_sn,
            avg_refunded_gmv=0.0,
            definition_label="official_cost_sheet",
        )

    return {
        "total_orders": total_orders,
        "total_gross_gmv_inr": total_gmv,
        "total_net_gmv_inr": total_net_gmv,
        "total_aov_inr": total_gmv / total_orders if total_orders else None,
        "total_on_time_pct": (100.0 * total_ontime / total_orders) if total_orders else None,
        "night_order_share_pct": (100.0 * n["delivered_orders"] / total_orders) if total_orders else None,
        "all_customers": all_cust,
        "all_repeat_customers": all_rep,
        "all_repeat_rate_pct": (100.0 * all_rep / all_cust) if all_cust else None,
        "night_customers": night_cust,
        "night_repeat_customers": night_rep,
        "night_repeat_rate_pct": (100.0 * night_rep / night_cust) if night_cust else None,
        "spine_records": spine_records,
        "zero_order_nights": zero_order_nights,
        "fixed_cost_applied": fixed_allowed and spine_records > 0,
        "night_orders_per_store_night": night_orders_per_sn,
        "night_breakeven": night_be,
        "night": n,
        "day": d,
    }


def _build_weekly_pnl(
    weekly_df: pd.DataFrame,
    weekly_spine_df: pd.DataFrame,
    fixed_allowed: bool,
) -> pd.DataFrame:
    out = weekly_df.copy()
    if fixed_allowed and not weekly_spine_df.empty:
        out = out.merge(
            weekly_spine_df.assign(period_bucket="night"),
            on=["week_start", "period_bucket"],
            how="outer",
        )
        measures = ["gross_gmv_inr", "refunded_gmv_inr", "variable_cm_official_inr", "fixed_night_cost_inr"]
        out[measures] = out[measures].fillna(0.0)
        out["delivered_orders"] = out["delivered_orders"].fillna(0).astype("int64")
    else:
        out["fixed_night_cost_inr"] = 0.0
    out["total_cm_official_inr"] = out["variable_cm_official_inr"] - out["fixed_night_cost_inr"]
    out["cm_official_per_order_inr"] = out["total_cm_official_inr"] / out["delivered_orders"].replace(0, np.nan)
    out["refund_gmv_rate_pct"] = np.where(
        out["gross_gmv_inr"] > 0, 100.0 * out["refunded_gmv_inr"] / out["gross_gmv_inr"], np.nan
    )
    return out.sort_values(["week_start", "period_bucket"]).reset_index(drop=True)


def generate_executive_insights(
    summary: dict[str, Any],
    city_night_df: pd.DataFrame,
) -> list[dict[str, str]]:
    """Produce concise, strictly data-grounded findings for the active filter scope."""
    insights: list[dict[str, str]] = []

    be = summary.get("night_breakeven")
    if be and be.get("orders_breakeven_reachable"):
        cur_n = float(summary["night_orders_per_store_night"])
        be_n = float(be["breakeven_orders_per_store_night"])
        gap = be_n - cur_n
        if gap > 0:
            insights.append(
                {
                    "title": f"Stores average {cur_n:.1f} orders/night and need {be_n:.1f} to break even",
                    "body": (
                        f"Adding {gap:.1f} delivered orders per store-night would cover the modeled shift cost "
                        "at current basket, fee, and variable cost levels."
                    ),
                    "tone": "accent",
                }
            )
        elif gap < 0:
            insights.append(
                {
                    "title": f"Volume exceeds break-even by {abs(gap):.1f} orders/night",
                    "body": "Average store-night demand is sufficient to cover fixed night operating costs.",
                    "tone": "positive",
                }
            )

    if len(city_night_df) >= 2 and summary["fixed_cost_applied"]:
        valid = city_night_df.dropna(subset=["cm_official_per_order_inr"])
        if len(valid) >= 2 and valid.iloc[0]["cm_official_per_order_inr"] < valid.iloc[-1]["cm_official_per_order_inr"]:
            worst = valid.iloc[0]
            best = valid.iloc[-1]
            insights.append(
                {
                    "title": f"{best['city']} leads in night contribution per order",
                    "body": (
                        f"{best['city']} averages {best['orders_per_store_night']:.1f} orders per store-night. "
                        f"{worst['city']}, with the lowest margin per order, averages {worst['orders_per_store_night']:.1f}."
                    ),
                    "tone": "neutral",
                }
            )

    return insights


def get_simulator_baseline(
    city: str = "All cities",
    db_path: Path = DUCKDB_PATH,
) -> dict[str, Any]:
    """Return actual post-launch night baseline parameters for the Break-even Simulator."""
    filters = FilterState(
        city=city,
        store_id="All stores",
        start_date=DEFAULT_START_DATE,
        end_date=DEFAULT_END_DATE,
        hour_band=HOUR_BAND_OPTIONS[1],
        experiment_group="All users",
    )
    with duckdb.connect(str(db_path), read_only=True) as con:
        cp = read_cost_params(con)
        _prepare_order_scope(con, filters)
        period_df = _fetch_period_totals(con)
        spine_records, zero_order_nights, fixed_night_cost = _fetch_fixed_totals(con, *_build_spine_where_clause(filters))
    summary = _build_summary_metrics(
        period_df=period_df, repeat_row=(0, 0, 0, 0), spine_records=spine_records,
        zero_order_nights=zero_order_nights, fixed_night_cost=fixed_night_cost,
        fixed_allowed=True, cost_params=cp,
    )
    n = summary["night"]
    orders_per_sn = float(n["delivered_orders"]) / spine_records if spine_records > 0 else 0.0

    return {
        "city": city,
        "delivered_orders": int(n["delivered_orders"]),
        "store_night_records": int(spine_records),
        "gross_margin_pct": float(cp.gross_margin_on_goods),
        "orders_per_store_night": orders_per_sn,
        "avg_gmv": float(n["aov_inr"] or 0.0),
        "avg_discount": float(n["avg_discount_inr"] or 0.0),
        "avg_refunded_gmv": float(n["avg_refunded_gmv_inr"] or 0.0),
        "avg_delivery_fee": float(n["avg_delivery_fee_inr"] or 0.0),
        "avg_rider_cost": float(n["avg_rider_cost_inr"] or 0.0),
        "packaging_cost": float(cp.packaging_cost_per_order),
        "fixed_store_night_cost": float(cp.night_store_cost_per_store_per_night_inr),
        "current_cm_official_per_order": float(n["cm_official_per_order_inr"] or 0.0),
        "current_cm_refund_adj_per_order": float(n["cm_refund_adj_per_order_inr"] or 0.0),
    }
