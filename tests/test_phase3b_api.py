import asyncio

import httpx
import pytest

from api.main import app
from src.analytics_sql import run_query_file
from src.dashboard_data import FilterState, HOUR_BAND_OPTIONS, fetch_overview_bundle, get_simulator_baseline
from src.unit_economics import compute_break_even, compute_cm_per_order


def request(path, body=None, **params):
    async def fetch():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test/api/") as c:
            return await c.post(path, json=body) if body is not None else await c.get(path, params=params)
    return asyncio.run(fetch())


def test_snapshot():
    data = request("overview").json()
    assert request("health").json()["version"] == request("filters").json()["version"] == data["version"]
    q3 = run_query_file("q03_night_order_share.sql").iloc[0]
    assert data["total_orders"] == q3.total_orders == 173726
    assert data["night"]["delivered_orders"] == q3.night_orders == 29343
    q6 = run_query_file("q06_contribution_margin_night_vs_day.sql").set_index("period_bucket")
    assert round(data["night"]["cm_official_per_order_inr"], 2) == q6.loc["night","cm_official_per_order_inr"] == -21.52
    assert data["receipt"][-2]["unit"] == data["night"]["cm_official_per_order_inr"]
    assert sum(w["night_orders"] for w in data["weekly"]) == q3.night_orders
    assert "customer_id" not in str(data)
    for key in ("weekly","hourly","cities","stores"):
        download = request("export/"+key)
        assert download.status_code == 200 and len(download.text.splitlines()) == len(data[key])+1
    assert "Mumbai" not in request("export/stores", inspect_city="Hyderabad").text
    partial_week = request("export/weekly", start_date="2026-10-01", end_date="2026-10-04")
    assert "night_fixed_night_cost_inr" in partial_week.text
    assert "2026-10-01" in partial_week.text


@pytest.mark.parametrize("params", [dict(city="unknown"),dict(city="Bengaluru",store_id="SHYD00"),
    dict(hour_band="midnight"),dict(experiment_group="test"),dict(sql="select"),dict(start_date="2025-10-01"),
    dict(start_date="2026-11-01",end_date="2026-10-01")])
def test_invalid_scope(params):
    assert request("overview", **params).status_code == 422


@pytest.mark.parametrize("params",[dict(hour_band=HOUR_BAND_OPTIONS[3]),dict(experiment_group="control")])
def test_partial(params):
    d = request("overview",city="Mumbai",**params).json()
    b = fetch_overview_bundle(FilterState(city="Mumbai",**params))
    assert not d["fixed_cost_applied"] and d["signals"]["target"] is None
    assert d["night"]["cm_official_per_order_inr"] == pytest.approx(b["summary"]["night"]["variable_cm_official_per_order_inr"])
    assert all(r["breakeven_orders_per_store_night"] is None for r in d["stores"])
    assert not any("Fixed" in r["label"] for r in d["receipt"])


@pytest.mark.parametrize("refunds", [True,False])
def test_simulation(refunds):
    b = get_simulator_baseline("Mumbai")
    i = request("simulator",city="Mumbai").json()["inputs"]
    assert i["orders_per_store_night"] == b["orders_per_store_night"]
    i.update(refunds=refunds,orders_per_store_night=52)
    v = {k:v for k,v in i.items() if k not in ("city","refunds")}
    v["avg_refunded_gmv"] = b["avg_refunded_gmv"] if refunds else 0
    d = request("simulator", i).json()
    assert d["margin"] == pytest.approx(compute_cm_per_order(**v))
    assert d["fee"] == compute_break_even(**v)["breakeven_delivery_fee_inr"]
    assert request("simulator",i | {"orders_per_store_night":0}).json()["shift"] == -i["fixed_store_night_cost"]
    assert request("simulator",i | {"avg_rider_cost":10000}).json()["target"] is None
    assert request("simulator",i | {"avg_discount":-1}).status_code == 422
