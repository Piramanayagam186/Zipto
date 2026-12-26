"""Validation tests for Q1-Q12 SQL analytics engine (`src/analytics_sql.py` + `sql/`).

Independently re-computes every single one of Q1-Q12 in pure Pandas from Parquet
(and raw CSV for Q11) and asserts exact reconciliation with DuckDB SQL outputs.
"""

from __future__ import annotations

import pandas as pd
import pytest

from src.analytics_sql import QUESTION_SPECS, get_official_answers, resolve_sql_text
from src.config import PROCESSED_DATA_DIR, RAW_DATA_DIR, RAW_FILES


@pytest.fixture(scope="module")
def sql_answers() -> dict[str, dict]:
    return {a["question_id"]: a for a in get_official_answers()}


@pytest.fixture(scope="module")
def parquet_tables() -> dict[str, pd.DataFrame]:
    return {
        "orders_clean": pd.read_parquet(PROCESSED_DATA_DIR / "orders_clean.parquet"),
        "refunds_clean": pd.read_parquet(PROCESSED_DATA_DIR / "refunds_clean.parquet"),
        "store_night_spine": pd.read_parquet(PROCESSED_DATA_DIR / "store_night_spine.parquet"),
        "orders_duplicates_removed": pd.read_parquet(
            PROCESSED_DATA_DIR / "orders_duplicates_removed.parquet"
        ),
        "orders_test_excluded": pd.read_parquet(
            PROCESSED_DATA_DIR / "orders_test_excluded.parquet"
        ),
        "experiment_assignment_clean": pd.read_parquet(
            PROCESSED_DATA_DIR / "experiment_assignment_clean.parquet"
        ),
        "cost_rider_by_hour": pd.read_parquet(PROCESSED_DATA_DIR / "cost_rider_by_hour.parquet"),
    }


def test_all_12_sql_files_exist_and_no_windows_paths() -> None:
    assert len(QUESTION_SPECS) == 12
    for spec in QUESTION_SPECS:
        raw_sql = (PROCESSED_DATA_DIR.parent.parent / "sql" / spec.sql_file).read_text(
            encoding="utf-8"
        )
        assert "C:/" not in raw_sql and "C:\\" not in raw_sql
        # Ensure queries never reference raw created_at (except Q11 which explicitly inspects raw CSV)
        if spec.question_id != "Q11":
            assert "created_at_ist" in raw_sql or "created_at" not in raw_sql
        # Confirm portable path resolver works cleanly
        resolved = resolve_sql_text(spec.sql_file)
        assert len(resolved) > 20


def test_q01_delivered_orders_matches_pandas(sql_answers, parquet_tables) -> None:
    df_sql = sql_answers["Q1"]["data"]
    orders = parquet_tables["orders_clean"]
    expected = int((orders["status"] == "DELIVERED").sum())
    assert int(df_sql.loc[0, "delivered_orders_all_16_weeks"]) == expected


def test_q02_net_gmv_by_city_matches_pandas_and_refunds_table(sql_answers, parquet_tables) -> None:
    df_sql = sql_answers["Q2"]["data"]
    post_del = parquet_tables["orders_clean"].query("status == 'DELIVERED' and is_post_launch")
    pd_city = (
        post_del.groupby("city_clean", as_index=False)
        .agg(gross_gmv=("gmv", "sum"), refunds=("refunded_gmv_abs", "sum"))
        .assign(net_gmv=lambda d: d["gross_gmv"] - d["refunds"])
        .sort_values("net_gmv", ascending=False)
        .reset_index(drop=True)
    )
    assert df_sql["city"].tolist() == pd_city["city_clean"].tolist()
    for i in range(len(pd_city)):
        assert df_sql.loc[i, "net_gmv_inr"] == pytest.approx(pd_city.loc[i, "net_gmv"], abs=0.02)

    # Cross-check refunds total directly against refunds_clean using parent_is_post_launch
    ref_post = parquet_tables["refunds_clean"].query("parent_is_post_launch")
    assert df_sql["refunded_gmv_inr"].sum() == pytest.approx(
        ref_post["refunded_gmv_abs"].sum(), abs=0.02
    )


