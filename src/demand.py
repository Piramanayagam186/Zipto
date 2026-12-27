"""Build the two public bonus analyses offline with python -m src.demand."""
from datetime import date, timedelta
from math import ceil, floor, hypot, sqrt
from statistics import NormalDist

import duckdb
import numpy as np
from scipy.stats import t

from src.config import (CANONICAL_CITIES, DUCKDB_PATH, EXPECTED_OPERATING_NIGHTS,
                        EXPECTED_STORE_NIGHT_RECORDS, OPERATING_END_DATE, OPERATING_START_DATE)
from src.demand_view import (REPORT, Accuracy, Behaviour, Cohort, DemandReport, DemandSeries,
                             Estimate, Forecast, Projection)

START = date.fromisoformat(OPERATING_START_DATE)
END = date.fromisoformat(OPERATING_END_DATE)
PRE = START - timedelta(days=EXPECTED_OPERATING_NIGHTS)
CITIES = sorted(CANONICAL_CITIES)
MODELS = ("Seasonal naive", "Recent weekday mean", "Weekday + ridge trend")
RIDGE = 10.0
Z = NormalDist().inv_cdf(.975)


def estimate(value, se):
    # Parallel DuckDB variance reductions can differ in the final floating-point bits.
    return Estimate(value=value, low=round(value - Z * se, 10), high=round(value + Z * se, 10))


def relative(diff, base):
    return 100 * diff / base if base else None


def behaviour(db):
    # Keep zero-order customers. Compute each paired change before aggregating.
    rows = db.execute("""
        WITH per_customer AS (
            SELECT c.customer_id,
                   count(*) FILTER (WHERE is_night AND is_post_launch) > 0 AS night,
                   count(*) FILTER (WHERE NOT is_night AND NOT is_post_launch) AS a,
                   count(*) FILTER (WHERE NOT is_night AND is_post_launch) AS b
            FROM customers_clean c LEFT JOIN v_orders_delivered d
              ON c.customer_id = d.customer_id AND d.order_date_ist BETWEEN ? AND ?
            GROUP BY c.customer_id
        )
        SELECT night, count(*), count_if(a=0), count_if(b=0),
               avg(a), avg(b), stddev_samp(a), stddev_samp(b), stddev_samp(b-a)
        FROM per_customer GROUP BY night
    """, [PRE, END]).fetchall()
    groups, errors = {}, {}
    for night, n, za, zb, a, b, sa, sb, sd in rows:
        if n < 2:
            raise ValueError("Too few customers for an interval")
        ea, eb, ed = errors[night] = [s / sqrt(n) for s in (sa, sb, sd)]
        groups[night] = Cohort(customers=n, zero_pre=za, zero_post=zb,
                               pre=estimate(a, ea), post=estimate(b, eb),
                               change=estimate(b-a, ed), change_pct=relative(b-a, a))
    night, other = groups[True], groups[False]
    pre, post = night.pre.value - other.pre.value, night.post.value - other.post.value
    ep, eq, ed = [hypot(x, y) for x, y in zip(errors[True], errors[False])]
    return Behaviour(pre_start=PRE, post_start=START, end=END, night=night, other=other,
                     pre_gap=estimate(pre, ep), post_gap=estimate(post, eq),
                     pre_gap_pct=relative(pre, other.pre.value),
                     post_gap_pct=relative(post, other.post.value), did=estimate(post-pre, ed))


def history(db):
    rows = db.execute("""
        SELECT night_date_ist, city, sum(delivered_night_orders), count(*)
        FROM store_night_spine WHERE night_date_ist BETWEEN ? AND ?
        GROUP BY 1, 2 ORDER BY 1, 2
    """, [START, END]).fetchall()
    expected = [(START + timedelta(days=i), city)
                for i in range(EXPECTED_OPERATING_NIGHTS) for city in CITIES]
    if ([(d, c) for d, c, _, _ in rows] != expected or
            sum(n for _, _, _, n in rows) != EXPECTED_STORE_NIGHT_RECORDS or
            sum(v for _, _, v, _ in rows) != 29343):
        raise ValueError("Incomplete operating calendar or delivery totals")
    return np.array([v for _, _, v, _ in rows], dtype=float).reshape(-1, 7, len(CITIES))


