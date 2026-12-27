"""Read-only Night Owl API. Each cache miss owns its temporary DuckDB tables."""
import csv
import io
from functools import lru_cache
from math import ceil
from threading import Lock
from typing import Annotated, Literal

import duckdb
import numpy as np
from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.responses import FileResponse, JSONResponse

from src import ask
from src.bootstrap import ProvisioningError, validate_database
from src.config import DUCKDB_PATH
from src.demand_view import Behaviour, Forecast, load_demand
from src.evidence import DOWNLOADS, Evidence, download_path, read_evidence
from src.experiment_view import Experiment, Panel, ReportUnavailable, load_experiment
from src.dashboard_data import (EXPERIMENT_GROUP_OPTIONS, HOUR_BAND_OPTIONS, FilterState,
                                fetch_overview_bundle, get_simulator_baseline, load_filter_metadata)
from src.trading_views import allowed_periods, hourly_view, weekly_view
from src.unit_economics import compute_break_even, compute_cm_per_order
from .models import Defaults, Inputs, Line, Location, Metadata, Overview, Scenario, Scope, Signals

app = FastAPI(title="Night Owl analytics", version="3.0")
# Deduplicate simultaneous cold reads without sharing mutable DuckDB connections.
locks = [Lock() for _ in range(4)]


@app.exception_handler(duckdb.Error)
async def database_error(request, exc):
    return JSONResponse({"detail": "Cannot read the prepared analytics database."}, status_code=503)


def revision():
    try:
        stat = DUCKDB_PATH.stat()
    except OSError:
        raise HTTPException(503, "Prepared dataset unavailable.")
    return f"{stat.st_mtime_ns}-{stat.st_size}-{stat.st_ctime_ns}"


@app.exception_handler(ask.SnapshotUnavailable)
async def unavailable_source(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=503)


@app.get("/api/ask")
def ask_options() -> ask.Suggestions:
    return ask.safe_read(ask.suggestions)


@app.post("/api/ask")
def ask_night_owl(question: ask.AskRequest) -> ask.Reply:
    return ask.safe_read(ask.route, question)


@app.get("/api/health")
def health() -> dict[str, str]:
    try:
        validate_database(DUCKDB_PATH)
    except ProvisioningError:
        raise HTTPException(503, "Prepared dataset unavailable.") from None
    return {"status": "ok", "version": revision()}


@lru_cache(2)
def metadata(version):
    m = load_filter_metadata()
    return Metadata(version=version, cities=m.cities, stores=m.stores_by_city,
                    hours=HOUR_BAND_OPTIONS, groups=EXPERIMENT_GROUP_OPTIONS,
                    start=m.operating_min_date, end=m.operating_max_date)


def demand_report():
    try:
        return load_demand()
    except (OSError, ValueError):
        raise HTTPException(503, "Demand report unavailable. Restore the verified snapshot.") from None


@app.get("/api/demand/behaviour")
def demand_behaviour() -> Behaviour:
    return demand_report().behaviour


@app.get("/api/demand/forecast")
def demand_forecast() -> Forecast:
    return demand_report().forecast


@app.get("/api/evidence")
def evidence() -> Evidence:
    """Validated submission snapshot, independent of dashboard filters."""
    try:
        return read_evidence()
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "Evidence unavailable. Regenerate the submission files.") from exc


@app.get("/api/evidence/download/{key}", response_class=FileResponse)
def evidence_download(key: str):
    if key not in DOWNLOADS or not download_path(key).is_file():
        raise HTTPException(404, "Report unavailable.")
    _, name, mime = DOWNLOADS[key]
    return FileResponse(download_path(key), media_type=mime, filename=name)


@app.get("/api/experiment")
def experiment() -> Experiment:
    """Full assigned population across the launch window, independent of overview filters."""
    try:
        return load_experiment()
    except ReportUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


@app.get("/api/experiment/weekly")
def experiment_weekly() -> Panel:
    """Customer-cluster bootstrap intervals and early versus late diagnostics."""
    return experiment().panel


