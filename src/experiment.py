"""Intention-to-Treat (ITT) experiment analysis engine for Zippto Night Owl.

Experimental unit: customer_id (42,000 users assigned on 2026-09-28).
Groups: `free_delivery` (treatment, INR 0 night delivery fee) vs `control` (INR 25).

Key methodological safeguards:
- Strict ITT anchored on all 42,000 assigned users (zero-order users retained).
- Weekly trends built on exact 42,000 x 8 = 336,000 user-week observations.
- Binary outcomes: Wilson score CIs per group + Newcombe (method 10) CI for difference
  + two-proportion z-test.
- Continuous outcomes (incl. primary Q12 night orders/user): stratified customer-level
  bootstrap CIs preserving treatment/control assignment, Welch's t-test, Mann-Whitney U,
  and customer-level randomisation (permutation) test on primary endpoint.
- Holm-Bonferroni multiplicity adjustment across secondary ITT tests.
- Pre-treatment baseline balance assessment (explicitly labelled as historical behavior
  comparison, NOT a separate randomized experiment) with SMDs and city balance.
- Variable CM per assigned user as primary economic metric (avoids fixed-cost allocation
  artifact); fully-loaded CM shown separately as a caveated sensitivity view.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import proportions_ztest

from src.analytics_sql import REPORTS_DIR, resolve_sql_text
from src.config import DUCKDB_PATH, OPERATING_END_DATE, OPERATING_START_DATE

TREATMENT_GROUP = "free_delivery"
CONTROL_GROUP = "control"
DEFAULT_ALPHA = 0.05
DEFAULT_BOOTSTRAP_RESAMPLES = 5000
DEFAULT_PERMUTATION_RESAMPLES = 10000
DEFAULT_SEED = 20260928
EXPERIMENT_WEEKS = 8


# ---------------------------------------------------------------------------
# Confidence interval & hypothesis-test primitives
# ---------------------------------------------------------------------------
def wilson_score_interval(
    successes: int,
    n: int,
    alpha: float = DEFAULT_ALPHA,
) -> tuple[float, float]:
    """Two-sided Wilson score confidence interval for a binomial proportion."""
    if n <= 0:
        raise ValueError("n must be positive.")
    if successes < 0 or successes > n:
        raise ValueError("successes must be between 0 and n.")
    z = float(stats.norm.ppf(1.0 - alpha / 2.0))
    z2 = z * z
    p = successes / n
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half_width = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)) / denom
    lo = 0.0 if successes == 0 else max(0.0, center - half_width)
    hi = 1.0 if successes == n else min(1.0, center + half_width)
    return lo, hi


def newcombe_diff_interval(
    k_treat: int,
    n_treat: int,
    k_ctrl: int,
    n_ctrl: int,
    alpha: float = DEFAULT_ALPHA,
) -> tuple[float, float]:
    """Newcombe (method 10) CI for difference of two independent proportions (p_T - p_C)."""
    p1 = k_treat / n_treat
    p2 = k_ctrl / n_ctrl
    l1, u1 = wilson_score_interval(k_treat, n_treat, alpha=alpha)
    l2, u2 = wilson_score_interval(k_ctrl, n_ctrl, alpha=alpha)
    diff = p1 - p2
    lower = diff - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2)
    upper = diff + math.sqrt((p2 - l2) ** 2 + (u1 - p1) ** 2)
    return lower, upper


def stratified_bootstrap_diff_and_lift(
    treat_values: np.ndarray,
    ctrl_values: np.ndarray,
    *,
    n_boot: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    seed: int = DEFAULT_SEED,
    alpha: float = DEFAULT_ALPHA,
    chunk_size: int = 250,
) -> dict[str, float | None]:
    """Stratified customer-level bootstrap preserving group sizes & assignments.

    Resamples `free_delivery` independently with replacement (size n_T) and
    `control` independently with replacement (size n_C) using a fixed seed.
    """
    t = np.asarray(treat_values, dtype=np.float64)
    c = np.asarray(ctrl_values, dtype=np.float64)
    n_t, n_c = len(t), len(c)
    if n_t == 0 or n_c == 0:
        raise ValueError("Both treatment and control arrays must be non-empty.")

    rng = np.random.default_rng(seed)
    boot_diffs = np.empty(n_boot, dtype=np.float64)
    boot_lifts = np.empty(n_boot, dtype=np.float64)

    done = 0
    while done < n_boot:
        b = min(chunk_size, n_boot - done)
        t_idx = rng.integers(0, n_t, size=(b, n_t))
        c_idx = rng.integers(0, n_c, size=(b, n_c))
        t_means = t[t_idx].mean(axis=1)
        c_means = c[c_idx].mean(axis=1)
        boot_diffs[done : done + b] = t_means - c_means
        with np.errstate(divide="ignore", invalid="ignore"):
            boot_lifts[done : done + b] = np.where(
                c_means != 0.0, 100.0 * (t_means - c_means) / c_means, np.nan
            )
        done += b

    lo_q = 100.0 * (alpha / 2.0)
    hi_q = 100.0 * (1.0 - alpha / 2.0)
    diff_ci_low, diff_ci_high = np.percentile(boot_diffs, [lo_q, hi_q])

    valid_lifts = boot_lifts[~np.isnan(boot_lifts)]
    if len(valid_lifts) > 0:
        lift_ci_low, lift_ci_high = np.percentile(valid_lifts, [lo_q, hi_q])
        lift_lo_out: float | None = float(lift_ci_low)
        lift_hi_out: float | None = float(lift_ci_high)
    else:
        lift_lo_out, lift_hi_out = None, None

    return {
        "diff_ci_low": float(diff_ci_low),
        "diff_ci_high": float(diff_ci_high),
        "lift_pct_ci_low": lift_lo_out,
        "lift_pct_ci_high": lift_hi_out,
        "bootstrap_se_diff": float(np.std(boot_diffs, ddof=1)),
        "n_boot": int(n_boot),
        "seed": int(seed),
    }


def permutation_test_diff_means(
    treat_values: np.ndarray,
    ctrl_values: np.ndarray,
    *,
    n_perm: int = DEFAULT_PERMUTATION_RESAMPLES,
    seed: int = DEFAULT_SEED,
) -> dict[str, float | int | str]:
    """Two-sided customer-level randomisation (permutation) test for mean difference.

    Under the sharp null hypothesis of identical distributions across arms, randomly
    permutes customer group labels `n_perm` times. Uses add-one smoothing:
        p = (count(|perm_diff| >= |obs_diff|) + 1) / (n_perm + 1)
    guaranteeing a valid non-zero p-value with floor 1 / (n_perm + 1).
    """
    t = np.asarray(treat_values, dtype=np.float64)
    c = np.asarray(ctrl_values, dtype=np.float64)
    n_t = len(t)
    pooled = np.concatenate([t, c])
    n_total = len(pooled)
    pooled_sum = float(pooled.sum())
    obs_diff = float(t.mean() - c.mean())

    rng = np.random.default_rng(seed)
    n_c = n_total - n_t
    extreme = 0
    for _ in range(n_perm):
        idx = rng.choice(n_total, size=n_t, replace=False)
        t_sum = float(pooled[idx].sum())
        c_sum = pooled_sum - t_sum
        perm_diff = (t_sum / n_t) - (c_sum / n_c)
        if abs(perm_diff) >= abs(obs_diff) - 1e-12:
            extreme += 1

    # Add-one smoothing guarantees valid p-value in (0, 1]
    p_value = (extreme + 1) / (n_perm + 1)
    return {
        "observed_diff": obs_diff,
        "extreme_count": int(extreme),
        "p_value": float(p_value),
        "min_possible_p_value": float(1.0 / (n_perm + 1)),
        "p_value_method": "two_sided_add_one_smoothing: (extreme_count + 1) / (n_perm + 1)",
        "n_perm": int(n_perm),
        "seed": int(seed),
    }


def analyze_conditional_aov_cluster_bootstrap(
    user_df: pd.DataFrame,
    *,
    gmv_col: str,
    orders_col: str,
    label: str,
    n_boot: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    seed: int = DEFAULT_SEED,
    alpha: float = DEFAULT_ALPHA,
    chunk_size: int = 250,
) -> dict[str, Any]:
    """Compare conditional AOV (SUM(gmv) / SUM(orders)) via USER-LEVEL cluster bootstrap.

    IMPORTANT: AOV is conditional on placing at least one order (`orders_col > 0`).
    Because free delivery may induce smaller marginal orders, this is NOT a pure
    unconditional causal ITT estimate and is subject to selection bias.

    Inference resamples DISTINCT ORDERING CUSTOMERS with replacement within each arm,
    retaining all orders for each selected customer (never treating orders as independent).
    """
    t_sub = user_df.loc[
        (user_df["experiment_group"] == TREATMENT_GROUP) & (user_df[orders_col] > 0)
    ]
    c_sub = user_df.loc[
        (user_df["experiment_group"] == CONTROL_GROUP) & (user_df[orders_col] > 0)
    ]

    t_gmv = t_sub[gmv_col].to_numpy(dtype=np.float64)
    t_ord = t_sub[orders_col].to_numpy(dtype=np.float64)
    c_gmv = c_sub[gmv_col].to_numpy(dtype=np.float64)
    c_ord = c_sub[orders_col].to_numpy(dtype=np.float64)

    n_t_users, n_c_users = len(t_gmv), len(c_gmv)
    t_total_orders, c_total_orders = int(t_ord.sum()), int(c_ord.sum())
    t_aov = float(t_gmv.sum() / t_total_orders)
    c_aov = float(c_gmv.sum() / c_total_orders)
    abs_diff = t_aov - c_aov
    rel_diff_pct = 100.0 * abs_diff / c_aov if c_aov != 0.0 else None

    rng = np.random.default_rng(seed)
    boot_diffs = np.empty(n_boot, dtype=np.float64)
    boot_rels = np.empty(n_boot, dtype=np.float64)
    done = 0
    while done < n_boot:
        b = min(chunk_size, n_boot - done)
        t_idx = rng.integers(0, n_t_users, size=(b, n_t_users))
        c_idx = rng.integers(0, n_c_users, size=(b, n_c_users))
        t_a = t_gmv[t_idx].sum(axis=1) / t_ord[t_idx].sum(axis=1)
        c_a = c_gmv[c_idx].sum(axis=1) / c_ord[c_idx].sum(axis=1)
        boot_diffs[done : done + b] = t_a - c_a
        boot_rels[done : done + b] = 100.0 * (t_a - c_a) / c_a
        done += b

    lo_q = 100.0 * (alpha / 2.0)
    hi_q = 100.0 * (1.0 - alpha / 2.0)
    diff_lo, diff_hi = np.percentile(boot_diffs, [lo_q, hi_q])
    rel_lo, rel_hi = np.percentile(boot_rels, [lo_q, hi_q])
    se_diff = float(np.std(boot_diffs, ddof=1))
    # Two-sided normal-approx z-test using cluster-bootstrap SE
    z_stat = abs_diff / se_diff if se_diff > 0 else 0.0
    p_value_se = float(2.0 * stats.norm.sf(abs(z_stat)))
    # Also report centered two-sided empirical bootstrap p-value
    p_left = float(np.mean(boot_diffs <= 0.0))
    p_right = float(np.mean(boot_diffs >= 0.0))
    p_value_emp = min(1.0, 2.0 * min(p_left, p_right))

    return {
        "metric": f"{gmv_col}_per_order_conditional",
        "label": label,
        "conditional_on_ordering": True,
        "selection_bias_warning": (
            "Conditional on placing >= 1 delivered order in the period. Free delivery may "
            "attract smaller marginal baskets (composition/selection effect), so this is "
            "diagnostic and NOT a pure unconditional causal ITT estimate."
        ),
        "inference_method": "user_level_cluster_bootstrap_ratio_of_means",
        "free_delivery_orders": t_total_orders,
        "free_delivery_ordering_customers": int(n_t_users),
        "free_delivery_aov_inr": round(t_aov, 2),
        "control_orders": c_total_orders,
        "control_ordering_customers": int(n_c_users),
        "control_aov_inr": round(c_aov, 2),
        "abs_diff_inr": round(abs_diff, 4),
        "rel_diff_pct": round(rel_diff_pct, 4) if rel_diff_pct is not None else None,
        "bootstrap_se_diff_inr": round(se_diff, 4),
        "bootstrap_diff_ci_low_inr": round(float(diff_lo), 4),
        "bootstrap_diff_ci_high_inr": round(float(diff_hi), 4),
        "bootstrap_rel_diff_pct_ci_low": round(float(rel_lo), 4),
        "bootstrap_rel_diff_pct_ci_high": round(float(rel_hi), 4),
        "z_stat_cluster_bootstrap": round(float(z_stat), 4),
        "p_value_cluster_bootstrap_wald": p_value_se,
        "p_value_cluster_bootstrap_two_sided": p_value_emp,
        "significant_0_05": bool(p_value_se < alpha),
        "n_boot": int(n_boot),
        "seed": int(seed),
    }


def bootstrap_weekly_panel_by_customer(
    treat_matrix: np.ndarray,
    ctrl_matrix: np.ndarray,
    *,
    n_boot: int = 2000,
    seed: int = DEFAULT_SEED,
    alpha: float = DEFAULT_ALPHA,
    chunk_size: int = 100,
) -> dict[str, Any]:
    """Joint customer-level cluster bootstrap over an (n_customers, n_weeks) panel.

    Each bootstrap replicate samples `n_T` treatment customers and `n_C` control
    customers WITH REPLACEMENT and retains ALL weekly observations for every selected
    customer. Individual customer-week records are NEVER resampled independently.
    """
    t = np.asarray(treat_matrix, dtype=np.float64)
    c = np.asarray(ctrl_matrix, dtype=np.float64)
    n_t, n_weeks = t.shape
    n_c, n_weeks_c = c.shape
    if n_weeks != n_weeks_c:
        raise ValueError("Treatment and control matrices must have the same number of weeks.")

    rng = np.random.default_rng(seed)
    boot_diffs = np.empty((n_boot, n_weeks), dtype=np.float64)
    boot_lifts = np.empty((n_boot, n_weeks), dtype=np.float64)

    done = 0
    while done < n_boot:
        b = min(chunk_size, n_boot - done)
        t_idx = rng.integers(0, n_t, size=(b, n_t))
        c_idx = rng.integers(0, n_c, size=(b, n_c))
        # Aggregate via bincount weights per replicate so memory stays tiny for 42k x 8!
        for i in range(b):
            tw = np.bincount(t_idx[i], minlength=n_t).astype(np.float64) / n_t
            cw = np.bincount(c_idx[i], minlength=n_c).astype(np.float64) / n_c
            t_wk_means = tw @ t
            c_wk_means = cw @ c
            diff = t_wk_means - c_wk_means
            boot_diffs[done + i, :] = diff
            with np.errstate(divide="ignore", invalid="ignore"):
                boot_lifts[done + i, :] = np.where(
                    c_wk_means != 0.0, 100.0 * diff / c_wk_means, np.nan
                )
        done += b

    lo_q = 100.0 * (alpha / 2.0)
    hi_q = 100.0 * (1.0 - alpha / 2.0)
    diff_ci_low, diff_ci_high = np.percentile(boot_diffs, [lo_q, hi_q], axis=0)
    diff_se = np.std(boot_diffs, axis=0, ddof=1)

    early_end = max(1, n_weeks // 2)
    early_diff_boot = boot_diffs[:, :early_end].mean(axis=1)
    late_diff_boot = boot_diffs[:, early_end:].mean(axis=1)
    late_minus_early_boot = late_diff_boot - early_diff_boot
    lme_lo, lme_hi = np.percentile(late_minus_early_boot, [lo_q, hi_q])

    return {
        "resampling_unit": "customer_id (all weeks retained together per selected customer)",
        "n_boot": int(n_boot),
        "seed": int(seed),
        "diff_ci_low": diff_ci_low,
        "diff_ci_high": diff_ci_high,
        "diff_se": diff_se,
        "late_minus_early_diff_ci_low": float(lme_lo),
        "late_minus_early_diff_ci_high": float(lme_hi),
        "late_minus_early_diff_se": float(np.std(late_minus_early_boot, ddof=1)),
    }


def standardized_mean_diff(treat_values: np.ndarray, ctrl_values: np.ndarray) -> float:
    """Compute Cohen's d / standardized mean difference between two arms."""
    t = np.asarray(treat_values, dtype=np.float64)
    c = np.asarray(ctrl_values, dtype=np.float64)
    v_t = float(np.var(t, ddof=1))
    v_c = float(np.var(c, ddof=1))
    pooled_sd = math.sqrt(0.5 * (v_t + v_c))
    if pooled_sd == 0.0:
        return 0.0
    return float((t.mean() - c.mean()) / pooled_sd)


