"""
Runtime configuration.

Everything is environment-driven so the same image runs in dev, staging and
prod without code changes. Import ``settings`` (a module-level singleton) rather
than reading ``os.environ`` directly elsewhere.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_list(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name)
    if not raw:
        return default
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    # --- data ---
    data_path: Path = field(
        default_factory=lambda: Path(os.getenv("DATA_PATH", BASE_DIR / "data.csv"))
    )
    data_encoding: str = os.getenv("DATA_ENCODING", "latin1")

    # Pre-cleaned pickle cache. Empty string disables it; default sits next to
    # the CSV. Built at image-build time by scripts/build_cache.py.
    _data_cache_env: str = os.getenv("DATA_CACHE_PATH", "__default__")

    # Currency label used in generated insight text only (maths is unit-agnostic).
    currency_symbol: str = os.getenv("CURRENCY_SYMBOL", "£")

    # --- forecasting ---
    forecast_backtest_min_train: int = int(os.getenv("FORECAST_MIN_TRAIN", "6"))
    forecast_default_months: int = int(os.getenv("FORECAST_DEFAULT_MONTHS", "3"))
    forecast_max_months: int = int(os.getenv("FORECAST_MAX_MONTHS", "12"))

    # --- service ---
    app_name: str = os.getenv("APP_NAME", "Revenue Intelligence API")
    environment: str = os.getenv("ENVIRONMENT", "development")
    cors_allow_origins: list[str] = field(
        default_factory=lambda: _env_list("CORS_ALLOW_ORIGINS", ["*"])
    )
    # If unset, the admin refresh endpoint is disabled (503) rather than open.
    admin_token: str | None = os.getenv("ADMIN_TOKEN") or None

    frontend_dir: Path = field(
        default_factory=lambda: Path(os.getenv("FRONTEND_DIR", BASE_DIR / "frontend"))
    )
    log_level: str = os.getenv("LOG_LEVEL", "INFO").upper()

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}

    @property
    def data_cache_path(self) -> Path | None:
        if self._data_cache_env == "":
            return None
        if self._data_cache_env == "__default__":
            return self.data_path.with_suffix(self.data_path.suffix + ".clean.pkl")
        return Path(self._data_cache_env)


settings = Settings()