@app.get("/api/filters")
def filters() -> Metadata:
    return metadata(revision())


def validate(scope, meta):
    if scope.city != "All cities" and scope.city not in meta.cities:
        raise HTTPException(422, "Unknown city.")
    stores = meta.stores.get(scope.city, sum(meta.stores.values(), []))
    if scope.store_id != "All stores" and scope.store_id not in stores:
        raise HTTPException(422, "Store outside selected city.")
    if not meta.start <= scope.start_date <= scope.end_date <= meta.end:
        raise HTTPException(422, "Select an ordered date range within the operating window.")
    if scope.hour_band not in meta.hours or scope.experiment_group not in meta.groups:
        raise HTTPException(422, "Unknown hour band or experiment group.")


def receipt(p, fixed, rate):
    count = p["delivered_orders"]
    lines = [
        ("Gross basket value", p["gross_gmv_inr"]),
        ("Order discounts", -p["discount_inr"]),
        (f"Merchandise margin ({rate:.1%})", p["net_merch_official_inr"]),
        ("Delivery fees", p["delivery_fee_inr"]),
        ("Rider cost", -p["rider_cost_inr"]),
        ("Packaging cost", -p["packaging_cost_inr"]),
    ]
    if fixed:
        lines.extend([("Variable contribution", p["variable_cm_official_inr"]),
                      ("Fixed overnight cost", -p["fixed_night_cost_inr"])])
    official = fixed or p["bucket"] == "day"
    lines.append(("Official contribution" if official else "Variable contribution", p["total_cm_official_inr"]))
    if count:
        lines.append(("Refund-adjusted sensitivity", p["total_cm_refund_adj_inr"]))
    return [Line(label=k, total=v, unit=v/count if count else None) for k, v in lines]


def locations(df):
    return [Location.model_validate(row) for row in df.astype(object).where(df.notna(), None).to_dict("records")]


@lru_cache(96)
def report(scope, version):
    f = FilterState(**scope.model_dump())
    data = fetch_overview_bundle(f)
    s = data["summary"].copy()
    cities = locations(data["city_night_df"])
    ranked = [c.city for c in cities if c.cm_official_per_order_inr is not None]
    current = s["night_orders_per_store_night"]
    target = (s["night_breakeven"] or {}).get("breakeven_orders_per_store_night")
    signals = Signals(current=current, target=target,
                      additional=max(0, target-current) if target is not None else None,
                      strongest=ranked[-1] if len(ranked)>1 else None,
                      weakest=ranked[0] if len(ranked)>1 else None)
    for period in ("Night", "Day"):
        if period not in allowed_periods(f):
            s[period.lower()] = None
    p = s["night"]
    if not p or (not p["delivered_orders"] and not s["fixed_cost_applied"] and s["day"]):
        p = s["day"]
    result = Overview(**s, version=version, signals=signals, cities=cities,
                    stores=locations(data["store_night_df"]),
                    receipt=receipt(p, s["fixed_cost_applied"], data["cost_params"].gross_margin_on_goods),
                    weekly=weekly_view(data["weekly_pnl_df"], f),
                    hourly=hourly_view(data["hourly_df"], f, data["available_hours"]))
    return result, data["weekly_pnl_df"]


def snapshot(scope: Scope):
    version = revision()
    validate(scope, metadata(version))
    with locks[hash(scope) % len(locks)]:
        return report(scope, version)


@app.get("/api/overview")
def overview(scope: Annotated[Scope, Query()]) -> Overview:
    """Metrics, signals, locations, receipt, demand series and period comparison in one snapshot."""
    return snapshot(scope)[0]


class ExportScope(Scope):
    inspect_city: str = "All cities"