# ---------------------------------------------------------------------------
# Experiment diagnostic components
# ---------------------------------------------------------------------------
def check_srm(user_df: pd.DataFrame, alpha: float = 0.01) -> dict[str, Any]:
    """Sample Ratio Mismatch (SRM) chi-square test overall and by city (50/50 split)."""
    overall_counts = user_df["experiment_group"].value_counts()
    n_t = int(overall_counts.get(TREATMENT_GROUP, 0))
    n_c = int(overall_counts.get(CONTROL_GROUP, 0))
    total = n_t + n_c
    chi2, p_val = stats.chisquare(f_obs=[n_t, n_c], f_exp=[total / 2.0, total / 2.0])

    city_results: list[dict[str, Any]] = []
    for city, g in user_df.groupby("city", sort=True):
        gc = g["experiment_group"].value_counts()
        ct = int(gc.get(TREATMENT_GROUP, 0))
        cc = int(gc.get(CONTROL_GROUP, 0))
        ctot = ct + cc
        cchi, cp = stats.chisquare(f_obs=[ct, cc], f_exp=[ctot / 2.0, ctot / 2.0])
        city_results.append(
            {
                "city": str(city),
                "free_delivery_n": ct,
                "control_n": cc,
                "free_delivery_share_pct": round(100.0 * ct / ctot, 4),
                "chi2_stat": round(float(cchi), 4),
                "p_value": round(float(cp), 6),
                "srm_detected": bool(cp < alpha),
            }
        )

    return {
        "expected_split": "50/50",
        "alpha": alpha,
        "free_delivery_n": n_t,
        "control_n": n_c,
        "total_assigned_users": total,
        "free_delivery_share_pct": round(100.0 * n_t / total, 4),
        "chi2_stat": round(float(chi2), 4),
        "p_value": round(float(p_val), 6),
        "srm_detected": bool(p_val < alpha),
        "by_city": city_results,
    }


