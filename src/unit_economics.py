"""Unit economics, profitability, fixed-cost allocation, and break-even engine.

Authoritative definitions (Decision 2 & Break-even Specification):
Let:
  m   = gross margin on goods (from `cost_sheet`, 0.22)
  A   = average gross GMV per order (INR)
  D   = average discount amount per order (INR — flat rupee amount, consistent everywhere)
  L   = average delivery fee per order (INR)
  R   = average rider cost per order (INR, from `cost_rider_by_hour`)
  P   = packaging cost per order (INR, from `cost_sheet`, 7.0)
  F   = fixed night store cost per night-enabled store-night (INR, from `cost_sheet`, 2300.0)
  N   = delivered night orders per store-night
  G_r = average refunded GMV magnitude per order (INR, ONLY for refund-adjusted sensitivity)

Official headline formula (refunds excluded from Q6/Q7 headline):
  CM/order = m * (A - D) + L - R - P - F/N

Refund-adjusted sensitivity formula (ALWAYS separately labelled, never mixed):
  CM_adj/order = m * (A - D - G_r) + L - R - P - F/N

Consistent break-even formulas:
  A* = D + (R + P + F/N - L) / m                  (or + G_r when refund-adjusted)
  L* = R + P + F/N - m * (A - D)                  (or - G_r inside parentheses)
  R* = m * (A - D) + L - P - F/N                  (or - G_r inside parentheses)
  N* = F / (m * (A - D) + L - R - P)              (None / unreachable if var CM <= 0)
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from src.analytics_sql import REPORTS_DIR, resolve_sql_text
from src.config import DUCKDB_PATH


@dataclass(frozen=True)
class CostParams:
    """Cost-sheet parameters loaded dynamically from DuckDB `cost_sheet`."""

    gross_margin_on_goods: float  # m
    packaging_cost_per_order: float  # P
    night_store_cost_per_store_per_night_inr: float  # F
    notes: str


def load_cost_params(db_path: Path = DUCKDB_PATH) -> CostParams:
    """Read official unit-cost parameters from DuckDB strictly read-only."""
    with duckdb.connect(str(db_path), read_only=True) as con:
        return read_cost_params(con)


def read_cost_params(con: duckdb.DuckDBPyConnection) -> CostParams:
    """Read the cost sheet on an already-open connection."""
    row = con.execute(
        """
        SELECT
            gross_margin_on_goods,
            packaging_cost_per_order,
            night_store_cost_per_store_per_night_inr,
            notes
        FROM cost_sheet
        LIMIT 1
        """
    ).fetchone()
    if row is None:
        raise ValueError("cost_sheet table is empty in DuckDB.")
    return CostParams(
        gross_margin_on_goods=float(row[0]),
        packaging_cost_per_order=float(row[1]),
        night_store_cost_per_store_per_night_inr=float(row[2]),
        notes=str(row[3] or ""),
    )


def compute_cm_per_order(
    *,
    gross_margin_pct: float,
    avg_gmv: float,
    avg_discount: float,
    avg_delivery_fee: float,
    avg_rider_cost: float,
    packaging_cost: float,
    fixed_store_night_cost: float = 0.0,
    orders_per_store_night: float | None = None,
    avg_refunded_gmv: float = 0.0,
) -> float:
    """Single canonical contribution-margin-per-order calculator.

    For the official headline definition, leave `avg_refunded_gmv=0.0`.
    For the refund-adjusted sensitivity view, pass `avg_refunded_gmv=G_r`.
    For day orders, pass `fixed_store_night_cost=0.0` and `orders_per_store_night=None`.
    """
    if fixed_store_night_cost > 0.0:
        if orders_per_store_night is None or orders_per_store_night <= 0:
            raise ValueError("orders_per_store_night must be > 0 when fixed_store_night_cost > 0.")
        fixed_per_order = fixed_store_night_cost / orders_per_store_night
    else:
        fixed_per_order = 0.0

    net_merch = gross_margin_pct * (avg_gmv - avg_discount - avg_refunded_gmv)
    return float(net_merch + avg_delivery_fee - avg_rider_cost - packaging_cost - fixed_per_order)


def compute_break_even(
    *,
    gross_margin_pct: float,
    avg_gmv: float,
    avg_discount: float,
    avg_delivery_fee: float,
    avg_rider_cost: float,
    packaging_cost: float,
    fixed_store_night_cost: float,
    orders_per_store_night: float,
    avg_refunded_gmv: float = 0.0,
    definition_label: str = "official_cost_sheet",
) -> dict[str, Any]:
    """Compute exact, internally consistent night break-even thresholds.

    All equations use the exact flat average discount `D = avg_discount` (INR):
      CM/order = m * (A - D - G_r) + L - R - P - F/N
      A*       = D + G_r + (R + P + F/N - L) / m
      L*       = R + P + F/N - m * (A - D - G_r)
      R*       = m * (A - D - G_r) + L - P - F/N
      N*       = F / (m * (A - D - G_r) + L - R - P)  [None if var CM <= 0]
    """
    if gross_margin_pct <= 0:
        raise ValueError("gross_margin_pct must be > 0.")
    if orders_per_store_night <= 0:
        raise ValueError("orders_per_store_night must be > 0.")

    m, A, D, L, R, P, F, N, G_r = (
        gross_margin_pct,
        avg_gmv,
        avg_discount,
        avg_delivery_fee,
        avg_rider_cost,
        packaging_cost,
        fixed_store_night_cost,
        orders_per_store_night,
        avg_refunded_gmv,
    )
    fixed_per_order = F / N
    variable_cm_per_order = m * (A - D - G_r) + L - R - P
    current_cm_per_order = variable_cm_per_order - fixed_per_order

    breakeven_aov = D + G_r + (R + P + fixed_per_order - L) / m
    breakeven_delivery_fee = R + P + fixed_per_order - m * (A - D - G_r)
    breakeven_rider_cost = m * (A - D - G_r) + L - P - fixed_per_order
    breakeven_orders_per_store_night: float | None = (
        float(F / variable_cm_per_order) if variable_cm_per_order > 0 else None
    )

    return {
        "definition": definition_label,
        "assumptions": {
            "m_gross_margin_pct": round(m, 6),
            "A_avg_gross_gmv_inr": round(A, 4),
            "D_avg_discount_inr": round(D, 4),
            "G_r_avg_refunded_gmv_inr": round(G_r, 4),
            "L_avg_delivery_fee_inr": round(L, 4),
            "R_avg_rider_cost_inr": round(R, 4),
            "P_packaging_cost_inr": round(P, 4),
            "F_fixed_night_store_cost_inr": round(F, 4),
            "N_orders_per_store_night": round(N, 4),
        },
        "current_variable_cm_per_order_inr": round(variable_cm_per_order, 4),
        "current_fixed_cost_per_order_inr": round(fixed_per_order, 4),
        "current_cm_per_order_inr": round(current_cm_per_order, 4),
        "breakeven_aov_inr": round(breakeven_aov, 4),
        "breakeven_delivery_fee_inr": round(breakeven_delivery_fee, 4),
        "breakeven_rider_cost_inr": round(breakeven_rider_cost, 4),
        "breakeven_orders_per_store_night": (
            round(breakeven_orders_per_store_night, 4)
            if breakeven_orders_per_store_night is not None
            else None
        ),
        "orders_breakeven_reachable": breakeven_orders_per_store_night is not None,
    }


def build_sensitivity_grid(
    *,
    gross_margin_pct: float,
    avg_gmv: float,
    avg_discount: float,
    avg_rider_cost: float,
    packaging_cost: float,
    fixed_store_night_cost: float,
    orders_per_store_night_values: list[float],
    delivery_fee_values: list[float],
    avg_refunded_gmv: float = 0.0,
) -> pd.DataFrame:
    """Generate a 2D sensitivity grid over Orders/Store-Night × Delivery Fee.

    Uses the exact same flat discount `D = avg_discount` (INR) definition.
    """
    rows: list[dict[str, float]] = []
    for n_orders in orders_per_store_night_values:
        for fee in delivery_fee_values:
            cm_po = compute_cm_per_order(
                gross_margin_pct=gross_margin_pct,
                avg_gmv=avg_gmv,
                avg_discount=avg_discount,
                avg_delivery_fee=fee,
                avg_rider_cost=avg_rider_cost,
                packaging_cost=packaging_cost,
                fixed_store_night_cost=fixed_store_night_cost,
                orders_per_store_night=n_orders,
                avg_refunded_gmv=avg_refunded_gmv,
            )
            rows.append(
                {
                    "orders_per_store_night": float(n_orders),
                    "delivery_fee_inr": float(fee),
                    "cm_per_order_inr": round(cm_po, 4),
                }
            )
    return pd.DataFrame(rows)


def _finalize_pnl_table(
    df: pd.DataFrame,
    *,
    order_col: str = "delivered_orders",
    fixed_col: str | None = "fixed_night_cost_inr",
) -> pd.DataFrame:
    """Add per-order official & refund-adjusted CM columns safely (zero-order aware)."""
    out = df.copy()
    denom = out[order_col].replace(0, np.nan).astype("float64")
    fixed = out[fixed_col].astype("float64") if fixed_col and fixed_col in out.columns else 0.0

    out["total_cm_official_inr"] = out["variable_cm_official_inr"] - fixed
    out["total_cm_refund_adj_inr"] = out["variable_cm_refund_adj_inr"] - fixed
    out["refund_margin_drag_inr"] = out["total_cm_official_inr"] - out["total_cm_refund_adj_inr"]

    out["aov_gross_gmv_inr"] = out["gross_gmv_inr"] / denom
    out["avg_discount_inr"] = out["discount_inr"] / denom
    out["avg_refunded_gmv_inr"] = out["refunded_gmv_inr"] / denom
    out["avg_delivery_fee_inr"] = out["delivery_fee_inr"] / denom
    out["avg_rider_cost_inr"] = out["rider_cost_inr"] / denom
    out["avg_packaging_cost_inr"] = out["packaging_cost_inr"] / denom
    out["fixed_cost_per_order_inr"] = fixed / denom
    out["variable_cm_official_per_order_inr"] = out["variable_cm_official_inr"] / denom
    out["variable_cm_refund_adj_per_order_inr"] = out["variable_cm_refund_adj_inr"] / denom
    out["cm_official_per_order_inr"] = out["total_cm_official_inr"] / denom
    out["cm_refund_adj_per_order_inr"] = out["total_cm_refund_adj_inr"] / denom
    return out


def compute_unit_economics_from_frames(
    orders_post_delivered: pd.DataFrame,
    store_night_spine: pd.DataFrame,
    cost_rider_by_hour: pd.DataFrame,
    cost_params: CostParams,
) -> dict[str, Any]:
    """Pure-Pandas unit economics builder (reusable on synthetic fixtures!)."""
    m = cost_params.gross_margin_on_goods
    P = cost_params.packaging_cost_per_order

    orders = orders_post_delivered.copy()
    rider_map = cost_rider_by_hour.set_index("hour")["rider_cost_per_order"]
    orders["rider_cost_inr"] = orders["ist_hour"].map(rider_map).astype("float64")
    if orders["rider_cost_inr"].isna().any():
        raise ValueError("Missing hourly rider cost mapping for one or more orders.")

    orders["packaging_cost_inr"] = float(P)
    orders["net_merch_contrib_official_inr"] = m * (orders["gmv"] - orders["discount"])
    orders["net_merch_contrib_refund_adj_inr"] = m * (
        orders["gmv"] - orders["discount"] - orders["refunded_gmv_abs"]
    )
    orders["variable_cm_official_inr"] = (
        orders["net_merch_contrib_official_inr"]
        + orders["delivery_fee"]
        - orders["rider_cost_inr"]
        - orders["packaging_cost_inr"]
    )
    orders["variable_cm_refund_adj_inr"] = (
        orders["net_merch_contrib_refund_adj_inr"]
        + orders["delivery_fee"]
        - orders["rider_cost_inr"]
        - orders["packaging_cost_inr"]
    )

    agg_spec = {
        "delivered_orders": ("order_id", "count"),
        "gross_gmv_inr": ("gmv", "sum"),
        "discount_inr": ("discount", "sum"),
        "refunded_gmv_inr": ("refunded_gmv_abs", "sum"),
        "delivery_fee_inr": ("delivery_fee", "sum"),
        "rider_cost_inr": ("rider_cost_inr", "sum"),
        "packaging_cost_inr": ("packaging_cost_inr", "sum"),
        "net_merch_contrib_official_inr": ("net_merch_contrib_official_inr", "sum"),
        "net_merch_contrib_refund_adj_inr": ("net_merch_contrib_refund_adj_inr", "sum"),
        "variable_cm_official_inr": ("variable_cm_official_inr", "sum"),
        "variable_cm_refund_adj_inr": ("variable_cm_refund_adj_inr", "sum"),
    }

    # 1. Overall Night vs Day P&L (fixed cost anchored strictly on spine!)
    period_ord = orders.groupby("period_bucket", as_index=False).agg(**agg_spec)
    fixed_night_total = float(store_night_spine["fixed_night_cost_inr"].sum())
    period_ord["store_night_records"] = np.where(
        period_ord["period_bucket"] == "night", len(store_night_spine), 0
    )
    period_ord["zero_order_nights"] = np.where(
        period_ord["period_bucket"] == "night",
        int(store_night_spine["is_zero_order_night"].sum()),
        0,
    )
    period_ord["fixed_night_cost_inr"] = np.where(
        period_ord["period_bucket"] == "night", fixed_night_total, 0.0
    )
    overall_pnl = _finalize_pnl_table(period_ord).sort_values(
        "period_bucket", key=lambda s: s.map({"night": 0, "day": 1})
    ).reset_index(drop=True)

    # 2. Store-night P&L (anchored on explicit spine — preserves zero-order nights!)
    night_orders = orders[orders["is_night"]].copy()
    sn_ord = (
        night_orders.groupby(["store_id", "order_date_ist"], as_index=False)
        .agg(**agg_spec)
        .rename(columns={"order_date_ist": "night_date_ist"})
    )
    store_night_pnl = store_night_spine[
        ["store_id", "city", "night_date_ist", "fixed_night_cost_inr", "is_zero_order_night"]
    ].merge(sn_ord, on=["store_id", "night_date_ist"], how="left")
    num_fill_cols = [c for c in agg_spec.keys()]
    store_night_pnl[num_fill_cols] = store_night_pnl[num_fill_cols].fillna(0.0)
    store_night_pnl["delivered_orders"] = store_night_pnl["delivered_orders"].astype("int64")
    store_night_pnl = _finalize_pnl_table(store_night_pnl).sort_values(
        ["night_date_ist", "store_id"]
    ).reset_index(drop=True)

    # 3. City night P&L (anchored on spine so zero-order store-nights hit their city!)
    city_fixed = store_night_spine.groupby("city", as_index=False).agg(
        store_night_records=("store_id", "count"),
        zero_order_nights=("is_zero_order_night", "sum"),
        fixed_night_cost_inr=("fixed_night_cost_inr", "sum"),
    )
    city_ord = (
        night_orders.groupby("city_clean", as_index=False)
        .agg(**agg_spec)
        .rename(columns={"city_clean": "city"})
    )
    city_night_pnl = city_fixed.merge(city_ord, on="city", how="left")
    city_night_pnl[num_fill_cols] = city_night_pnl[num_fill_cols].fillna(0.0)
    city_night_pnl["delivered_orders"] = city_night_pnl["delivered_orders"].astype("int64")
    city_night_pnl = _finalize_pnl_table(city_night_pnl).sort_values(
        "cm_official_per_order_inr", ascending=True, na_position="first"
    ).reset_index(drop=True)

    # 4. Store night P&L (anchored on spine!)
    store_fixed = store_night_spine.groupby(["store_id", "city"], as_index=False).agg(
        store_night_records=("night_date_ist", "count"),
        zero_order_nights=("is_zero_order_night", "sum"),
        fixed_night_cost_inr=("fixed_night_cost_inr", "sum"),
    )
    store_ord = night_orders.groupby("store_id", as_index=False).agg(**agg_spec)
    store_night_summary = store_fixed.merge(store_ord, on="store_id", how="left")
    store_night_summary[num_fill_cols] = store_night_summary[num_fill_cols].fillna(0.0)
    store_night_summary["delivered_orders"] = store_night_summary["delivered_orders"].astype("int64")
    store_night_summary = _finalize_pnl_table(store_night_summary).sort_values(
        "cm_official_per_order_inr", ascending=True, na_position="first"
    ).reset_index(drop=True)

    # 5. Break-even analysis (overall night + per city, BOTH official and refund-adjusted)
    night_row = overall_pnl[overall_pnl["period_bucket"] == "night"]
    breakeven_overall: dict[str, Any] = {}
    breakeven_by_city: list[dict[str, Any]] = []
    sensitivity_official = pd.DataFrame()
    if not night_row.empty and int(night_row.iloc[0]["delivered_orders"]) > 0:
        nr = night_row.iloc[0]
        n_avg = float(nr["delivered_orders"]) / float(len(store_night_spine))
        breakeven_overall["official_cost_sheet"] = compute_break_even(
            gross_margin_pct=m,
            avg_gmv=float(nr["aov_gross_gmv_inr"]),
            avg_discount=float(nr["avg_discount_inr"]),
            avg_delivery_fee=float(nr["avg_delivery_fee_inr"]),
            avg_rider_cost=float(nr["avg_rider_cost_inr"]),
            packaging_cost=P,
            fixed_store_night_cost=cost_params.night_store_cost_per_store_per_night_inr,
            orders_per_store_night=n_avg,
            avg_refunded_gmv=0.0,
            definition_label="official_cost_sheet",
        )
        breakeven_overall["refund_adjusted_sensitivity"] = compute_break_even(
            gross_margin_pct=m,
            avg_gmv=float(nr["aov_gross_gmv_inr"]),
            avg_discount=float(nr["avg_discount_inr"]),
            avg_delivery_fee=float(nr["avg_delivery_fee_inr"]),
            avg_rider_cost=float(nr["avg_rider_cost_inr"]),
            packaging_cost=P,
            fixed_store_night_cost=cost_params.night_store_cost_per_store_per_night_inr,
            orders_per_store_night=n_avg,
            avg_refunded_gmv=float(nr["avg_refunded_gmv_inr"]),
            definition_label="refund_adjusted_sensitivity",
        )
        sensitivity_official = build_sensitivity_grid(
            gross_margin_pct=m,
            avg_gmv=float(nr["aov_gross_gmv_inr"]),
            avg_discount=float(nr["avg_discount_inr"]),
            avg_rider_cost=float(nr["avg_rider_cost_inr"]),
            packaging_cost=P,
            fixed_store_night_cost=cost_params.night_store_cost_per_store_per_night_inr,
            orders_per_store_night_values=[20, 30, round(n_avg, 2), 40, 50, 60, 80, 100],
            delivery_fee_values=[0.0, 15.0, 25.0, 35.0, 45.0, 55.0],
            avg_refunded_gmv=0.0,
        )

        for _, crow in city_night_pnl.iterrows():
            if int(crow["delivered_orders"]) == 0:
                continue
            c_n_avg = float(crow["delivered_orders"]) / float(crow["store_night_records"])
            breakeven_by_city.append(
                {
                    "city": crow["city"],
                    "official_cost_sheet": compute_break_even(
                        gross_margin_pct=m,
                        avg_gmv=float(crow["aov_gross_gmv_inr"]),
                        avg_discount=float(crow["avg_discount_inr"]),
                        avg_delivery_fee=float(crow["avg_delivery_fee_inr"]),
                        avg_rider_cost=float(crow["avg_rider_cost_inr"]),
                        packaging_cost=P,
                        fixed_store_night_cost=cost_params.night_store_cost_per_store_per_night_inr,
                        orders_per_store_night=c_n_avg,
                        avg_refunded_gmv=0.0,
                        definition_label="official_cost_sheet",
                    ),
                    "refund_adjusted_sensitivity": compute_break_even(
                        gross_margin_pct=m,
                        avg_gmv=float(crow["aov_gross_gmv_inr"]),
                        avg_discount=float(crow["avg_discount_inr"]),
                        avg_delivery_fee=float(crow["avg_delivery_fee_inr"]),
                        avg_rider_cost=float(crow["avg_rider_cost_inr"]),
                        packaging_cost=P,
                        fixed_store_night_cost=cost_params.night_store_cost_per_store_per_night_inr,
                        orders_per_store_night=c_n_avg,
                        avg_refunded_gmv=float(crow["avg_refunded_gmv_inr"]),
                        definition_label="refund_adjusted_sensitivity",
                    ),
                }
            )

    return {
        "cost_params": cost_params,
        "overall_pnl": overall_pnl,
        "city_night_pnl": city_night_pnl,
        "store_night_summary": store_night_summary,
        "store_night_pnl": store_night_pnl,
        "breakeven_overall": breakeven_overall,
        "breakeven_by_city": breakeven_by_city,
        "sensitivity_official": sensitivity_official,
    }


def run_unit_economics(db_path: Path = DUCKDB_PATH) -> dict[str, Any]:
    """Load processed data strictly read-only from DuckDB and compute full P&L."""
    cost_params = load_cost_params(db_path)
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        orders = con.execute("SELECT * FROM v_orders_post_launch_delivered").fetchdf()
        spine = con.execute("SELECT * FROM store_night_spine").fetchdf()
        rider_costs = con.execute("SELECT * FROM cost_rider_by_hour").fetchdf()
        hourly_sql = con.execute(
            resolve_sql_text("ue_city_store_hourly_profitability.sql")
        ).fetchdf()
        store_night_sql = con.execute(
            resolve_sql_text("ue_store_night_margin.sql")
        ).fetchdf()
    finally:
        con.close()

    res = compute_unit_economics_from_frames(orders, spine, rider_costs, cost_params)
    # Hourly P&L reports exact variable CM/order plus order-weighted shift overhead allocation
    hourly_sql = _finalize_pnl_table(hourly_sql, fixed_col="allocated_night_store_cost_inr")
    res["hourly_pnl"] = hourly_sql
    res["store_night_sql"] = store_night_sql
    return res


def export_unit_economics_report(
    ue: dict[str, Any],
    output_dir: Path = REPORTS_DIR,
) -> Path:
    """Export structured JSON report separating official & refund-adjusted metrics."""
    output_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "formula_documentation": {
            "official_headline": "CM/order = m * (A - D) + L - R - P - F/N",
            "refund_adjusted_sensitivity": "CM_adj/order = m * (A - D - G_r) + L - R - P - F/N",
            "breakeven_aov": "A* = D + (R + P + F/N - L) / m",
            "breakeven_delivery_fee": "L* = R + P + F/N - m * (A - D)",
            "breakeven_rider_cost": "R* = m * (A - D) + L - P - F/N",
            "breakeven_orders_per_store_night": "N* = F / (m * (A - D) + L - R - P)",
            "discount_note": "D is flat average discount amount in INR per delivered order across all equations.",
            "hourly_note": "Fixed store-night cost (INR 2,300/shift) covers 00:00-03:59 IST collectively; hourly fixed_cost_per_order_inr is an order-weighted shift allocation view, not an hour-specific causal cost.",
        },
        "overall_pnl": json.loads(ue["overall_pnl"].to_json(orient="records")),
        "city_night_pnl": json.loads(ue["city_night_pnl"].to_json(orient="records")),
        "store_night_summary": json.loads(ue["store_night_summary"].to_json(orient="records")),
        "hourly_pnl": json.loads(ue["hourly_pnl"].to_json(orient="records")),
        "breakeven_overall": ue["breakeven_overall"],
        "breakeven_by_city": ue["breakeven_by_city"],
        "sensitivity_official": json.loads(ue["sensitivity_official"].to_json(orient="records")),
    }
    out_path = output_dir / "unit_economics_report.json"
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out_path
