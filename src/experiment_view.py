"""Validated aggregate projection of the offline Phase 2 experiment for both dashboards."""
from datetime import date
from hashlib import sha256
import json
from typing import Annotated, Literal

import duckdb
from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from src.config import DUCKDB_PATH, OPERATING_END_DATE, OPERATING_START_DATE, PROJECT_ROOT

RELEASE_REPORT = PROJECT_ROOT / "reports" / "experiment_report.json"
REPORT = RELEASE_REPORT
RELEASE_SHA256 = "c564959589e79a2c86f71d688e95b73d30520609eefaec48ac35cc84af2e11e1"
Probability = Annotated[float, Field(ge=0, le=1)]


class Aggregate(BaseModel):
    # Whitelist public fields even if a later export includes extra diagnostics.
    model_config = ConfigDict(allow_inf_nan=False, extra="ignore")


class Assignment(Aggregate):
    free_delivery_n: PositiveInt
    control_n: PositiveInt
    free_delivery_share_pct: float
    p_value: Probability
    srm_detected: bool


class CityAssignment(Assignment):
    city: str


class Split(Assignment):
    expected_split: str
    alpha: Probability
    total_assigned_users: PositiveInt
    by_city: list[CityAssignment]


class Baseline(Aggregate):
    metric: str
    label: str
    free_delivery_mean: float
    control_mean: float
    smd: float
    welch_p_value: Probability


class Tenure(Aggregate):
    free_delivery_days: float
    control_days: float


class Effect(Aggregate):
    scope: Literal["Night", "Overall"]
    metric: Literal["Orders / user", "Conversion", "Conditional AOV", "Variable CM / user"]
    treatment: float
    control: float
    difference: float
    lift_pct: float | None
    low: float
    high: float
    p_value: Probability
    holm_p: Probability | None


class ExperimentWeek(Aggregate):
    exp_week: PositiveInt
    free_delivery_orders_per_user: float
    control_orders_per_user: float
    abs_diff_orders_per_user: float
    boot_diff_ci_low: float
    boot_diff_ci_high: float
    lift_pct: float | None


class Novelty(Aggregate):
    early_avg_diff_orders_per_user_per_week: float
    late_avg_diff_orders_per_user_per_week: float
    late_minus_early_diff_in_effect: float
    late_minus_early_cluster_boot_ci_low: float
    late_minus_early_cluster_boot_ci_high: float
    late_minus_early_p_value: Probability
    linear_treat_x_week_slope: float
    linear_treat_x_week_p_value: Probability


class Panel(Aggregate):
    panel_rows: PositiveInt
    bootstrap_n_resamples: PositiveInt
    bootstrap_seed: int
    weekly_metrics: list[ExperimentWeek]
    novelty_diagnostics: Novelty


class Experiment(Aggregate):
    report_sha256: str
    start_date: date
    end_date: date
    split: Split
    baseline: list[Baseline]
    city_mix_p: Probability
    tenure: Tenure | None
    treatment_orders: int
    control_orders: int
    effects: list[Effect]
    lift_low: float
    lift_high: float
    bootstrap_n_resamples: PositiveInt
    bootstrap_seed: int
    permutation_n_resamples: PositiveInt
    permutation_p_value: Probability
    panel: Panel


def _tenure(split: Split) -> Tenure | None:
    """Optional descriptive covariate absent from the offline report."""
    try:
        with duckdb.connect(str(DUCKDB_PATH), read_only=True) as db:
            rows = db.execute("""
                SELECT experiment_group, count(signup_date), avg(assigned_at - signup_date)
                FROM experiment_assignment_clean JOIN customers_clean USING (customer_id)
                WHERE assigned_at = ?::DATE
                GROUP BY experiment_group
            """, [OPERATING_START_DATE]).fetchall()
    except duckdb.Error:
        return None
    if {group: n for group, n, _ in rows} != {
        "free_delivery": split.free_delivery_n, "control": split.control_n
    }:
        return None
    return Tenure(**{group + "_days": days for group, _, days in rows})


def _check_counts(row: dict, split: Split) -> None:
    if (row["free_delivery_n"], row["control_n"]) != (split.free_delivery_n, split.control_n):
        raise ValueError("Inconsistent assignment counts")