@app.get("/api/export/{section}", response_class=Response)
def export(section: Literal["cities", "stores", "weekly", "hourly"], scope: Annotated[ExportScope, Query()]):
    inspect_city = scope.inspect_city
    data, weekly = snapshot(Scope(**scope.model_dump(exclude={"inspect_city"})))
    rows = data.model_dump(mode="json")[section]
    if inspect_city != "All cities":
        if section != "stores" or inspect_city not in {r["city"] for r in rows}:
            raise HTTPException(422, "Invalid store inspection.")
        rows = [r for r in rows if r["city"] == inspect_city]
    if not rows:
        raise HTTPException(404, "No matching records.")
    stream = io.StringIO()
    fields = list(rows[0])
    if section == "weekly":
        # Keep detailed cost-sheet fields in the download without sending them on every render.
        measures = [k for k in weekly if k not in ("week_start", "period_bucket", "delivered_orders")]
        fields.extend(f"{period}_{k}" for period in ("day", "night") for k in measures)
        by_start = {row["start"]: row for row in rows}
        for record in weekly.astype(object).where(weekly.notna(), None).to_dict("records"):
            start = max(scope.start_date, record["week_start"].date())
            row = by_start[start.isoformat()]
            row.update({f"{record['period_bucket']}_{k}": record[k] for k in measures})
    writer = csv.DictWriter(stream, fieldnames=[*fields, "fixed_cost_applied"])
    writer.writeheader()
    for row in rows:
        writer.writerow(dict(row, fixed_cost_applied=data.fixed_cost_applied and section != "hourly"))
    return Response(stream.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="night-owl-{section}.csv"'})


@lru_cache(16)
def baseline(city, version):
    validate(Scope(city=city), metadata(version))
    b = get_simulator_baseline(city)
    if not b["delivered_orders"] or not b["store_night_records"]:
        raise HTTPException(422, "No observed night shifts in this city.")
    return Defaults(**b, inputs=Inputs(refunds=False, **{k:b[k] for k in Inputs.model_fields if k != "refunds"}))


@app.get("/api/simulator")
def defaults(city: str = "All cities") -> Defaults:
    """Observed post-launch night baseline across all users and stores in this city."""
    return baseline(city, revision())


@app.post("/api/simulator")
def calculate(inputs: Inputs) -> Scenario:
    """Model an ephemeral scenario. Zero orders still incur the full shift cost."""
    b = defaults(inputs.city)
    n = inputs.orders_per_store_night
    if 0 < n < 0.000001:
        raise HTTPException(422, "Use zero or at least 0.000001 orders.")
    actual = b.inputs.orders_per_store_night
    values = inputs.model_dump(exclude={"city", "refunds"})
    values["avg_refunded_gmv"] = b.avg_refunded_gmv if inputs.refunds else 0
    observed = b.current_cm_refund_adj_per_order if inputs.refunds else b.current_cm_official_per_order
    result = compute_break_even(**(values | {"orders_per_store_night": n or actual}),
                                definition_label="refund_adjusted_sensitivity" if inputs.refunds else "official_cost_sheet")
    variable = compute_cm_per_order(**(values | {"fixed_store_night_cost": 0}))
    fixed = inputs.fixed_store_night_cost
    target = fixed / variable if result["orders_breakeven_reachable"] else None
    margin = compute_cm_per_order(**values) if n else None
    marks = {actual}
    if n:
        marks.add(n)
    if target and target <= max(marks) * 6:
        marks.add(target)
    marks.update(np.linspace(min(marks)*0.5, max(marks)*1.35, 80))
    return Scenario(observed=observed, margin=margin, shift=margin*n if n else -fixed,
                    change=margin-observed if n else None, variable=variable if n else 0,
                    overhead=result["current_fixed_cost_per_order_inr"] if n else fixed,
                    target=target, minimum=ceil(target) if target is not None else None,
                    gap=target-n if target is not None else None,
                    basket=result["breakeven_aov_inr"] if n else None,
                    fee=result["breakeven_delivery_fee_inr"] if n else None,
                    rider=result["breakeven_rider_cost_inr"] if n else None,
                    curve=[(v, compute_cm_per_order(**(values | {"orders_per_store_night":v}))) for v in sorted(marks)])