def weights(model, n, horizon):
    """Linear weights on historical weeks for each future weekly total."""
    if model == MODELS[2]:
        x = np.arange(n) - (n-1)/2
        future = np.arange(horizon) + (n+1)/2
        return 1/n + np.outer(future, x) / (x @ x + RIDGE)
    width = 1 if model == MODELS[0] else 3
    w = np.zeros((horizon, n))
    w[:, -width:] = 1/width
    return w


def predict(train, model, horizon=4):
    """Weeks x weekdays x cities. No input following the cutoff is available."""
    n = len(train)
    w = weights(model, n, horizon)
    if model == MODELS[2]:
        # Weekday means plus a common penalized weekly slope within each city.
        offsets = train.mean(axis=0) - train.mean(axis=(0, 1))
        fitted = (w @ train.mean(axis=1))[:, None, :] + offsets
    else:
        fitted = np.einsum("ij,jdc->idc", w, train)
    return fitted.clip(min=0)


def backtest(data):
    actual, forecasts = [], {model: [] for model in MODELS}
    for stop in range(3, len(data)):
        test = data[stop:stop+4]
        actual.append(test)
        for model in MODELS:
            forecasts[model].append(predict(data[:stop], model, len(test)))
    return np.concatenate(actual), {m: np.concatenate(f) for m, f in forecasts.items()}


def score(model, actual, predicted):
    error = predicted - actual
    daily = np.abs(error)
    weekly = np.abs(error.sum(axis=1))
    return Accuracy(model=model, mae=round(daily.mean(), 8),
                    wape_pct=round(100*daily.sum()/actual.sum(), 8),
                    weekly_mae=round(weekly.mean(), 8),
                    weekly_wape_pct=round(100*weekly.sum()/actual.sum(), 8))


def integer_orders(predicted):
    # Largest remainder across all city-days within each week preserves network totals.
    counts = np.floor(predicted).astype(int)
    for values, base in zip(predicted, counts):
        extra = round(values.sum()) - base.sum()
        idx = np.argsort((base-values).ravel(), kind="stable")[:extra]
        base.flat[idx] += 1
    return counts


def intervals(observed, future, model):
    """Approximate 95% prediction intervals for a week or a four-week sum."""
    n = len(observed)
    x = np.arange(n) - (n-1)/2
    residual = observed - observed.mean() - x * (x @ observed) / (x @ x)
    scale = t.ppf(.975, n-2) * np.linalg.norm(residual) / sqrt(n-2)
    w = weights(model, n, len(future))

    def band(orders, coefficients, weeks):
        radius = scale * sqrt(weeks + coefficients @ coefficients)
        return Projection(orders=orders, low=max(0, floor(orders-radius)), high=ceil(orders+radius))

    return ([band(v, row, 1) for v, row in zip(future, w)],
            band(future.sum(), w.sum(axis=0), len(future)))


def forecast(data):
    actual, predictions = backtest(data)

    def scores(region):
        return [score(m, region(actual), region(pred)) for m, pred in predictions.items()]

    def network(a):
        return a.sum(axis=2)

    best = min(scores(network), key=lambda s: (s.wape_pct, s.mae)).model
    future = integer_orders(predict(data, best))
    series = []
    for i, name in enumerate(["Network", *CITIES]):
        def region(a):
            return network(a) if i == 0 else a[:, :, i-1]

        past = region(data).sum(axis=1).astype(int)
        daily = region(future)
        weeks, total = intervals(past, daily.sum(axis=1), best)
        series.append(DemandSeries(name=name, history=past.tolist(), daily=daily.ravel().tolist(),
                                   weeks=weeks, total=total, scores=scores(region)))
    return Forecast(observed_weeks=[START + timedelta(weeks=i) for i in range(len(data))],
                    dates=[END + timedelta(days=i) for i in range(1, 29)],
                    cutoffs=[START + timedelta(weeks=i, days=-1) for i in range(3, len(data))],
                    scored_days=len(actual)*7, selected=best, series=series)


def build():
    with duckdb.connect(str(DUCKDB_PATH), read_only=True) as db:
        if db.execute("SELECT count(*), count(DISTINCT customer_id), max(signup_date) FROM customers_clean").fetchone() != (42000, 42000, PRE):
            raise ValueError("Unexpected customer population or signup window")
        return DemandReport(version=1, behaviour=behaviour(db), forecast=forecast(history(db)))


if __name__ == "__main__":
    report = build()
    REPORT.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf8", newline="\n")
    print(f"Wrote {REPORT.name} using {report.forecast.selected}")
