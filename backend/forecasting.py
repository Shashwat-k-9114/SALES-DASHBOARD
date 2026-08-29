"""
Monthly revenue forecasting.

Design constraints that come straight from the data:

* Only ~12 complete months are available, so a 12-period seasonal model cannot
  be identified. Any "seasonal" forecast here would be fabricated.
* The trailing month is partial and is excluded from fitting entirely.
* Sep-Nov is a steep Q4 ramp. Additive-trend models latch onto that slope and
  extrapolate a permanent boom; on a rolling-origin backtest they lose badly to
  naive persistence.

So instead of trusting one model, we run a rolling-origin backtest over a small
panel of transparent candidates and pick the one with the lowest error, then
report that error and a residual-based interval alongside the numbers. The point
is an *honest* forecast with a stated accuracy, not a confident wrong one.
"""

from __future__ import annotations

import logging
import warnings
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

Z_80 = 1.2816  # 80% interval, one-sided z


@dataclass
class ForecastResult:
    method: str
    method_reason: str
    horizon_months: int
    points: list[dict]
    backtest: dict
    history: list[dict]
    caveats: list[str] = field(default_factory=list)


# --- candidate models: each maps (history_array, horizon) -> np.ndarray -----------

def _f_naive(y: np.ndarray, h: int) -> np.ndarray:
    return np.repeat(y[-1], h)


def _f_drift(y: np.ndarray, h: int) -> np.ndarray:
    slope = (y[-1] - y[0]) / (len(y) - 1)
    return y[-1] + slope * np.arange(1, h + 1)


def _f_mean(y: np.ndarray, h: int) -> np.ndarray:
    return np.repeat(float(np.mean(y)), h)


def _f_ma3(y: np.ndarray, h: int) -> np.ndarray:
    return np.repeat(float(np.mean(y[-3:])), h)


def _f_damped_holt(y: np.ndarray, h: int) -> np.ndarray:
    from statsmodels.tsa.holtwinters import ExponentialSmoothing

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fit = ExponentialSmoothing(
            y, trend="add", damped_trend=True, seasonal=None,
            initialization_method="estimated",
        ).fit()
    return np.asarray(fit.forecast(h), dtype=float)


CANDIDATES = {
    "naive": _f_naive,
    "drift": _f_drift,
    "moving_average_3m": _f_ma3,
    "mean": _f_mean,
    "damped_holt": _f_damped_holt,
}

_LABELS = {
    "naive": "last-month persistence",
    "drift": "linear drift (first-to-last slope)",
    "moving_average_3m": "trailing 3-month average",
    "mean": "historic mean",
    "damped_holt": "damped-trend exponential smoothing",
}


def _rolling_origin_mape(fn, y: np.ndarray, min_train: int) -> tuple[float, np.ndarray, int]:
    """One-step-ahead expanding-window backtest. Returns (mape%, residuals, folds)."""
    resid: list[float] = []
    pct: list[float] = []
    for i in range(min_train, len(y)):
        try:
            pred = float(fn(y[:i], 1)[0])
        except Exception:  # a candidate failed to fit on a short window
            pred = float(y[i - 1])
        actual = float(y[i])
        resid.append(actual - pred)
        if actual != 0:
            pct.append(abs((actual - pred) / actual) * 100.0)
    mape = float(np.mean(pct)) if pct else float("nan")
    return mape, np.asarray(resid), len(pct)


def forecast_monthly_revenue(
    monthly_gross: pd.Series,
    coverage: dict,
    horizon: int,
    min_train: int = 6,
) -> ForecastResult:
    """
    ``monthly_gross``: gross product revenue indexed by month-start Timestamp,
    oldest first, *including* the trailing partial month (this function drops it).
    """
    series = monthly_gross.sort_index()
    caveats: list[str] = []

    if coverage.get("trailing_month_is_partial") and len(series) > 0:
        caveats.append(
            f"The most recent month ({coverage['trailing_month']}) is only "
            f"{coverage['trailing_month_coverage'] * 100:.0f}% elapsed and was excluded from fitting."
        )
        fit_series = series.iloc[:-1]
    else:
        fit_series = series

    y = fit_series.to_numpy(dtype=float)
    if len(y) < min_train + 1:
        raise ValueError(
            f"Need at least {min_train + 1} complete months to backtest a forecast; have {len(y)}."
        )

    scored = {}
    residuals = {}
    folds = 0
    for name, fn in CANDIDATES.items():
        mape, resid, folds = _rolling_origin_mape(fn, y, min_train)
        if not np.isnan(mape):
            scored[name] = mape
            residuals[name] = resid

    best = min(scored, key=scored.get)
    naive_mape = scored.get("naive", float("nan"))
    best_fn = CANDIDATES[best]

    point = np.asarray(best_fn(y, horizon), dtype=float)
    # Residual-based interval, widened with the square root of the horizon.
    sd = float(np.std(residuals[best], ddof=1)) if len(residuals[best]) > 1 else float(np.std(y))
    steps = np.arange(1, horizon + 1)
    half_width = Z_80 * sd * np.sqrt(steps)

    last_month = fit_series.index[-1]
    future_index = pd.date_range(last_month + pd.DateOffset(months=1), periods=horizon, freq="MS")

    points = [
        {
            "month": ts.strftime("%Y-%m"),
            "label": ts.strftime("%b %Y"),
            "forecast": round(float(f), 2),
            "lower_80": round(float(max(f - hw, 0.0)), 2),
            "upper_80": round(float(f + hw), 2),
        }
        for ts, f, hw in zip(future_index, point, half_width)
    ]

    if best in {"drift", "damped_holt"}:
        method_reason = (
            f"{_LABELS[best]} had the lowest one-step error ({scored[best]:.1f}% MAPE) "
            f"across {folds} rolling-origin folds."
        )
    else:
        method_reason = (
            f"Trend models over-extrapolated the Q4 ramp on backtest; {_LABELS[best]} "
            f"won with {scored[best]:.1f}% MAPE vs {naive_mape:.1f}% for last-month persistence."
        )

    caveats.append(
        "Only ~12 complete months are available, so yearly seasonality (including the "
        "Sep-Nov surge) cannot be modelled and is not in these numbers."
    )
    caveats.append(
        f"Expect roughly ±{scored[best]:.0f}% error one month out; the 80% band widens further ahead."
    )

    history = [
        {
            "month": ts.strftime("%Y-%m"),
            "label": ts.strftime("%b %Y"),
            "gross": round(float(v), 2),
            "partial": bool(
                coverage.get("trailing_month_is_partial")
                and str(ts.to_period("M")) == coverage.get("trailing_month")
            ),
        }
        for ts, v in series.items()
    ]

    return ForecastResult(
        method=best,
        method_reason=method_reason,
        horizon_months=horizon,
        points=points,
        backtest={
            "metric": "one-step MAPE, expanding window",
            "folds": folds,
            "chosen_model_mape": round(scored[best], 2),
            "naive_baseline_mape": round(naive_mape, 2) if not np.isnan(naive_mape) else None,
            "all_models": {k: round(v, 2) for k, v in sorted(scored.items(), key=lambda kv: kv[1])},
            "residual_std": round(sd, 2),
        },
        history=history,
        caveats=caveats,
    )
