"""
Revenue Intelligence service.

Turns the raw online-retail transaction log into decision-ready analytics:
a gross->returns->net revenue bridge, a backtested revenue forecast with a
stated error, RFM customer segments with revenue-at-risk, product Pareto and
momentum, export-market economics, operating-hour patterns, and a set of
written insights.

Run locally:
    python -m uvicorn fastapi_app:app --reload

    Dashboard : http://127.0.0.1:8000/
    API docs  : http://127.0.0.1:8000/docs

Configuration is entirely environment-driven — see backend/config.py.
"""

from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend import __version__
from backend.api import router as api_router
from backend.config import settings
from backend.store import store

logging.basicConfig(
    level=getattr(logging, settings.log_level, logging.INFO),
    format="%(asctime)s %(levelname)-8s %(name)s | %(message)s",
)
log = logging.getLogger("revenue_intelligence")


def _warm_cache() -> None:
    """Precompute every analytic surface so the first real request is instant."""
    try:
        store.overview()
        store.monthly_revenue()
        store.segments()
        store.top_products(10)
        store.trending_products()
        store.returned_products(8)
        store.geography(8)
        store.patterns()
        store.forecast(settings.forecast_default_months)
        store.forecast(6)
        store.insights()
        log.info("analytics warm-up complete")
    except Exception:
        log.exception("analytics warm-up failed (endpoints will compute on demand)")


@asynccontextmanager
async def lifespan(_: FastAPI):
    log.info("starting %s v%s (%s)", settings.app_name, __version__, settings.environment)
    try:
        store.load()
        # Warm analytics in the background so readiness isn't blocked on it.
        threading.Thread(target=_warm_cache, name="warm-cache", daemon=True).start()
    except Exception:
        # Don't crash the process — /api/health will report not-ready and the
        # admin refresh endpoint can retry once the data file is fixed.
        log.exception("initial data load failed; service starting in degraded state")
    yield
    log.info("shutting down")


app = FastAPI(
    title=settings.app_name,
    version=__version__,
    description=__doc__,
    lifespan=lifespan,
)

app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allow_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    log.exception("unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error.", "path": request.url.path},
    )


# --- static dashboard --------------------------------------------------------

_frontend = settings.frontend_dir
if _frontend.is_dir():
    app.mount("/assets", StaticFiles(directory=_frontend), name="assets")

    @app.get("/", include_in_schema=False)
    def dashboard():
        index = _frontend / "index.html"
        if index.is_file():
            return FileResponse(index)
        return JSONResponse({"message": f"{settings.app_name}. See /docs."})
else:
    @app.get("/", include_in_schema=False)
    def root():
        return {"message": f"{settings.app_name} is running. See /docs.", "version": __version__}