def assess_pretreatment_balance(user_df: pd.DataFrame) -> dict[str, Any]:
    """Pre-treatment baseline balance assessment (2026-08-03 to 2026-09-27).

    NOTE: This compares historical pre-launch customer behaviour between the two
    assignment groups to check covariate balance; it is NOT a separate randomized
    experiment.
    """
    treat = user_df[user_df["experiment_group"] == TREATMENT_GROUP]
    ctrl = user_df[user_df["experiment_group"] == CONTROL_GROUP]

    metrics = [
        ("pre_orders", "Pre-treatment orders per user (8 wks)"),
        ("pre_converted", "Pre-treatment ordering rate (binary)"),
        ("pre_gmv", "Pre-treatment gross GMV per user (INR)"),
        ("pre_discount", "Pre-treatment discount per user (INR)"),
        ("pre_var_cm_official", "Pre-treatment variable CM per user (INR)"),
    ]
    rows: list[dict[str, Any]] = []
    for col, label in metrics:
        tv = treat[col].to_numpy(dtype=np.float64)
        cv = ctrl[col].to_numpy(dtype=np.float64)
        t_stat, t_p = stats.ttest_ind(tv, cv, equal_var=False)
        _, mw_p = stats.mannwhitneyu(tv, cv, alternative="two-sided")
        smd = standardized_mean_diff(tv, cv)
        rows.append(
            {
                "metric": col,
                "label": label,
                "free_delivery_mean": round(float(tv.mean()), 4),
                "control_mean": round(float(cv.mean()), 4),
                "diff": round(float(tv.mean() - cv.mean()), 4),
                "smd": round(smd, 4),
                "welch_t_stat": round(float(t_stat), 4),
                "welch_p_value": round(float(t_p), 6),
                "mann_whitney_p_value": round(float(mw_p), 6),
                "balanced_smd_lt_0_10": bool(abs(smd) < 0.10),
            }
        )

    # City composition balance (chi-square test of independence)
    contingency = pd.crosstab(user_df["city"], user_df["experiment_group"])
    city_chi2, city_p, city_dof, _ = stats.chi2_contingency(contingency)
    city_shares = []
    for city in sorted(user_df["city"].unique()):
        t_cnt = int(contingency.loc[city, TREATMENT_GROUP]) if TREATMENT_GROUP in contingency.columns else 0
        c_cnt = int(contingency.loc[city, CONTROL_GROUP]) if CONTROL_GROUP in contingency.columns else 0
        city_shares.append(
            {
                "city": str(city),
                "free_delivery_share_pct": round(100.0 * t_cnt / len(treat), 4),
                "control_share_pct": round(100.0 * c_cnt / len(ctrl), 4),
                "diff_pp": round(100.0 * (t_cnt / len(treat) - c_cnt / len(ctrl)), 4),
            }
        )

    return {
        "assessment_name": "Pre-treatment baseline balance assessment",
        "disclaimer": (
            "Compares historical pre-launch customer behaviour (2026-08-03 to 2026-09-27) "
            "between assigned groups. This is a balance diagnostic, NOT a separate randomized experiment."
        ),
        "metrics": rows,
        "city_balance": {
            "chi2_stat": round(float(city_chi2), 4),
            "dof": int(city_dof),
            "p_value": round(float(city_p), 6),
            "balanced_p_ge_0_05": bool(city_p >= 0.05),
            "city_shares": city_shares,
        },
        "all_metrics_balanced_smd_lt_0_10": all(r["balanced_smd_lt_0_10"] for r in rows),
    }


