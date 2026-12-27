"""Public experiment projection, authoritative report parity and graceful degradation."""
from hashlib import sha256
import json

import pytest

from src import experiment_view as view
from src.analytics_sql import run_query_file
from tests.test_phase3b_api import request
from tests.test_dashboard_app import _open_app, _html


def test_experiment_itt_and_provenance():
    raw = view.REPORT.read_bytes()
    source = json.loads(raw)
    result = request("experiment")
    assert result.status_code == 200
    data = result.json()
    assert data["report_sha256"] == sha256(raw).hexdigest()
    q12 = run_query_file("q12_experiment_night_orders_per_user.sql").iloc[0]
    primary = data["effects"][0]
    for arm, key in [("free_delivery", "treatment"), ("control", "control")]:
        assert data["split"][arm + "_n"] == q12[arm + "_assigned_users"]
        assert data[key + "_orders"] == q12[arm + "_night_orders"]
        assert primary[key] == q12[arm + "_orders_per_user"]
    assert primary["difference"] == q12.abs_diff_orders_per_user
    assert primary["lift_pct"] == q12.lift_pct
    assert data["split"]["p_value"] == source["srm_check"]["p_value"]
    assert data["tenure"]["control_days"] > 0
    for actual, row in zip(data["baseline"], source["pretreatment_baseline_balance"]["metrics"], strict=True):
        assert actual == {k: row[k] for k in actual}
    assert "customer_id" not in result.text
    assert "signup_date" not in result.text
    assert "fully_loaded" not in result.text
    assert request("experiment", {"test": 1}).status_code == 405


def test_all_effects_use_reported_inference():
    source = json.loads(view.REPORT.read_bytes())
    effects = request("experiment").json()["effects"]
    assert len(effects) == 8
    metrics = {r["metric"]: r for r in [source["primary_metric"], *source["secondary_metrics"]]}
    for r in effects:
        prefix = "post_night" if r["scope"] == "Night" else "post_total"
        if r["metric"] == "Conditional AOV":
            aov = source["conditional_aov_analysis"][r["scope"].lower() + "_aov"]
            assert [r[k] for k in ("treatment", "control", "difference", "lift_pct", "low", "high", "p_value")] == [
                aov[k] for k in ("free_delivery_aov_inr", "control_aov_inr", "abs_diff_inr", "rel_diff_pct",
                                 "bootstrap_diff_ci_low_inr", "bootstrap_diff_ci_high_inr", "p_value_cluster_bootstrap_wald")]
            assert r["holm_p"] is None
            continue
        suffix = {"Conversion": "_converted", "Orders / user": "_orders", "Variable CM / user": "_var_cm_official"}
        m = metrics[prefix + suffix[r["metric"]]]
        binary = r["metric"] == "Conversion"
        field = "_rate" if binary else "_mean"
        interval = "newcombe_ci_" if binary else "bootstrap_diff_ci_"
        assert [r[k] for k in ("treatment", "control", "difference", "lift_pct", "low", "high", "p_value")] == [
            m[k] for k in ("free_delivery" + field, "control" + field, "abs_diff", "rel_lift_pct",
                           interval + "low", interval + "high", "p_value")]
        assert r["holm_p"] == m.get("holm_adjusted_p_value")


def test_weekly_customer_panel():
    source = json.loads(view.REPORT.read_bytes())["weekly_trends_and_novelty"]
    panel = request("experiment/weekly").json()
    assert panel == request("experiment").json()["panel"]
    assert panel["panel_rows"] == source["panel_rows"]
    assert panel["bootstrap_seed"] == source["bootstrap_seed"]
    for actual, row in zip(panel["weekly_metrics"], source["weekly_metrics"], strict=True):
        assert actual == {k: row[k] for k in actual}
    for k, value in panel["novelty_diagnostics"].items():
        assert value == source["novelty_diagnostics"][k]


@pytest.mark.parametrize("issue", ["missing", "invalid", "short", "denominator", "resampling"])
def test_report_unavailable(monkeypatch, tmp_path, issue):
    report = json.loads(view.REPORT.read_bytes())
    path = tmp_path / "snapshot.json"
    monkeypatch.setattr(view, "REPORT", path)
    weekly = report["weekly_trends_and_novelty"]
    if issue == "short":
        weekly["weekly_metrics"].pop()
    if issue == "denominator":
        report["primary_metric"]["free_delivery_n"] -= 1
    if issue == "resampling":
        weekly["bootstrap_resampling_unit"] = "customer-week"
    if issue != "missing":
        path.write_text("{" if issue == "invalid" else json.dumps(report))
    result = request("experiment")
    assert result.status_code == 503
    assert "unavailable" in result.json()["detail"]
    assert str(tmp_path) not in result.text


def test_optional_tenure_and_private_fields(monkeypatch, tmp_path):
    report = json.loads(view.REPORT.read_bytes())
    report["srm_check"]["by_city"][0]["customer_id"] = "PRIVATE"
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(report))
    monkeypatch.setattr(view, "REPORT", path)
    monkeypatch.setattr(view, "DUCKDB_PATH", tmp_path / "absent.duckdb")
    result = request("experiment")
    assert result.status_code == 200 and result.json()["tenure"] is None
    assert "PRIVATE" not in result.text


def test_streamlit_experiment():
    app = _open_app().switch_page("experiment_lab.py").run()
    html = _html(app)
    assert "Experiment Lab" in html and "Randomization audit" in html
    assert str(view.load_experiment().effects[0].difference) in html
    assert len(app.get("plotly_chart")) == 1
