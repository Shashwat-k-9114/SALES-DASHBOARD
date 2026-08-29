"""
Data cleaning pipeline.

The raw export is a line-level transaction log (one row per product per invoice).
It mixes several things that must not be summed together blindly:

* cancellations / returns (negative quantity, invoice numbers prefixed ``C``)
* non-product ledger lines: postage, samples, bank charges, Amazon fees,
  manual adjustments, carriage, gift vouchers, CRUK donations
* zero and negative unit prices (manual adjustments, debt write-offs, test rows)
* ~25% of rows with no ``CustomerID`` (guest / point-of-sale checkout)

``clean()`` turns that log into a set of tidy frames with an explicit audit of
what was removed and why, plus the facts a forecast needs (notably: the last
month in this dataset is a *partial* month and must never be treated as a real
dip).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

REQUIRED_COLUMNS = [
    "InvoiceNo",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "UnitPrice",
    "CustomerID",
    "Country",
]


@dataclass
class CleanData:
    """Result of :func:`clean` — every frame shares the same schema."""

    lines: pd.DataFrame      # all valid product lines, returns included (signed revenue)
    sales: pd.DataFrame      # positive product sales only
    returns: pd.DataFrame    # return / cancellation product lines only
    audit: dict              # what was dropped, and the data-quality report
    coverage: dict           # date span + trailing partial-month facts

    @property
    def gross_revenue(self) -> float:
        return float(self.sales["LineRevenue"].sum())

    @property
    def returns_value(self) -> float:
        # negative number
        return float(self.returns["LineRevenue"].sum())

    @property
    def net_revenue(self) -> float:
        return float(self.lines["LineRevenue"].sum())


def _is_non_product(stock_code: pd.Series) -> pd.Series:
    """A product code always contains at least one digit.

    Postage (``POST``), carriage (``DOT``), samples (``S``), manuals (``M``),
    ``BANK CHARGES``, ``AMAZONFEE``, ``CRUK``, ``PADS``, gift vouchers
    (``gift_0001...``) and the ``DCGS*`` adjustment codes all fail that test.
    This is deliberately broader — and case-insensitive — than a hand-kept list.
    """
    codes = stock_code.astype("string").str.upper().fillna("")
    return ~codes.str.contains(r"\d", regex=True)


def load_raw(path: str | Path, encoding: str = "latin1") -> pd.DataFrame:
    df = pd.read_csv(path, encoding=encoding, dtype={"InvoiceNo": "string", "StockCode": "string"})
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Input {path} is missing required columns: {missing}")
    return df


def clean(path: str | Path, encoding: str = "latin1") -> CleanData:
    df = load_raw(path, encoding=encoding)
    raw_rows = len(df)

    exact_dupes = int(df.duplicated().sum())
    df = df.drop_duplicates().copy()

    df["InvoiceNo"] = df["InvoiceNo"].astype("string").str.strip()
    df["StockCode"] = df["StockCode"].astype("string").str.strip()
    df["Description"] = df["Description"].astype("string").str.strip()
    df["Country"] = df["Country"].astype("string").str.strip()

    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"], format="mixed", errors="coerce")
    unparsed_dates = int(df["InvoiceDate"].isna().sum())
    df = df[df["InvoiceDate"].notna()].copy()

    df["Quantity"] = pd.to_numeric(df["Quantity"], errors="coerce")
    df["UnitPrice"] = pd.to_numeric(df["UnitPrice"], errors="coerce")
    df = df[df["Quantity"].notna() & df["UnitPrice"].notna()].copy()

    df["LineRevenue"] = (df["Quantity"] * df["UnitPrice"]).round(2)
    df["IsCancellation"] = df["InvoiceNo"].str.upper().str.startswith("C").fillna(False)
    df["IsReturn"] = df["Quantity"] < 0
    df["IsNonProduct"] = _is_non_product(df["StockCode"])
    df["IsZeroPrice"] = df["UnitPrice"] <= 0
    df["HasCustomer"] = df["CustomerID"].notna()
    df["CustomerKey"] = np.where(
        df["HasCustomer"],
        df["CustomerID"].astype("Float64").astype("string").str.replace(r"\.0$", "", regex=True),
        "GUEST",
    )

    non_product_rows = int(df["IsNonProduct"].sum())
    zero_price_rows = int((df["IsZeroPrice"] & ~df["IsNonProduct"]).sum())
    missing_description = int(df["Description"].isna().sum())

    # Product economics only: real SKUs, priced, described.
    product = df[
        ~df["IsNonProduct"]
        & ~df["IsZeroPrice"]
        & df["Description"].notna()
    ].copy()

    product["Month"] = product["InvoiceDate"].dt.to_period("M")
    product["Weekday"] = product["InvoiceDate"].dt.day_name()
    product["Hour"] = product["InvoiceDate"].dt.hour.astype("int16")

    # Shrink the resident frame so the service fits a 512 MB container:
    # high-cardinality-but-repeated text columns become categoricals, and
    # columns nothing downstream reads are dropped.
    product = product.drop(columns=["CustomerID", "UnitPrice", "IsReturn",
                                    "IsNonProduct", "IsZeroPrice"])
    for col in ("StockCode", "Description", "Country", "CustomerKey"):
        product[col] = product[col].astype("category")
    product["Quantity"] = product["Quantity"].astype("int32")

    sales = product[product["Quantity"] > 0].copy()
    returns = product[product["Quantity"] < 0].copy()

    date_min = product["InvoiceDate"].min()
    date_max = product["InvoiceDate"].max()
    last_period = date_max.to_period("M")
    days_in_last = int(last_period.days_in_month)
    last_day_seen = int(date_max.day)
    coverage = {
        "date_min": date_min.isoformat(),
        "date_max": date_max.isoformat(),
        "months_observed": int(product["Month"].nunique()),
        "trailing_month": str(last_period),
        "trailing_month_coverage": round(last_day_seen / days_in_last, 3),
        "trailing_month_is_partial": last_day_seen < days_in_last,
    }

    audit = {
        "raw_rows": raw_rows,
        "exact_duplicate_rows_removed": exact_dupes,
        "unparsed_dates_removed": unparsed_dates,
        "non_product_rows_removed": non_product_rows,
        "zero_or_negative_price_rows_removed": zero_price_rows,
        "missing_description_rows": missing_description,
        "product_lines_kept": len(product),
        "sales_lines": len(sales),
        "return_lines": len(returns),
        "cancellation_lines": int(product["IsCancellation"].sum()),
        "guest_revenue_share": round(
            float(sales.loc[~sales["HasCustomer"], "LineRevenue"].sum())
            / float(sales["LineRevenue"].sum()),
            4,
        ),
        "identified_customer_row_share": round(float(product["HasCustomer"].mean()), 4),
    }

    log.info(
        "cleaned %s: %s raw -> %s product lines (%s sales / %s returns), %s months, trailing %s @ %.0f%% coverage",
        path, raw_rows, len(product), len(sales), len(returns),
        coverage["months_observed"], coverage["trailing_month"],
        coverage["trailing_month_coverage"] * 100,
    )

    return CleanData(lines=product, sales=sales, returns=returns, audit=audit, coverage=coverage)


# ---------------------------------------------------------------------------
# Pre-cleaned cache
#
# Cleaning the 44 MB CSV takes ~10-13 s. In a container that is paid on every
# cold start. ``build`` writes the cleaned frame to a pickle so subsequent
# starts load in well under a second; the Docker image bakes this cache at
# build time (see scripts/build_cache.py). The CSV stays the source of truth:
# the cache is ignored if it is missing, stale (older than the CSV), or written
# by an incompatible cleaning version.
# ---------------------------------------------------------------------------

CACHE_VERSION = 3


def _slice_products(product: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    return (
        product[product["Quantity"] > 0].copy(),
        product[product["Quantity"] < 0].copy(),
    )


def write_cache(data: CleanData, cache_path: str | Path) -> None:
    payload = {
        "version": CACHE_VERSION,
        "lines": data.lines,
        "audit": data.audit,
        "coverage": data.coverage,
    }
    tmp = Path(cache_path).with_suffix(".tmp")
    pd.to_pickle(payload, tmp)
    tmp.replace(cache_path)
    log.info("wrote clean cache %s (%d rows)", cache_path, len(data.lines))


def load_cache(cache_path: str | Path, source_path: str | Path) -> CleanData | None:
    cache_path, source_path = Path(cache_path), Path(source_path)
    if not cache_path.is_file():
        return None
    try:
        if source_path.is_file() and source_path.stat().st_mtime > cache_path.stat().st_mtime:
            log.info("clean cache is older than %s; rebuilding", source_path)
            return None
        payload = pd.read_pickle(cache_path)
        if payload.get("version") != CACHE_VERSION:
            log.info("clean cache version %s != %s; rebuilding", payload.get("version"), CACHE_VERSION)
            return None
        lines = payload["lines"]
        sales, returns = _slice_products(lines)
        log.info("loaded clean cache %s (%d rows)", cache_path, len(lines))
        return CleanData(lines=lines, sales=sales, returns=returns,
                         audit=payload["audit"], coverage=payload["coverage"])
    except Exception:
        log.warning("could not read clean cache %s; rebuilding", cache_path, exc_info=True)
        return None


def build(
    source_path: str | Path,
    encoding: str = "latin1",
    cache_path: str | Path | None = None,
    *,
    force_fresh: bool = False,
) -> CleanData:
    """Return cleaned data, using the on-disk cache when it is valid."""
    if cache_path and not force_fresh:
        cached = load_cache(cache_path, source_path)
        if cached is not None:
            return cached
    data = clean(source_path, encoding=encoding)
    if cache_path:
        try:
            write_cache(data, cache_path)
        except Exception:
            log.warning("failed to write clean cache %s", cache_path, exc_info=True)
    return data