def _analyze_binary_metric(
    user_df: pd.DataFrame,
    col: str,
    label: str,
    alpha: float = DEFAULT_ALPHA,
) -> dict[str, Any]:
    """Wilson score CIs per arm + Newcombe CI for difference + two-proportion z-test."""
    t_series = user_df.loc[user_df["experiment_group"] == TREATMENT_GROUP, col]
    c_series = user_df.loc[user_df["experiment_group"] == CONTROL_GROUP, col]
    k_t, n_t = int(t_series.sum()), len(t_series)
    k_c, n_c = int(c_series.sum()), len(c_series)
    p_t = k_t / n_t
    p_c = k_c / n_c
    w_t_lo, w_t_hi = wilson_score_interval(k_t, n_t, alpha=alpha)
    w_c_lo, w_c_hi = wilson_score_interval(k_c, n_c, alpha=alpha)
    nc_lo, nc_hi = newcombe_diff_interval(k_t, n_t, k_c, n_c, alpha=alpha)
    z_stat, p_val = proportions_ztest([k_t, k_c], [n_t, n_c], alternative="two-sided")
    rel_lift = (100.0 * (p_t - p_c) / p_c) if p_c > 0 else None

    return {
        "metric": col,
        "label": label,
        "type": "binary_proportion",
        "free_delivery_n": n_t,
        "free_delivery_successes": k_t,
        "free_delivery_rate": round(p_t, 6),
        "free_delivery_wilson_ci_low": round(w_t_lo, 6),
        "free_delivery_wilson_ci_high": round(w_t_hi, 6),
        "control_n": n_c,
        "control_successes": k_c,
        "control_rate": round(p_c, 6),
        "control_wilson_ci_low": round(w_c_lo, 6),
        "control_wilson_ci_high": round(w_c_hi, 6),
        "abs_diff": round(p_t - p_c, 6),
        "newcombe_ci_low": round(nc_lo, 6),
        "newcombe_ci_high": round(nc_hi, 6),
        "rel_lift_pct": round(rel_lift, 4) if rel_lift is not None else None,
        "test_name": "two_proportion_z_test",
        "test_stat": round(float(z_stat), 4),
        "p_value": float(p_val),
    }


