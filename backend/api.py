"""HTTP API. All analytic endpoints are read-only; the one writer is guarded."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Header, HTTPException, Query, status

from . import __version__
from .config import settings
from .schemas import (
    ForecastResponse,
    GeographyResponse,
    HealthResponse,
    Insight,
    OverviewResponse,
    MonthlyRevenuePoint,
    PatternsResponse,
    RefreshResponse,
    ReturnsResponse,
    SegmentsResponse,
    TopProductsResponse,
    TrendingResponse,
)
from .store import store

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


def _require_ready() -> None:
    if not store.ready:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Data store is still loading. Retry shortly.",
        )


@router.get("/health", response_model=HealthResponse, tags=["service"])
def health() -> HealthResponse:
    coverage = store.data.coverage if store.ready else {}
    return HealthResponse(
        status="ok" if store.ready else "loading",
        environment=settings.environment,
        version=__version__,
        data_ready=store.ready,
        data_loaded_at=store.loaded_at,
        months_observed=coverage.get("months_observed"),
        data_through=(coverage.get("date_max") or "")[:10] or None,
    )


@router.get("/overview", response_model=OverviewResponse, tags=["revenue"])
def overview() -> dict:
    _require_ready()
    return store.overview()


@router.get("/revenue/monthly", response_model=list[MonthlyRevenuePoint], tags=["revenue"])
def revenue_monthly() -> list[dict]:
    _require_ready()
    return store.monthly_revenue()


@router.get("/forecast", response_model=ForecastResponse, tags=["revenue"])
def forecast(
    months: int = Query(
        default=settings.forecast_default_months,
        ge=1,
        le=settings.forecast_max_months,
        description="Number of future months to project.",
    )
) -> dict:
    _require_ready()
    try:
        return store.forecast(months)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))


@router.get("/customers/segments", response_model=SegmentsResponse, tags=["customers"])
def customer_segments() -> dict:
    _require_ready()
    return store.segments()


@router.get("/products/top", response_model=TopProductsResponse, tags=["products"])
def products_top(n: int = Query(default=10, ge=1, le=50)) -> dict:
    _require_ready()
    return store.top_products(n)


@router.get("/products/trending", response_model=TrendingResponse, tags=["products"])
def products_trending() -> dict:
    _require_ready()
    return store.trending_products()


@router.get("/products/returns", response_model=ReturnsResponse, tags=["products"])
def products_returns(n: int = Query(default=8, ge=1, le=50)) -> dict:
    _require_ready()
    return store.returned_products(n)


@router.get("/geography", response_model=GeographyResponse, tags=["geography"])
def geography(n: int = Query(default=10, ge=1, le=40)) -> dict:
    _require_ready()
    return store.geography(n)


@router.get("/patterns", response_model=PatternsResponse, tags=["patterns"])
def patterns() -> dict:
    _require_ready()
    return store.patterns()


@router.get("/insights", response_model=list[Insight], tags=["insights"])
def insights() -> list[dict]:
    _require_ready()
    return store.insights()


@router.post("/admin/refresh", response_model=RefreshResponse, tags=["service"])
def refresh(x_admin_token: str | None = Header(default=None)) -> dict:
    """Re-read the source file and recompute all analytics.

    Disabled unless ``ADMIN_TOKEN`` is set in the environment; when set, the
    caller must present it in the ``X-Admin-Token`` header.
    """
    if not settings.admin_token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Refresh endpoint is disabled. Set ADMIN_TOKEN to enable it.",
        )
    if x_admin_token != settings.admin_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid admin token.")
    try:
        return store.refresh()
    except Exception as exc:  # keep serving the previously-loaded data
        log.exception("refresh failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Refresh failed, existing data retained: {exc}",
        )
