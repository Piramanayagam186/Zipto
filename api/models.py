"""Public aggregate contract. No raw records cross this boundary."""
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from src.dashboard_data import FilterState
from src.trading_views import Hour, Week


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    city: str = FilterState.city
    store_id: str = FilterState.store_id
    start_date: date = FilterState.start_date
    end_date: date = FilterState.end_date
    hour_band: str = FilterState.hour_band
    experiment_group: str = FilterState.experiment_group


class Metadata(BaseModel):
    version: str
    cities: list[str]
    stores: dict[str, list[str]]
    hours: list[str]
    groups: list[str]
    start: date
    end: date


class Period(BaseModel):
    bucket: Literal["night", "day"]
    delivered_orders: int
    aov_inr: float | None
    on_time_pct: float | None
    min_promised_minutes: int | None
    max_promised_minutes: int | None
    refund_gmv_rate_pct: float | None
    variable_cm_official_per_order_inr: float | None
    fixed_cost_per_order_inr: float | None
    cm_official_per_order_inr: float | None
    total_cm_official_inr: float


class Location(BaseModel):
    city: str
    store_id: str | None = None
    night_orders: int
    orders_per_store_night: float | None
    breakeven_orders_per_store_night: float | None
    cm_official_per_order_inr: float | None
    total_cm_official_inr: float


class Signals(BaseModel):
    current: float | None
    target: float | None
    additional: float | None
    strongest: str | None
    weakest: str | None


class Line(BaseModel):
    label: str
    total: float
    unit: float | None


class Overview(BaseModel):
    version: str
    total_orders: int
    total_net_gmv_inr: float
    total_aov_inr: float | None
    total_on_time_pct: float | None
    night_order_share_pct: float | None
    night_repeat_rate_pct: float | None
    fixed_cost_applied: bool
    night: Period | None
    day: Period | None
    signals: Signals
    receipt: list[Line]
    cities: list[Location]
    stores: list[Location]
    weekly: list[Week]
    hourly: list[Hour]


Amount = Annotated[float, Field(strict=True, ge=0, le=1e9, allow_inf_nan=False)]


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    city: str
    orders_per_store_night: Amount
    avg_gmv: Amount
    avg_discount: Amount
    avg_delivery_fee: Amount
    avg_rider_cost: Amount
    packaging_cost: Amount
    fixed_store_night_cost: Amount
    gross_margin_pct: float = Field(strict=True, ge=0.0001, le=1)
    refunds: bool = Field(strict=True)


class Defaults(BaseModel):
    inputs: Inputs
    delivered_orders: int
    store_night_records: int
    avg_refunded_gmv: float
    current_cm_official_per_order: float
    current_cm_refund_adj_per_order: float


class Scenario(BaseModel):
    observed: float
    margin: float | None
    change: float | None
    shift: float
    variable: float
    overhead: float
    target: float | None
    minimum: int | None
    gap: float | None
    basket: float | None
    fee: float | None
    rider: float | None
    curve: list[tuple[float, float]]