def _effects(report: dict, split: Split) -> list[Effect]:
    secondary = {row["metric"]: row for row in report["secondary_metrics"]}
    results = []
    for scope, prefix in [("Night", "post_night"), ("Overall", "post_total")]:
        orders = report["primary_metric"] if scope == "Night" else secondary["post_total_orders"]
        converted = secondary[prefix + "_converted"]
        cm = secondary[prefix + "_var_cm_official"]
        aov = report["conditional_aov_analysis"][scope.lower() + "_aov"]
        for arm in ("free_delivery", "control"):
            n = getattr(split, arm + "_n")
            if (aov[arm + "_ordering_customers"] != converted[arm + "_successes"]
                    or round(aov[arm + "_orders"] / n, 6) != orders[arm + "_mean"]
                    or round(converted[arm + "_successes"] / n, 6) != converted[arm + "_rate"]):
                raise ValueError("Inconsistent ITT denominators")
        for metric, row in [("Orders / user", orders), ("Conversion", converted),
                            ("Variable CM / user", cm)]:
            _check_counts(row, split)
            binary = metric == "Conversion"
            value = "_rate" if binary else "_mean"
            ci = "newcombe_ci_" if binary else "bootstrap_diff_ci_"
            results.append(Effect(
                scope=scope, metric=metric, treatment=row["free_delivery" + value],
                control=row["control" + value], difference=row["abs_diff"],
                lift_pct=row["rel_lift_pct"], low=row[ci + "low"], high=row[ci + "high"],
                p_value=row["p_value"], holm_p=None if row is report["primary_metric"]
                else row["holm_adjusted_p_value"],
            ))
        results.append(Effect(
            scope=scope, metric="Conditional AOV", treatment=aov["free_delivery_aov_inr"],
            control=aov["control_aov_inr"], difference=aov["abs_diff_inr"],
            lift_pct=aov["rel_diff_pct"], low=aov["bootstrap_diff_ci_low_inr"],
            high=aov["bootstrap_diff_ci_high_inr"],
            p_value=aov["p_value_cluster_bootstrap_wald"], holm_p=None,
        ))
    return results


class ReportUnavailable(Exception):
    """Safe to display to either dashboard."""


def load_experiment(*, include_tenure: bool = True) -> Experiment:
    """Read a single small export. Never run the resampling engine on the serving path."""
    try:
        raw = REPORT.read_bytes()
        if REPORT == RELEASE_REPORT and sha256(raw.replace(b"\r\n", b"\n")).hexdigest() != RELEASE_SHA256:
            raise ValueError("Unrecognized experiment release")
        report = json.loads(raw)
        split = Split.model_validate(report["srm_check"])
        baseline = report["pretreatment_baseline_balance"]
        primary = report["primary_metric"]
        weekly = report["weekly_trends_and_novelty"]
        panel = Panel.model_validate(weekly)
        night = report["conditional_aov_analysis"]["night_aov"]
        if (report["operating_window"] != {"start_date": OPERATING_START_DATE, "end_date": OPERATING_END_DATE}
                or primary["metric"] != "post_night_orders"
                or split.free_delivery_n + split.control_n != split.total_assigned_users
                or sum(c.free_delivery_n for c in split.by_city) != split.free_delivery_n
                or sum(c.control_n for c in split.by_city) != split.control_n
                or panel.panel_rows != 8 * split.total_assigned_users
                or not weekly["bootstrap_resampling_unit"].startswith("customer_id")
                or [w.exp_week for w in panel.weekly_metrics] != list(range(1, 9))
                or {m["metric"] for m in baseline["metrics"]} != {
                    "pre_orders", "pre_converted", "pre_gmv", "pre_discount", "pre_var_cm_official"
                }):
            raise ValueError("Incomplete experiment")
        for week in weekly["weekly_metrics"]:
            _check_counts(week, split)
        return Experiment(
            report_sha256=sha256(raw).hexdigest(), **report["operating_window"],
            split=split, baseline=baseline["metrics"], city_mix_p=baseline["city_balance"]["p_value"],
            tenure=_tenure(split) if include_tenure else None, treatment_orders=night["free_delivery_orders"],
            control_orders=night["control_orders"], effects=_effects(report, split),
            lift_low=primary["bootstrap_lift_pct_ci_low"], lift_high=primary["bootstrap_lift_pct_ci_high"],
            bootstrap_n_resamples=primary["bootstrap_n_resamples"], bootstrap_seed=primary["bootstrap_seed"],
            permutation_n_resamples=primary["permutation_n_resamples"],
            permutation_p_value=primary["permutation_p_value"], panel=panel,
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        raise ReportUnavailable("Experiment report unavailable. Restore or regenerate the Phase 2 report.") from exc
