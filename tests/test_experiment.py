"""Validation tests for `src/experiment.py` (synthetic + full dataset)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.experiment import (
    analyze_conditional_aov_cluster_bootstrap,
    analyze_experiment_from_frames,
    analyze_weekly_trends_and_novelty,
    bootstrap_weekly_panel_by_customer,
    check_srm,
    newcombe_diff_interval,
    permutation_test_diff_means,
    run_experiment_analysis,
    stratified_bootstrap_diff_and_lift,
    wilson_score_interval,
)


def test_wilson_and_newcombe_intervals_match_known_properties() -> None:
    # Edge cases: 0/100 and 100/100 stay strictly within [0, 1]
    lo0, hi0 = wilson_score_interval(0, 100)
    assert lo0 == 0.0 and 0.0 < hi0 < 0.05
    lo1, hi1 = wilson_score_interval(100, 100)
    assert 0.95 < lo1 < 1.0 and hi1 == 1.0

    # Symmetric case: 50/100 centered at 0.5
    lo, hi = wilson_score_interval(50, 100)
    assert (lo + hi) / 2.0 == pytest.approx(0.5, abs=1e-6)
    assert lo < 0.5 < hi

    # Newcombe difference: 60/100 vs 40/100 -> diff = +0.20, CI contains 0.20 and > 0
    nc_lo, nc_hi = newcombe_diff_interval(60, 100, 40, 100)
    assert nc_lo > 0.0
    assert nc_lo < 0.20 < nc_hi


def test_stratified_bootstrap_is_reproducible_and_valid() -> None:
    rng = np.random.default_rng(42)
    t = rng.poisson(1.2, size=500).astype(float)
    c = rng.poisson(0.8, size=500).astype(float)
    r1 = stratified_bootstrap_diff_and_lift(t, c, n_boot=500, seed=123)
    r2 = stratified_bootstrap_diff_and_lift(t, c, n_boot=500, seed=123)
    assert r1 == r2
    obs_diff = t.mean() - c.mean()
    assert r1["diff_ci_low"] < obs_diff < r1["diff_ci_high"]
    obs_lift = 100.0 * obs_diff / c.mean()
    assert r1["lift_pct_ci_low"] < obs_lift < r1["lift_pct_ci_high"]


def test_srm_detects_imbalance_and_accepts_balanced_split() -> None:
    balanced = pd.DataFrame(
        {
            "customer_id": [f"C{i}" for i in range(1000)],
            "experiment_group": ["free_delivery"] * 505 + ["control"] * 495,
            "city": ["Bengaluru"] * 1000,
        }
    )
    assert check_srm(balanced)["srm_detected"] is False

    skewed = pd.DataFrame(
        {
            "customer_id": [f"C{i}" for i in range(1000)],
            "experiment_group": ["free_delivery"] * 600 + ["control"] * 400,
            "city": ["Bengaluru"] * 1000,
        }
    )
    assert check_srm(skewed)["srm_detected"] is True


def test_weekly_panel_uses_all_assigned_users_not_active_only() -> None:
    users = pd.DataFrame(
        {
            "customer_id": ["T1", "T2", "C1", "C2"],
            "experiment_group": ["free_delivery", "free_delivery", "control", "control"],
        }
    )
    # Only T1 ordered in week 1 (2 orders); T2, C1, C2 had 0 orders!
    weekly_orders = pd.DataFrame(
        [
            {
                "customer_id": "T1",
                "exp_week": 1,
                "night_orders": 2,
                "night_gmv": 800.0,
                "night_var_cm_official": 50.0,
            }
        ]
    )
    res = analyze_weekly_trends_and_novelty(users, weekly_orders, n_weeks=2, n_boot=200, seed=7)
    assert res["panel_rows"] == 8  # 4 assigned users x 2 weeks
    w1 = res["weekly_metrics"][0]
    assert w1["free_delivery_n"] == 2
    assert w1["control_n"] == 2
    # Mean across ALL assigned users = (2 + 0) / 2 = 1.0 (NOT 2.0 active-only!)
    assert w1["free_delivery_orders_per_user"] == pytest.approx(1.0)
    assert w1["control_orders_per_user"] == pytest.approx(0.0)
    assert w1["free_delivery_conv_rate"] == pytest.approx(0.5)


def test_synthetic_experiment_full_flow() -> None:
    rng = np.random.default_rng(99)
    n_arm = 400
    cids = [f"C{i}" for i in range(2 * n_arm)]
    groups = ["free_delivery"] * n_arm + ["control"] * n_arm
    t_orders = rng.poisson(0.9, size=n_arm)
    c_orders = rng.poisson(0.5, size=n_arm)
    orders = np.concatenate([t_orders, c_orders])

    user_df = pd.DataFrame(
        {
            "customer_id": cids,
            "experiment_group": groups,
            "city": ["Bengaluru"] * (2 * n_arm),
            "post_night_orders": orders,
            "post_night_converted": (orders >= 1).astype(int),
            "post_night_gmv": orders * 400.0,
            "post_night_var_cm_official": orders * 20.0,
            "post_night_var_cm_refund_adj": orders * 18.0,
            "post_night_full_cm_official": orders * -10.0,
            "post_day_orders": rng.poisson(3.0, size=2 * n_arm),
            "post_total_orders": orders + 3,
            "post_total_converted": rng.binomial(1, 0.95, size=2 * n_arm),
            "post_total_gmv": (orders + 3) * 400.0,
            "post_total_var_cm_official": (orders + 3) * 20.0,
            "pre_orders": rng.poisson(3.0, size=2 * n_arm),
            "pre_converted": rng.binomial(1, 0.95, size=2 * n_arm),
            "pre_gmv": rng.normal(1200.0, 200.0, size=2 * n_arm),
            "pre_discount": rng.uniform(0.0, 75.0, size=2 * n_arm),
            "pre_var_cm_official": rng.normal(180.0, 40.0, size=2 * n_arm),
        }
    )
    weekly_df = pd.DataFrame(
        {
            "customer_id": cids,
            "exp_week": [1] * (2 * n_arm),
            "night_orders": orders,
            "night_gmv": orders * 400.0,
            "night_var_cm_official": orders * 20.0,
        }
    )
    rep = analyze_experiment_from_frames(user_df, weekly_df, n_boot=300, n_perm=199, n_weeks=2, seed=5)
    assert rep["srm_check"]["srm_detected"] is False
    assert rep["pretreatment_baseline_balance"]["assessment_name"] == "Pre-treatment baseline balance assessment"
    assert rep["primary_metric"]["abs_diff"] > 0.2
    assert rep["primary_metric"]["welch_p_value"] < 0.001
    assert rep["weekly_trends_and_novelty"]["panel_rows"] == 2 * (2 * n_arm)


def test_conditional_aov_cluster_bootstrap_and_zero_order_exclusion() -> None:
    """Verify AOV uses ratio-of-means over ordering customers only & cluster-resamples users."""
    user_df = pd.DataFrame(
        {
            "customer_id": ["T1", "T2", "T3", "C1", "C2", "C3"],
            "experiment_group": ["free_delivery"] * 3 + ["control"] * 3,
            "post_night_orders": [2, 1, 0, 1, 3, 0],
            "post_night_gmv": [1000.0, 400.0, 0.0, 500.0, 900.0, 0.0],
        }
    )
    res = analyze_conditional_aov_cluster_bootstrap(
        user_df,
        gmv_col="post_night_gmv",
        orders_col="post_night_orders",
        label="Test Night AOV",
        n_boot=500,
        seed=11,
    )
    # T: (1000+400)/(2+1) = 466.6667 over 2 ordering users (T3 excluded as 0 orders!)
    # C: (500+900)/(1+3) = 350.0 over 2 ordering users (C3 excluded as 0 orders!)
    assert res["conditional_on_ordering"] is True
    assert res["inference_method"] == "user_level_cluster_bootstrap_ratio_of_means"
    assert res["free_delivery_orders"] == 3
    assert res["free_delivery_ordering_customers"] == 2
    assert res["control_orders"] == 4
    assert res["control_ordering_customers"] == 2
    assert res["free_delivery_aov_inr"] == pytest.approx(1400.0 / 3.0, abs=0.01)
    assert res["control_aov_inr"] == pytest.approx(350.0, abs=0.01)
    assert res["abs_diff_inr"] == pytest.approx(1400.0 / 3.0 - 350.0, abs=0.01)
    assert res["rel_diff_pct"] == pytest.approx(100.0 * (1400.0 / 3.0 - 350.0) / 350.0, abs=0.01)
    assert res["bootstrap_diff_ci_low_inr"] <= res["abs_diff_inr"] <= res["bootstrap_diff_ci_high_inr"]


def test_weekly_panel_bootstrap_preserves_customer_week_clusters() -> None:
    """Confirm bootstrap resamples customers (retaining all 8 weekly observations intact)."""
    # Every customer has IDENTICAL values across all 8 weeks (perfect autocorrelation = 1.0).
    # Under true customer-level cluster bootstrap, early (W1-W4) minus late (W5-W8) MUST be
    # identically 0.0 in EVERY replicate (CI = [0.0, 0.0], SE = 0.0).
    # Independent customer-week resampling would falsely produce nonzero variance!
    rng = np.random.default_rng(7)
    t_base = rng.choice([0.0, 1.0, 2.0, 5.0], size=(200, 1))
    c_base = rng.choice([0.0, 1.0, 3.0], size=(200, 1))
    t_mat = np.repeat(t_base, 8, axis=1)
    c_mat = np.repeat(c_base, 8, axis=1)

    boot = bootstrap_weekly_panel_by_customer(t_mat, c_mat, n_boot=300, seed=42)
    assert boot["resampling_unit"].startswith("customer_id")
    assert boot["late_minus_early_diff_se"] == pytest.approx(0.0, abs=1e-12)
    assert boot["late_minus_early_diff_ci_low"] == pytest.approx(0.0, abs=1e-12)
    assert boot["late_minus_early_diff_ci_high"] == pytest.approx(0.0, abs=1e-12)
    # Also all 8 weekly SEs must match identically because every week carries the same customers
    assert np.allclose(boot["diff_se"], boot["diff_se"][0], atol=1e-12)


def test_permutation_test_metadata_and_add_one_smoothing() -> None:
    t = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    c = np.array([1.0, 1.0, 2.0, 2.0, 3.0])
    res = permutation_test_diff_means(t, c, n_perm=500, seed=2026)
    assert res["n_perm"] == 500
    assert res["seed"] == 2026
    assert res["min_possible_p_value"] == pytest.approx(1.0 / 501.0)
    assert res["p_value"] == pytest.approx((res["extreme_count"] + 1) / 501.0)
    assert "add_one_smoothing" in res["p_value_method"]


def test_full_dataset_experiment_integrity() -> None:
    rep = run_experiment_analysis(n_boot=2000, n_perm=500)
    assert rep["srm_check"]["total_assigned_users"] == 42000
    assert rep["srm_check"]["free_delivery_n"] == 21098
    assert rep["srm_check"]["control_n"] == 20902
    assert rep["weekly_trends_and_novelty"]["panel_rows"] == 42000 * 8
    assert len(rep["weekly_trends_and_novelty"]["weekly_metrics"]) == 8
    assert rep["weekly_trends_and_novelty"]["bootstrap_resampling_unit"].startswith("customer_id")
    # Verify Q12 matches primary_metric exactly
    pm = rep["primary_metric"]
    assert pm["free_delivery_n"] + pm["control_n"] == 42000
    assert "permutation_p_value_method" in pm
    assert "primary_inference_documentation" in rep
    # Verify binary metrics include Wilson + Newcombe keys
    conv = next(m for m in rep["secondary_metrics"] if m["metric"] == "post_night_converted")
    assert "free_delivery_wilson_ci_low" in conv
    assert "newcombe_ci_low" in conv
    assert "holm_adjusted_p_value" in conv
    # Verify conditional AOV completeness (night + overall)
    for key in ("night_aov", "overall_aov"):
        aov = rep["conditional_aov_analysis"][key]
        assert aov["conditional_on_ordering"] is True
        assert aov["free_delivery_orders"] > 0 and aov["control_orders"] > 0
        assert aov["free_delivery_ordering_customers"] > 0 and aov["control_ordering_customers"] > 0
        assert "bootstrap_diff_ci_low_inr" in aov
        assert "bootstrap_rel_diff_pct_ci_low" in aov
        assert "p_value_cluster_bootstrap_wald" in aov