def test_q03_night_share_matches_pandas(sql_answers, parquet_tables) -> None:
    r = sql_answers["Q3"]["data"].iloc[0]
    post_del = parquet_tables["orders_clean"].query("status == 'DELIVERED' and is_post_launch")
    night_cnt = int(post_del["is_night"].sum())
    total_cnt = len(post_del)
    assert int(r["night_orders"]) == night_cnt
    assert int(r["total_orders"]) == total_cnt
    assert r["night_order_share_pct"] == pytest.approx(100.0 * night_cnt / total_cnt, abs=1e-3)
    assert (r["night_order_share_pct"] + r["day_order_share_pct"]) == pytest.approx(100.0, abs=1e-3)


def test_q04_aov_matches_pandas(sql_answers, parquet_tables) -> None:
    df_sql = sql_answers["Q4"]["data"].set_index("period_bucket")
    post_del = parquet_tables["orders_clean"].query("status == 'DELIVERED' and is_post_launch")
    for bucket in ("night", "day"):
        expected = post_del.loc[post_del["period_bucket"] == bucket, "gmv"].mean()
        assert df_sql.loc[bucket, "aov_gross_gmv_inr"] == pytest.approx(expected, abs=0.01)


def test_q05_ontime_pct_matches_pandas(sql_answers, parquet_tables) -> None:
    df_sql = sql_answers["Q5"]["data"].set_index("period_bucket")
    post_del = parquet_tables["orders_clean"].query("status == 'DELIVERED' and is_post_launch")
    for bucket in ("night", "day"):
        sub = post_del[post_del["period_bucket"] == bucket]
        expected_pct = 100.0 * (sub["delivered_minutes"] <= sub["promised_minutes"]).mean()
        assert df_sql.loc[bucket, "on_time_pct"] == pytest.approx(expected_pct, abs=1e-3)
    assert df_sql.loc["night", "avg_promised_minutes"] == pytest.approx(15.0)
    assert df_sql.loc["day", "avg_promised_minutes"] == pytest.approx(10.0)


def test_q06_and_q07_contribution_margin_matches_pandas(sql_answers, parquet_tables) -> None:
    post_del = parquet_tables["orders_clean"].query("status == 'DELIVERED' and is_post_launch").copy()
    rider_map = parquet_tables["cost_rider_by_hour"].set_index("hour")["rider_cost_per_order"]
    post_del["rc"] = post_del["ist_hour"].map(rider_map)
    post_del["var_cm"] = (
        0.22 * (post_del["gmv"] - post_del["discount"])
        + post_del["delivery_fee"]
        - post_del["rc"]
        - 7.0
    )
    spine = parquet_tables["store_night_spine"]
    fixed_total = spine["fixed_night_cost_inr"].sum()
    assert fixed_total == pytest.approx(2060800.0)

    df_q6 = sql_answers["Q6"]["data"].set_index("period_bucket")
    for bucket in ("night", "day"):
        sub = post_del[post_del["period_bucket"] == bucket]
        fc = fixed_total if bucket == "night" else 0.0
        expected_total_cm = sub["var_cm"].sum() - fc
        expected_cm_po = expected_total_cm / len(sub)
        assert df_q6.loc[bucket, "total_cm_official_inr"] == pytest.approx(expected_total_cm, abs=0.05)
        assert df_q6.loc[bucket, "cm_official_per_order_inr"] == pytest.approx(expected_cm_po, abs=0.01)

    df_q7 = sql_answers["Q7"]["data"]
    night_sub = post_del[post_del["is_night"]]
    city_var = night_sub.groupby("city_clean")["var_cm"].sum()
    city_cnt = night_sub.groupby("city_clean").size()
    city_fix = spine.groupby("city")["fixed_night_cost_inr"].sum()
    pd_city_cm = ((city_var - city_fix) / city_cnt).sort_values()

    assert df_q7.iloc[0]["city"] == pd_city_cm.index[0]
    assert df_q7["total_fixed_night_cost_inr"].sum() == pytest.approx(fixed_total)
    for _, row in df_q7.iterrows():
        assert row["cm_official_per_order_inr"] == pytest.approx(
            pd_city_cm[row["city"]], abs=0.01
        )