def _analyze_continuous_metric(
    user_df: pd.DataFrame,
    col: str,
    label: str,
    *,
    is_primary: bool = False,
    n_boot: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    n_perm: int = DEFAULT_PERMUTATION_RESAMPLES,
    seed: int = DEFAULT_SEED,
    alpha: float = DEFAULT_ALPHA,
) -> dict[str, Any]:
    """Welch t-test + Mann-Whitney U + stratified customer-level bootstrap CIs."""
    t_vals = user_df.loc[user_df["experiment_group"] == TREATMENT_GROUP, col].to_numpy(
        dtype=np.float64
    )
    c_vals = user_df.loc[user_df["experiment_group"] == CONTROL_GROUP, col].to_numpy(
        dtype=np.float64
    )
    t_mean = float(t_vals.mean())
    c_mean = float(c_vals.mean())
    abs_diff = t_mean - c_mean
    rel_lift = (100.0 * abs_diff / c_mean) if c_mean != 0.0 else None

    t_stat, welch_p = stats.ttest_ind(t_vals, c_vals, equal_var=False)
    # Welch-Satterthwaite degrees of freedom CI
    v_t = float(np.var(t_vals, ddof=1)) / len(t_vals)
    v_c = float(np.var(c_vals, ddof=1)) / len(c_vals)
    se = math.sqrt(v_t + v_c)
    df_w = ((v_t + v_c) ** 2) / (
        (v_t**2) / (len(t_vals) - 1) + (v_c**2) / (len(c_vals) - 1)
    )
    t_crit = float(stats.t.ppf(1.0 - alpha / 2.0, df_w))
    welch_lo, welch_hi = abs_diff - t_crit * se, abs_diff + t_crit * se

    _, mw_p = stats.mannwhitneyu(t_vals, c_vals, alternative="two-sided")
    boot = stratified_bootstrap_diff_and_lift(
        t_vals, c_vals, n_boot=n_boot, seed=seed, alpha=alpha
    )

    out: dict[str, Any] = {
        "metric": col,
        "label": label,
        "type": "continuous_itt",
        "is_primary": is_primary,
        "free_delivery_n": len(t_vals),
        "free_delivery_mean": round(t_mean, 6),
        "control_n": len(c_vals),
        "control_mean": round(c_mean, 6),
        "abs_diff": round(abs_diff, 6),
        "rel_lift_pct": round(rel_lift, 4) if rel_lift is not None else None,
        "welch_t_stat": round(float(t_stat), 4),
        "welch_ci_low": round(welch_lo, 6),
        "welch_ci_high": round(welch_hi, 6),
        "welch_p_value": float(welch_p),
        "mann_whitney_p_value": float(mw_p),
        "bootstrap_diff_ci_low": round(float(boot["diff_ci_low"]), 6),
        "bootstrap_diff_ci_high": round(float(boot["diff_ci_high"]), 6),
        "bootstrap_lift_pct_ci_low": (
            round(float(boot["lift_pct_ci_low"]), 4)
            if boot["lift_pct_ci_low"] is not None
            else None
        ),
        "bootstrap_lift_pct_ci_high": (
            round(float(boot["lift_pct_ci_high"]), 4)
            if boot["lift_pct_ci_high"] is not None
            else None
        ),
        "bootstrap_n_resamples": int(boot["n_boot"]),
        "bootstrap_seed": int(boot["seed"]),
        "p_value": float(welch_p),
    }

    if is_primary:
        perm = permutation_test_diff_means(t_vals, c_vals, n_perm=n_perm, seed=seed)
        out["permutation_p_value"] = float(perm["p_value"])
        out["permutation_extreme_count"] = int(perm["extreme_count"])
        out["permutation_min_possible_p_value"] = float(perm["min_possible_p_value"])
        out["permutation_p_value_method"] = str(perm["p_value_method"])
        out["permutation_n_resamples"] = int(perm["n_perm"])
        out["permutation_seed"] = int(perm["seed"])

    return out


