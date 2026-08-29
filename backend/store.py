"""
Process-wide data store.

The CSV is ~45 MB and cleaning it takes a couple of seconds, so it is parsed
once at startup and held in memory. Derived analytics are computed lazily and
memoised; ``refresh()`` rebuilds everything from disk (used by the admin
endpoint after new data lands) in a way that never leaves the store in a
half-updated state.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable

from . import analytics
from .config import settings
from .forecasting import forecast_monthly_revenue
from .pipeline import CleanData, build

log = logging.getLogger(__name__)


class DataStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._data: CleanData | None = None
        self._cache: dict[str, Any] = {}
        self._loaded_at: float | None = None

    # --- lifecycle -----------------------------------------------------

    def load(self) -> None:
        """Initial load. Safe to call once at startup; uses the clean cache."""
        with self._lock:
            if self._data is None:
                self._rebuild(force_fresh=False)

    def refresh(self) -> dict:
        """Re-read the source CSV from scratch, recompute, and rewrite the cache."""
        with self._lock:
            self._rebuild(force_fresh=True)
            return {
                "reloaded_at": self._loaded_at,
                "audit": self._data.audit,
                "coverage": self._data.coverage,
            }

    def _rebuild(self, *, force_fresh: bool) -> None:
        start = time.perf_counter()
        data = build(  # may raise
            settings.data_path,
            encoding=settings.data_encoding,
            cache_path=settings.data_cache_path,
            force_fresh=force_fresh,
        )
        self._data = data
        self._cache = {}
        self._loaded_at = time.time()
        log.info("data store rebuilt in %.2fs", time.perf_counter() - start)

    # --- access ------------------------------------------------------

    @property
    def ready(self) -> bool:
        return self._data is not None

    @property
    def loaded_at(self) -> float | None:
        return self._loaded_at

    @property
    def data(self) -> CleanData:
        if self._data is None:
            raise RuntimeError("Data store accessed before load()")
        return self._data

    def _memo(self, key: str, fn: Callable[[CleanData], Any]) -> Any:
        with self._lock:
            if key not in self._cache:
                self._cache[key] = fn(self.data)
            return self._cache[key]

    # --- analytic surfaces (all memoised) ---------------------------

    def overview(self) -> dict:
        return self._memo("overview", analytics.overview)

    def monthly_revenue(self) -> list[dict]:
        return self._memo("monthly_revenue", analytics.monthly_revenue)

    def segments(self) -> dict:
        return self._memo("segments", analytics.segments)

    def top_products(self, n: int = 10) -> dict:
        return self._memo(f"top_products:{n}", lambda d: analytics.top_products(d, n))

    def trending_products(self) -> dict:
        return self._memo("trending_products", analytics.trending_products)

    def returned_products(self, n: int = 8) -> dict:
        return self._memo(f"returned_products:{n}", lambda d: analytics.returned_products(d, n))

    def geography(self, n: int = 10) -> dict:
        return self._memo(f"geography:{n}", lambda d: analytics.geography(d, n))

    def patterns(self) -> dict:
        return self._memo("patterns", analytics.patterns)

    def forecast(self, months: int) -> dict:
        def build(d: CleanData) -> dict:
            result = forecast_monthly_revenue(
                analytics.monthly_gross_series(d),
                d.coverage,
                horizon=months,
                min_train=settings.forecast_backtest_min_train,
            )
            return {
                "method": result.method,
                "method_reason": result.method_reason,
                "horizon_months": result.horizon_months,
                "points": result.points,
                "backtest": result.backtest,
                "history": result.history,
                "caveats": result.caveats,
            }

        return self._memo(f"forecast:{months}", build)

    def insights(self) -> list[dict]:
        def build(d: CleanData) -> list[dict]:
            fc = self.forecast(settings.forecast_default_months)
            return analytics.insights(d, fc)

        return self._memo("insights", build)


store = DataStore()
