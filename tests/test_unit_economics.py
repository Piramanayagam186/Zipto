"""Validation tests for `src/unit_economics.py` (synthetic + full dataset)."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from src.unit_economics import (
    CostParams,
    compute_break_even,
    compute_cm_per_order,
    compute_unit_economics_from_frames,
    run_unit_economics,
)


def test_break_even_formulas_are_algebraically_exact() -> None:
    """Every break-even threshold plugged back into CM/order MUST yield exactly 0.0."""
    params = dict(
        gross_margin_pct=0.22,
        avg_gmv=450.0,
        avg_discount=30.0,
        avg_delivery_fee=12.0,
        avg_rider_cost=58.0,
        packaging_cost=7.0,
        fixed_store_night_cost=2300.0,
        orders_per_store_night=35.0,
    )
    be_off = compute_break_even(**params, avg_refunded_gmv=0.0)
    # Plug A* back in -> CM = 0
    assert compute_cm_per_order(
        **{**params, "avg_gmv": be_off["breakeven_aov_inr"]}
    ) == pytest.approx(0.0, abs=1e-3)
    # Plug L* back in -> CM = 0
    assert compute_cm_per_order(
        **{**params, "avg_delivery_fee": be_off["breakeven_delivery_fee_inr"]}
    ) == pytest.approx(0.0, abs=1e-3)
    # Plug R* back in -> CM = 0
    assert compute_cm_per_order(
        **{**params, "avg_rider_cost": be_off["breakeven_rider_cost_inr"]}
    ) == pytest.approx(0.0, abs=1e-3)
    # Plug N* back in -> CM = 0
    assert be_off["orders_breakeven_reachable"] is True
    assert compute_cm_per_order(
        **{**params, "orders_per_store_night": be_off["breakeven_orders_per_store_night"]}
    ) == pytest.approx(0.0, abs=1e-3)

    # Verify refund-adjusted break-even A* shifts up by exactly G_r
    be_adj = compute_break_even(
        **params, avg_refunded_gmv=20.0, definition_label="refund_adjusted_sensitivity"
    )
    assert be_adj["breakeven_aov_inr"] - be_off["breakeven_aov_inr"] == pytest.approx(20.0, abs=1e-4)
    assert compute_cm_per_order(
        **{**params, "avg_gmv": be_adj["breakeven_aov_inr"], "avg_refunded_gmv": 20.0}
    ) == pytest.approx(0.0, abs=1e-3)


def test_break_even_unreachable_when_variable_cm_non_positive() -> None:
    be = compute_break_even(
        gross_margin_pct=0.22,
        avg_gmv=100.0,
        avg_discount=20.0,  # 0.22 * 80 = 17.6
        avg_delivery_fee=0.0,
        avg_rider_cost=58.0,
        packaging_cost=7.0,
        fixed_store_night_cost=2300.0,
        orders_per_store_night=30.0,
    )
    assert be["current_variable_cm_per_order_inr"] < 0
    assert be["orders_breakeven_reachable"] is False
    assert be["breakeven_orders_per_store_night"] is None


def test_synthetic_zero_order_store_night_retains_fixed_cost() -> None:
    """Hand-calculated check: 2 stores x 2 nights = 4 spine rows, 1 with zero orders."""
    cost_params = CostParams(
        gross_margin_on_goods=0.22,
        packaging_cost_per_order=7.0,
        night_store_cost_per_store_per_night_inr=2300.0,
        notes="test",
    )
    rider_costs = pd.DataFrame([{"hour": 1, "rider_cost_per_order": 58.0}, {"hour": 12, "rider_cost_per_order": 34.0}])
    spine = pd.DataFrame(
        [
            {"store_id": "S1", "city": "CityA", "night_date_ist": date(2026, 9, 28), "fixed_night_cost_inr": 2300.0, "is_zero_order_night": False},
            {"store_id": "S2", "city": "CityB", "night_date_ist": date(2026, 9, 28), "fixed_night_cost_inr": 2300.0, "is_zero_order_night": True},
        ]
    )
    orders = pd.DataFrame(
        [
            # Night order in CityA: net_merch = 0.22*(500-50)=99; +25 fee -58 rider -7 pack = 59.0 var CM
            # Refund-adjusted: 0.22*(500-50-100)=77; +25 -58 -7 = 37.0 var CM
            {
                "order_id": "O1", "store_id": "S1", "city_clean": "CityA",
                "order_date_ist": date(2026, 9, 28), "ist_hour": 1,
                "is_night": True, "period_bucket": "night",
                "gmv": 500.0, "discount": 50.0, "delivery_fee": 25.0, "refunded_gmv_abs": 100.0,
            },
            # Day order in CityA: net_merch = 0.22*(400-0)=88; +15 -34 -7 = 62.0 var CM
            {
                "order_id": "O2", "store_id": "S1", "city_clean": "CityA",
                "order_date_ist": date(2026, 9, 28), "ist_hour": 12,
                "is_night": False, "period_bucket": "day",
                "gmv": 400.0, "discount": 0.0, "delivery_fee": 15.0, "refunded_gmv_abs": 0.0,
            },
        ]
    )
    res = compute_unit_economics_from_frames(orders, spine, rider_costs, cost_params)

    # Overall night fixed cost MUST include BOTH S1 and zero-order S2 = 4,600!
    night = res["overall_pnl"].set_index("period_bucket").loc["night"]
    assert night["fixed_night_cost_inr"] == pytest.approx(4600.0)
    assert night["total_cm_official_inr"] == pytest.approx(59.0 - 4600.0)
    assert night["total_cm_refund_adj_inr"] == pytest.approx(37.0 - 4600.0)
    assert night["zero_order_nights"] == 1

    # Day has 0 fixed night cost
    day = res["overall_pnl"].set_index("period_bucket").loc["day"]
    assert day["fixed_night_cost_inr"] == pytest.approx(0.0)
    assert day["total_cm_official_inr"] == pytest.approx(62.0)

    # CityB MUST still show -2,300 total CM even with 0 delivered night orders!
    city_b = res["city_night_pnl"].set_index("city").loc["CityB"]
    assert city_b["delivered_orders"] == 0
    assert city_b["total_cm_official_inr"] == pytest.approx(-2300.0)
    assert pd.isna(city_b["cm_official_per_order_inr"])


def test_full_dataset_sql_and_pandas_unit_economics_reconcile() -> None:
    ue = run_unit_economics()
    # Store-night SQL matches Pandas table row-for-row on totals
    sn_pd = ue["store_night_pnl"]
    sn_sql = ue["store_night_sql"]
    assert len(sn_pd) == len(sn_sql) == 896
    assert sn_pd["fixed_night_cost_inr"].sum() == pytest.approx(2060800.0)
    assert sn_pd["total_cm_official_inr"].sum() == pytest.approx(
        sn_sql["total_cm_official_inr"].sum(), abs=0.05
    )
    assert sn_pd["total_cm_refund_adj_inr"].sum() == pytest.approx(
        sn_sql["total_cm_refund_adj_inr"].sum(), abs=0.05
    )

    # Refund drag is strictly >= 0 and equals 0.22 * sum(refunded_gmv)
    night_row = ue["overall_pnl"].set_index("period_bucket").loc["night"]
    expected_drag = 0.22 * night_row["refunded_gmv_inr"]
    assert night_row["refund_margin_drag_inr"] == pytest.approx(expected_drag, abs=0.05)

    # Hourly night order sum equals overall night orders & allocated fixed cost equals 2,060,800
    h_night = ue["hourly_pnl"][ue["hourly_pnl"]["period_bucket"] == "night"]
    assert int(h_night["delivered_orders"].sum()) == int(night_row["delivered_orders"])
    assert h_night["allocated_night_store_cost_inr"].sum() == pytest.approx(2060800.0, abs=0.05)

    # Verify break-even A* plugs back to ~0
    be_off = ue["breakeven_overall"]["official_cost_sheet"]
    a = be_off["assumptions"]
    assert compute_cm_per_order(
        gross_margin_pct=a["m_gross_margin_pct"],
        avg_gmv=be_off["breakeven_aov_inr"],
        avg_discount=a["D_avg_discount_inr"],
        avg_delivery_fee=a["L_avg_delivery_fee_inr"],
        avg_rider_cost=a["R_avg_rider_cost_inr"],
        packaging_cost=a["P_packaging_cost_inr"],
        fixed_store_night_cost=a["F_fixed_night_store_cost_inr"],
        orders_per_store_night=a["N_orders_per_store_night"],
    ) == pytest.approx(0.0, abs=1e-2)