def analyze_weekly_trends_and_novelty(
    user_df: pd.DataFrame,
    weekly_orders_df: pd.DataFrame,
    *,
    n_weeks: int = EXPERIMENT_WEEKS,
    n_boot: int = 2000,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """Construct exact 42,000 x 8 user-week panel and evaluate novelty vs stability.

    Per Correction #2:
    - Start with ALL assigned users in `user_df`.
    - Construct exactly one row per assigned user per week (zero-filled).
    - Compute weekly means using ALL assigned users in their respective groups.
    """
    base_users = user_df[["customer_id", "experiment_group"]].copy()
    weeks = pd.DataFrame({"exp_week": list(range(1, n_weeks + 1))})
    panel = base_users.assign(_k=1).merge(weeks.assign(_k=1), on="_k", how="inner").drop(columns=["_k"])

    panel = panel.merge(
        weekly_orders_df[["customer_id", "exp_week", "night_orders", "night_gmv", "night_var_cm_official"]],
        on=["customer_id", "exp_week"],
        how="left",
    )
    panel["night_orders"] = panel["night_orders"].fillna(0).astype("int64")
    panel["night_converted"] = (panel["night_orders"] >= 1).astype("int64")
    panel["night_gmv"] = panel["night_gmv"].fillna(0.0).astype("float64")
    panel["night_var_cm_official"] = panel["night_var_cm_official"].fillna(0.0).astype("float64")

    expected_panel_rows = len(user_df) * n_weeks
    if len(panel) != expected_panel_rows:
        raise ValueError(
            f"Weekly panel row mismatch: got {len(panel)}, expected {expected_panel_rows}."
        )

    # Build (n_customers, n_weeks) matrices so the bootstrap resamples CUSTOMERS once
    # per replicate and retains ALL weekly observations for every selected customer.
    piv_orders = panel.pivot(index="customer_id", columns="exp_week", values="night_orders")
    cust_groups = (
        user_df.set_index("customer_id")
        .loc[piv_orders.index, "experiment_group"]
        .to_numpy()
    )
    treat_mat = piv_orders.to_numpy(dtype=np.float64)[cust_groups == TREATMENT_GROUP]
    ctrl_mat = piv_orders.to_numpy(dtype=np.float64)[cust_groups == CONTROL_GROUP]
    panel_boot = bootstrap_weekly_panel_by_customer(
        treat_mat, ctrl_mat, n_boot=n_boot, seed=seed
    )

    # Weekly summaries strictly using ALL assigned users per group
    weekly_rows: list[dict[str, Any]] = []
    for wk in range(1, n_weeks + 1):
        wdf = panel[panel["exp_week"] == wk]
        wt = wdf[wdf["experiment_group"] == TREATMENT_GROUP]
        wc = wdf[wdf["experiment_group"] == CONTROL_GROUP]

        t_ord = wt["night_orders"].to_numpy(dtype=np.float64)
        c_ord = wc["night_orders"].to_numpy(dtype=np.float64)
        _, p_ord = stats.ttest_ind(t_ord, c_ord, equal_var=False)

        kt, nt = int(wt["night_converted"].sum()), len(wt)
        kc, nc = int(wc["night_converted"].sum()), len(wc)
        nc_lo, nc_hi = newcombe_diff_interval(kt, nt, kc, nc)

        diff = float(t_ord.mean() - c_ord.mean())
        lift = 100.0 * diff / float(c_ord.mean()) if c_ord.mean() > 0 else None

        weekly_rows.append(
            {
                "exp_week": int(wk),
                "free_delivery_n": int(nt),
                "control_n": int(nc),
                "free_delivery_orders_per_user": round(float(t_ord.mean()), 6),
                "control_orders_per_user": round(float(c_ord.mean()), 6),
                "abs_diff_orders_per_user": round(diff, 6),
                "lift_pct": round(lift, 4) if lift is not None else None,
                "boot_diff_ci_low": round(float(panel_boot["diff_ci_low"][wk - 1]), 6),
                "boot_diff_ci_high": round(float(panel_boot["diff_ci_high"][wk - 1]), 6),
                "boot_diff_se": round(float(panel_boot["diff_se"][wk - 1]), 6),
                "welch_p_value": round(float(p_ord), 6),
                "free_delivery_conv_rate": round(kt / nt, 6),
                "control_conv_rate": round(kc / nc, 6),
                "conv_diff_newcombe_ci_low": round(nc_lo, 6),
                "conv_diff_newcombe_ci_high": round(nc_hi, 6),
                "free_delivery_var_cm_per_user": round(float(wt["night_var_cm_official"].mean()), 4),
                "control_var_cm_per_user": round(float(wc["night_var_cm_official"].mean()), 4),
            }
        )

    # Novelty diagnostics: Early (W1-W4) vs Late (W5-W8) using customer-level change
    early_end = max(1, n_weeks // 2)
    early_late = (
        panel.assign(half=np.where(panel["exp_week"] <= early_end, "early", "late"))
        .groupby(["customer_id", "experiment_group", "half"], as_index=False)["night_orders"]
        .mean()
        .pivot(index=["customer_id", "experiment_group"], columns="half", values="night_orders")
        .reset_index()
    )
    early_late["delta_late_minus_early"] = early_late["late"] - early_late["early"]
    t_delta = early_late.loc[
        early_late["experiment_group"] == TREATMENT_GROUP, "delta_late_minus_early"
    ].to_numpy(dtype=np.float64)
    c_delta = early_late.loc[
        early_late["experiment_group"] == CONTROL_GROUP, "delta_late_minus_early"
    ].to_numpy(dtype=np.float64)
    nov_t_stat, nov_p = stats.ttest_ind(t_delta, c_delta, equal_var=False)

    # Linear week x treatment interaction OLS with customer-clustered SEs
    panel["is_treat"] = (panel["experiment_group"] == TREATMENT_GROUP).astype(np.float64)
    panel["week_c"] = panel["exp_week"].astype(np.float64) - 1.0  # 0..7
    panel["treat_x_week"] = panel["is_treat"] * panel["week_c"]
    X = sm.add_constant(panel[["is_treat", "week_c", "treat_x_week"]])
    ols_model = sm.OLS(panel["night_orders"].astype(np.float64), X).fit(
        cov_type="cluster", cov_kwds={"groups": panel["customer_id"]}
    )
    slope = float(ols_model.params["treat_x_week"])
    slope_p = float(ols_model.pvalues["treat_x_week"])
    slope_se = float(ols_model.bse["treat_x_week"])

    early_effect = float(
        early_late.loc[early_late["experiment_group"] == TREATMENT_GROUP, "early"].mean()
        - early_late.loc[early_late["experiment_group"] == CONTROL_GROUP, "early"].mean()
    )
    late_effect = float(
        early_late.loc[early_late["experiment_group"] == TREATMENT_GROUP, "late"].mean()
        - early_late.loc[early_late["experiment_group"] == CONTROL_GROUP, "late"].mean()
    )

    return {
        "panel_rows": int(len(panel)),
        "expected_panel_rows": int(expected_panel_rows),
        "bootstrap_resampling_unit": panel_boot["resampling_unit"],
        "bootstrap_n_resamples": panel_boot["n_boot"],
        "bootstrap_seed": panel_boot["seed"],
        "weekly_metrics": weekly_rows,
        "novelty_diagnostics": {
            "early_weeks": f"1-{early_end}",
            "late_weeks": f"{early_end + 1}-{n_weeks}",
            "early_avg_diff_orders_per_user_per_week": round(early_effect, 6),
            "late_avg_diff_orders_per_user_per_week": round(late_effect, 6),
            "late_minus_early_diff_in_effect": round(float(t_delta.mean() - c_delta.mean()), 6),
            "late_minus_early_cluster_boot_ci_low": round(
                panel_boot["late_minus_early_diff_ci_low"], 6
            ),
            "late_minus_early_cluster_boot_ci_high": round(
                panel_boot["late_minus_early_diff_ci_high"], 6
            ),
            "late_minus_early_cluster_boot_se": round(
                panel_boot["late_minus_early_diff_se"], 6
            ),
            "late_minus_early_welch_t": round(float(nov_t_stat), 4),
            "late_minus_early_p_value": round(float(nov_p), 6),
            "linear_treat_x_week_slope": round(slope, 6),
            "linear_treat_x_week_cluster_se": round(slope_se, 6),
            "linear_treat_x_week_p_value": round(slope_p, 6),
            "interpretation": (
                "No statistically significant novelty decay detected."
                if slope_p >= 0.05
                else (
                    "Statistically significant downward trend in treatment effect (consistent with novelty decay)."
                    if slope < 0
                    else "Statistically significant upward trend in treatment effect (consistent with growing adoption/habit)."
                )
            ),
        },
    }


def analyze_experiment_from_frames(
    user_df: pd.DataFrame,
    weekly_orders_df: pd.DataFrame,
    order_level_night_df: pd.DataFrame | None = None,
    *,
    n_boot: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    n_perm: int = DEFAULT_PERMUTATION_RESAMPLES,
    n_weeks: int = EXPERIMENT_WEEKS,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """Run complete ITT experiment analysis on in-memory DataFrames."""
    if len(user_df) != user_df["customer_id"].nunique():
        raise ValueError("user_df must have exactly one row per customer_id.")

    srm = check_srm(user_df)
    baseline = assess_pretreatment_balance(user_df)

    primary = _analyze_continuous_metric(
        user_df,
        "post_night_orders",
        "Night orders per assigned user (Q12 primary)",
        is_primary=True,
        n_boot=n_boot,
        n_perm=n_perm,
        seed=seed,
    )

    secondary_binary = [
        _analyze_binary_metric(user_df, "post_night_converted", "Night conversion (>=1 night order)"),
        _analyze_binary_metric(user_df, "post_total_converted", "Overall conversion (>=1 order)"),
    ]
    secondary_continuous = [
        _analyze_continuous_metric(
            user_df, "post_day_orders", "Day orders per assigned user (cannibalisation check)",
            n_boot=n_boot, seed=seed + 101,
        ),
        _analyze_continuous_metric(
            user_df, "post_total_orders", "Total orders per assigned user (night + day)",
            n_boot=n_boot, seed=seed + 102,
        ),
        _analyze_continuous_metric(
            user_df, "post_night_gmv", "Night gross GMV per assigned user (INR)",
            n_boot=n_boot, seed=seed + 103,
        ),
        _analyze_continuous_metric(
            user_df, "post_total_gmv", "Total gross GMV per assigned user (INR)",
            n_boot=n_boot, seed=seed + 104,
        ),
        _analyze_continuous_metric(
            user_df, "post_night_var_cm_official", "Night variable CM per assigned user — official (INR)",
            n_boot=n_boot, seed=seed + 105,
        ),
        _analyze_continuous_metric(
            user_df, "post_night_var_cm_refund_adj", "Night variable CM per assigned user — refund-adjusted (INR)",
            n_boot=n_boot, seed=seed + 106,
        ),
        _analyze_continuous_metric(
            user_df, "post_total_var_cm_official", "Total variable CM per assigned user — official (INR)",
            n_boot=n_boot, seed=seed + 107,
        ),
    ]

    # Holm-Bonferroni multiplicity correction strictly across secondary endpoints
    secondary_all = secondary_binary + secondary_continuous
    raw_ps = [m["p_value"] for m in secondary_all]
    _, holm_ps, _, _ = multipletests(raw_ps, alpha=DEFAULT_ALPHA, method="holm")
    for m, hp in zip(secondary_all, holm_ps):
        m["holm_adjusted_p_value"] = float(hp)
        m["significant_holm_0_05"] = bool(hp < DEFAULT_ALPHA)

    # Caveated fully-loaded CM per assigned user (fixed-cost allocation sensitivity)
    fully_loaded_cm = _analyze_continuous_metric(
        user_df,
        "post_night_full_cm_official",
        "Night fully-loaded CM per assigned user (caveat: fixed-cost allocation sensitive)",
        n_boot=n_boot,
        seed=seed + 199,
    )

    # City-level heterogeneity on primary Q12 metric
    city_heterogeneity: list[dict[str, Any]] = []
    for city, cdf in user_df.groupby("city", sort=True):
        cm = _analyze_continuous_metric(
            cdf,
            "post_night_orders",
            f"Night orders/user — {city}",
            is_primary=False,
            n_boot=min(2000, n_boot),
            seed=seed + 200 + len(city_heterogeneity),
        )
        cm["city"] = str(city)
        city_heterogeneity.append(cm)

    # Conditional AOV analysis (user-level cluster bootstrap — NOT order-level independent!)
    conditional_aov = {
        "night_aov": analyze_conditional_aov_cluster_bootstrap(
            user_df,
            gmv_col="post_night_gmv",
            orders_col="post_night_orders",
            label="Night AOV (gross GMV / delivered night order) — conditional on ordering",
            n_boot=n_boot,
            seed=seed + 401,
        ),
        "overall_aov": analyze_conditional_aov_cluster_bootstrap(
            user_df,
            gmv_col="post_total_gmv",
            orders_col="post_total_orders",
            label="Overall AOV (gross GMV / delivered order, night+day) — conditional on ordering",
            n_boot=n_boot,
            seed=seed + 402,
        ),
    }

    # Order-level diagnostic (conditional on ordering — NOT pure causal ITT!)
    order_diagnostics: dict[str, Any] = {}
    if order_level_night_df is not None and not order_level_night_df.empty:
        for grp in (TREATMENT_GROUP, CONTROL_GROUP):
            sub = order_level_night_df[order_level_night_df["experiment_group"] == grp]
            order_diagnostics[grp] = {
                "delivered_night_orders": int(len(sub)),
                "aov_gross_gmv_inr": round(float(sub["gmv"].mean()), 2),
                "avg_discount_inr": round(float(sub["discount"].mean()), 2),
                "avg_delivery_fee_inr": round(float(sub["delivery_fee"].mean()), 2),
                "promo_night15_share_pct": round(
                    100.0 * float((sub["promo_code"] == "NIGHT15").mean()), 4
                ),
            }
        order_diagnostics["caveat"] = (
            "Order-level metrics are conditional on placing a night order and may reflect "
            "selection effects; do not interpret as pure causal ITT estimates."
        )

    primary_inference_doc = {
        "primary_endpoint": "post_night_orders (night orders per assigned user, Q12)",
        "primary_test": "Welch's two-sided t-test on customer-level means + stratified customer-level bootstrap 95% CIs (diff and % lift)",
        "robustness_tests": {
            "welch_t_test": "Compares mean night orders/user across arms allowing unequal variances; well-calibrated at n=42,000 via the Central Limit Theorem even with skew and zero-inflation.",
            "customer_level_permutation_test": "Exact finite-sample, distribution-free randomisation test of the sharp null hypothesis (identical distributions) by shuffling customer-level group labels.",
            "mann_whitney_u_test": "Rank-based nonparametric test sensitive to stochastic dominance / distributional shifts rather than solely mean differences, especially under heavy mass at 0 orders.",
        },
        "permutation_config": {
            "n_perm": int(primary["permutation_n_resamples"]),
            "seed": int(primary["permutation_seed"]),
            "p_value_method": str(primary["permutation_p_value_method"]),
            "min_possible_p_value": float(primary["permutation_min_possible_p_value"]),
        },
    }

    weekly = analyze_weekly_trends_and_novelty(
        user_df, weekly_orders_df, n_weeks=n_weeks, n_boot=min(2000, n_boot), seed=seed + 300
    )

    return {
        "operating_window": {"start_date": OPERATING_START_DATE, "end_date": OPERATING_END_DATE},
        "srm_check": srm,
        "pretreatment_baseline_balance": baseline,
        "primary_inference_documentation": primary_inference_doc,
        "primary_metric": primary,
        "secondary_metrics": secondary_all,
        "conditional_aov_analysis": conditional_aov,
        "fully_loaded_cm_sensitivity": {
            **fully_loaded_cm,
            "caveat": (
                "Fixed store-night cost (INR 2,300/shift) is invariant to individual user assignment. "
                "Allocating it per order shifts more fixed overhead onto the higher-volume treatment arm; "
                "use variable CM per assigned user as the primary economic experiment metric."
            ),
        },
        "city_heterogeneity": city_heterogeneity,
        "order_level_diagnostics": order_diagnostics,
        "weekly_trends_and_novelty": weekly,
    }


def run_experiment_analysis(
    db_path: Path = DUCKDB_PATH,
    *,
    n_boot: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    n_perm: int = DEFAULT_PERMUTATION_RESAMPLES,
    seed: int = DEFAULT_SEED,
) -> dict[str, Any]:
    """Load ITT tables read-only from DuckDB and execute full experiment analysis."""
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        user_df = con.execute(resolve_sql_text("exp_user_level_table.sql")).fetchdf()
        weekly_orders_df = con.execute(
            f"""
            SELECT
                o.customer_id,
                CAST(FLOOR(DATE_DIFF('day', DATE '{OPERATING_START_DATE}', o.order_date_ist) / 7) + 1 AS INT) AS exp_week,
                COUNT(*) AS night_orders,
                SUM(o.gmv) AS night_gmv,
                SUM(
                    cs.gross_margin_on_goods * (o.gmv - o.discount)
                    + o.delivery_fee
                    - cr.rider_cost_per_order
                    - cs.packaging_cost_per_order
                ) AS night_var_cm_official
            FROM v_orders_post_launch_night_delivered o
            INNER JOIN cost_rider_by_hour cr
                ON o.ist_hour = cr.hour
            CROSS JOIN cost_sheet cs
            GROUP BY o.customer_id, exp_week
            """
        ).fetchdf()
        order_level_night_df = con.execute(
            """
            SELECT
                o.order_id,
                ea.experiment_group,
                o.gmv,
                o.discount,
                o.delivery_fee,
                o.promo_code
            FROM v_orders_post_launch_night_delivered o
            INNER JOIN experiment_assignment_clean ea
                ON o.customer_id = ea.customer_id
            """
        ).fetchdf()
    finally:
        con.close()

    return analyze_experiment_from_frames(
        user_df=user_df,
        weekly_orders_df=weekly_orders_df,
        order_level_night_df=order_level_night_df,
        n_boot=n_boot,
        n_perm=n_perm,
        n_weeks=EXPERIMENT_WEEKS,
        seed=seed,
    )


def export_experiment_report(
    report: dict[str, Any],
    output_dir: Path = REPORTS_DIR,
) -> Path:
    """Export JSON experiment report (aggregate statistics only — zero PII)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / "experiment_report.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return out_path
