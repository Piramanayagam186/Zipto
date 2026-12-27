"""Small public aggregates only. The offline model is never imported by the API."""
from datetime import date
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.config import PROJECT_ROOT

REPORT = PROJECT_ROOT / "reports" / "demand_insights.json"


class Aggregate(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Estimate(Aggregate):
    value: float
    low: float
    high: float


class Cohort(Aggregate):
    customers: int
    zero_pre: int
    zero_post: int
    pre: Estimate
    post: Estimate
    change: Estimate
    change_pct: float | None


class Behaviour(Aggregate):
    pre_start: date
    post_start: date
    end: date
    night: Cohort
    other: Cohort
    pre_gap: Estimate
    post_gap: Estimate
    pre_gap_pct: float | None
    post_gap_pct: float | None
    did: Estimate


class Accuracy(Aggregate):
    model: Literal["Seasonal naive", "Recent weekday mean", "Weekday + ridge trend"]
    mae: float
    wape_pct: float
    weekly_mae: float
    weekly_wape_pct: float


class Projection(Aggregate):
    orders: int
    low: int
    high: int


class DemandSeries(Aggregate):
    name: Literal["Network", "Bengaluru", "Gurugram", "Hyderabad", "Mumbai"]
    history: list[int] = Field(min_length=8, max_length=8)
    daily: list[int] = Field(min_length=28, max_length=28)
    weeks: list[Projection] = Field(min_length=4, max_length=4)
    total: Projection
    scores: list[Accuracy] = Field(min_length=3, max_length=3)


class Forecast(Aggregate):
    observed_weeks: list[date] = Field(min_length=8, max_length=8)
    dates: list[date] = Field(min_length=28, max_length=28)
    cutoffs: list[date]
    scored_days: int
    selected: str
    series: list[DemandSeries] = Field(min_length=5, max_length=5)


class DemandReport(Aggregate):
    version: Literal[1]
    behaviour: Behaviour
    forecast: Forecast


@lru_cache(maxsize=1)
def load_demand() -> DemandReport:
    return DemandReport.model_validate_json(REPORT.read_bytes())