def test_q08_night_repeat_rate_matches_pandas(sql_answers, parquet_tables) -> None:
    r = sql_answers["Q8"]["data"].iloc[0]
    post_night = parquet_tables["orders_clean"].query(
        "status == 'DELIVERED' and is_post_launch and is_night"
    )
    vc = post_night.groupby("customer_id").size()
    expected = 100.0 * (vc >= 2).mean()
    assert int(r["night_customers"]) == len(vc)
    assert int(r["repeat_customers"]) == int((vc >= 2).sum())
    assert r["night_repeat_rate_pct"] == pytest.approx(expected, abs=1e-3)


def test_q09_refund_rate_matches_pandas(sql_answers, parquet_tables) -> None:
    df_sql = sql_answers["Q9"]["data"].set_index("period_bucket")
    post_del = parquet_tables["orders_clean"].query("status == 'DELIVERED' and is_post_launch")
    for bucket in ("night", "day"):
        sub = post_del[post_del["period_bucket"] == bucket]
        expected_rate = 100.0 * sub["refunded_gmv_abs"].sum() / sub["gmv"].sum()
        assert df_sql.loc[bucket, "refund_gmv_rate_pct"] == pytest.approx(expected_rate, abs=1e-3)


def test_q10_duplicates_removed_reconciles(sql_answers, parquet_tables) -> None:
    r = sql_answers["Q10"]["data"].iloc[0]
    dups = parquet_tables["orders_duplicates_removed"]
    assert int(r["duplicate_rows_removed_total"]) == 3702 == len(dups)
    assert int(r["duplicate_rows_removed_non_test"]) == 3685 == int((~dups["is_test"]).sum())
    assert int(r["duplicate_rows_removed_test"]) == 17 == int(dups["is_test"].sum())


def test_q11_raw_utc_rows_matches_raw_csv_and_union(sql_answers, parquet_tables) -> None:
    r = sql_answers["Q11"]["data"].iloc[0]
    raw = pd.read_csv(
        RAW_DATA_DIR / RAW_FILES["orders"],
        usecols=["created_at", "source_system"],
        dtype="string",
    )
    assert int(r["total_raw_rows"]) == 340249 == len(raw)
    assert int(r["raw_rows_stamped_utc"]) == 102224 == int(raw["created_at"].str.endswith("Z").sum())
    # Cross-check 4-table union inside processed layer
    union_utc = sum(
        int(parquet_tables[t]["is_utc_raw"].sum())
        for t in ("orders_clean", "refunds_clean", "orders_test_excluded", "orders_duplicates_removed")
    )
    assert union_utc == int(r["raw_rows_stamped_utc"])


def test_q12_experiment_itt_matches_pandas(sql_answers, parquet_tables) -> None:
    r = sql_answers["Q12"]["data"].iloc[0]
    ea = parquet_tables["experiment_assignment_clean"]
    post_night = parquet_tables["orders_clean"].query(
        "status == 'DELIVERED' and is_post_launch and is_night"
    )
    counts = post_night.groupby("customer_id").size().rename("night_orders")
    merged = ea.merge(counts, on="customer_id", how="left")
    merged["night_orders"] = merged["night_orders"].fillna(0)
    means = merged.groupby("experiment_group")["night_orders"].mean()
    sizes = merged.groupby("experiment_group").size()

    assert int(r["free_delivery_assigned_users"]) + int(r["control_assigned_users"]) == 42000
    assert int(r["free_delivery_assigned_users"]) == int(sizes["free_delivery"])
    assert int(r["control_assigned_users"]) == int(sizes["control"])
    assert r["free_delivery_orders_per_user"] == pytest.approx(means["free_delivery"], abs=1e-5)
    assert r["control_orders_per_user"] == pytest.approx(means["control"], abs=1e-5)
    expected_lift = 100.0 * (means["free_delivery"] - means["control"]) / means["control"]
    assert r["lift_pct"] == pytest.approx(expected_lift, abs=1e-3)
