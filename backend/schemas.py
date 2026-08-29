"""Pydantic response models — these define the public API contract shown in /docs."""

from __future__ import annotations

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    environment: str
    version: str
    data_ready: bool
    data_loaded_at: float | None
    months_observed: int | None
    data_through: str | None


class PeriodCovered(BaseModel):
    from_: str = Field(alias="from")
    to: str
    complete_months: int
    latest_complete_month: str | None

    model_config = {"populate_by_name": True}


class RevenueBridge(BaseModel):
    gross: float
    returns: float
    net: float
    return_rate: float


class Kpi(BaseModel):
    key: str
    label: str
    value: float | int | None
    format: str
    delta_pct: float | None
    delta_basis: str | None


class OverviewResponse(BaseModel):
    period_covered: PeriodCovered
    revenue_bridge: RevenueBridge
    kpis: list[Kpi]
    data_quality: dict


class MonthlyRevenuePoint(BaseModel):
    month: str
    label: str
    gross: float
    returns: float
    net: float
    orders: int
    partial: bool


class ForecastPoint(BaseModel):
    month: str
    label: str
    forecast: float
    lower_80: float
    upper_80: float


class ForecastHistoryPoint(BaseModel):
    month: str
    label: str
    gross: float
    partial: bool


class ForecastResponse(BaseModel):
    method: str
    method_reason: str
    horizon_months: int
    points: list[ForecastPoint]
    backtest: dict
    history: list[ForecastHistoryPoint]
    caveats: list[str]


class SegmentRow(BaseModel):
    segment: str
    customers: int
    revenue: float
    revenue_share: float
    avg_customer_value: float
    avg_orders: float
    avg_days_since_order: float
    action: str


class SegmentsResponse(BaseModel):
    identified_customers: int
    identified_revenue: float
    revenue_at_risk: float
    customers_at_risk: int
    segments: list[SegmentRow]


class ProductRow(BaseModel):
    stock_code: str
    description: str
    revenue: float
    revenue_share: float
    units: int
    orders: int


class TopProductsResponse(BaseModel):
    total_skus: int
    pareto_note: str
    pareto_share: float
    products: list[ProductRow]


class TrendRow(BaseModel):
    stock_code: str
    description: str
    recent_month_revenue: float
    prior_3m_avg_revenue: float
    growth_pct: float


class TrendingResponse(BaseModel):
    basis: str
    rising: list[TrendRow]
    falling: list[TrendRow]


class ReturnRow(BaseModel):
    stock_code: str
    description: str
    returned_value: float
    returned_units: int
    return_rate_vs_sales: float | None


class ReturnsResponse(BaseModel):
    total_returns_value: float
    products: list[ReturnRow]


class CountryRow(BaseModel):
    country: str
    revenue: float
    revenue_share: float
    orders: int
    customers: int
    avg_order_value: float


class GeographyResponse(BaseModel):
    markets: int
    domestic_share: float
    countries: list[CountryRow]


class WeekdayPoint(BaseModel):
    weekday: str
    revenue: float


class HourPoint(BaseModel):
    hour: int
    revenue: float


class PatternsResponse(BaseModel):
    weekday_revenue: list[WeekdayPoint]
    hourly_revenue: list[HourPoint]
    non_trading_days: list[str]
    peak_hours: list[int]


class Insight(BaseModel):
    severity: str
    title: str
    detail: str
    metric: float | None


class RefreshResponse(BaseModel):
    reloaded_at: float | None
    audit: dict
    coverage: dict
