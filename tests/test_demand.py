"""Cohort denominators, paired inference and time-ordered forecast audit."""
from datetime import date, timedelta

import duckdb
import numpy as np
import pytest

from src import demand as d
from src.demand_view import load_demand
from tests.test_phase3b_api import request


def test_cohorts_include_inactive_customers_and_paired_changes():
    with duckdb.connect() as db:
        db.execute("""
            CREATE TABLE customers_clean AS SELECT range AS customer_id FROM range(1, 5);
            CREATE TABLE orders(customer_id INTEGER, order_date_ist DATE, is_night BOOLEAN, delivered BOOLEAN);
            INSERT INTO orders VALUES
            (1, '2026-09-28', true, true), (1, '2026-11-22', true, true),
            (1, '2026-08-03', false, true), (1, '2026-11-22', false, true),
            (2, '2026-11-22', true, true), (3, '2026-09-27', true, true),
            (3, '2026-10-02', true, false), (3, '2026-09-27', false, true),
            (3, '2026-11-23', true, true);
            CREATE VIEW v_orders_delivered AS
            SELECT *, order_date_ist >= DATE '2026-09-28' AS is_post_launch FROM orders WHERE delivered;
        """)
        b = d.behaviour(db)
    assert b.night.customers == b.other.customers == 2
    assert b.night.zero_post == 1 and b.other.zero_post == 2
    assert b.night.pre.value == b.night.post.value == .5
    assert b.night.change.low == b.night.change.high == 0  # paired, identical before/after
    assert b.other.change_pct == -100 and b.post_gap_pct is None
    assert b.did.value == .5


def test_offline_report_and_customer_reconciliation():
    snapshot = load_demand()
    assert d.build() == snapshot
    b = snapshot.behaviour
    assert b.post_start - b.pre_start == b.end - b.post_start + timedelta(days=1) == timedelta(days=56)
    assert (b.night.customers, b.other.customers) == (8968, 33032)
    for key, count in [("pre", 143255), ("post", 144383)]:
        assert sum(getattr(c, key).value * c.customers for c in (b.night, b.other)) == pytest.approx(count)
    assert b.did.value == pytest.approx(b.night.change.value - b.other.change.value)
    assert b.did.low < 0 < b.did.high
    assert b.post_gap_pct == pytest.approx(100*b.post_gap.value/b.other.post.value)


def test_cutoffs_are_historical_and_weekdays_align():
    x = np.arange(8*7*4, dtype=float).reshape(8, 7, 4)
    actual, result = d.backtest(x)
    for stop in range(3, 8):
        changed = x.copy()
        changed[stop:] += 10000
        _, after = d.backtest(changed)
        end = sum(min(4, 8-t) for t in range(3, stop+1))
        for m in d.MODELS:
            np.testing.assert_array_equal(result[m][:end], after[m][:end])
    np.testing.assert_array_equal(actual[:4], x[3:7])
    np.testing.assert_array_equal(result[d.MODELS[0]][3], x[2])
    np.testing.assert_allclose(result[d.MODELS[1]][3], x[:3].mean(0))
    assert len(actual) == 14


def test_model_selection_and_pooled_metrics():
    actual = np.array([[2., 8.], [0., 10.]])
    predicted = np.array([[1., 9.], [1., 11.]])
    score = d.score(d.MODELS[0], actual, predicted)
    assert (score.mae, score.wape_pct, score.weekly_mae, score.weekly_wape_pct) == (1, 20, 1, 10)
    f = load_demand().forecast
    assert len(f.cutoffs) == 5 and f.scored_days == 98
    best = min(f.series[0].scores, key=lambda s: s.wape_pct)
    assert f.selected == best.model == d.MODELS[2]
    assert best.mae == pytest.approx(20.88, abs=.005)


def test_calendar_intervals_and_bottom_up_reconciliation():
    f = load_demand().forecast
    assert f.dates == [date(2026, 11, 23) + timedelta(days=i) for i in range(28)]
    assert f.observed_weeks[-1] + timedelta(days=6) == date(2026, 11, 22)
    network, *cities = f.series
    assert sum(network.history) == 29343
    assert {c.name for c in cities} == set(d.CITIES)
    for attr in ("daily", "history"):
        np.testing.assert_array_equal(getattr(network, attr), np.sum([getattr(c, attr) for c in cities], axis=0))
    for s in f.series:
        assert s.total.orders == sum(s.daily)
        assert min(s.daily) >= 0
        for i, week in enumerate(s.weeks):
            assert week.orders == sum(s.daily[i*7:i*7+7])
        for p in [*s.weeks, s.total]:
            assert 0 <= p.low < p.orders < p.high


@pytest.mark.parametrize("part", ["behaviour", "forecast"])
def test_public_demand_snapshot_only(part, monkeypatch):
    monkeypatch.setattr(duckdb, "connect", lambda *a, **k: pytest.fail("Unexpected DB read"))
    response = request("demand/" + part)
    assert response.status_code == 200
    assert response.json() == getattr(load_demand(), part).model_dump(mode="json")
    assert "customer_id" not in response.text
