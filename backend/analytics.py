"""
Business analytics built on top of :class:`backend.pipeline.CleanData`.

Every function returns plain JSON-ready structures. The bias throughout is
towards *decisions*: concentration, deltas versus the previous comparable
period, revenue at risk, and what to do about each finding — not just totals.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .pipeline import CleanData

# --- RFM segment playbook --------------------------------------------------------

SEGMENT_ACTIONS = {
    "Champions": "Protect. Early access to new stock, no discounting needed.",
    "Loyal": "Grow basket size with bundles and reorder reminders.",
    "Potential Loyalist": "Nudge to a second/third order while intent is high.",
    "New": "Onboard well — the first 60 days decide retention.",
    "At Risk": "Win back now: personal outreach before the account goes cold.",
    "Can't Lose": "High spend, gone quiet. Founder-level call this week.",
    "Hibernating": "Low-cost reactivation only; don't spend acquisition money here.",
    "Needs Attention": "Targeted offer to arrest the slide.",
}


def _complete_months(cd: CleanData) -> list[pd.Period]:
    months = sorted(cd.lines["Month"].unique())
    if cd.coverage.get("trailing_month_is_partial") and months:
        months = months[:-1]
    return months


def _pct_change(curr: float, prev: float) -> float | None:
    if prev in (0, None) or prev != prev:  # NaN guard
        return None
    return round((curr - prev) / abs(prev) * 100, 1)


# --- overview / KPIs -----------------------------------------------------------

def overview(cd: CleanData) -> dict:
    sales, returns, lines = cd.sales, cd.returns, cd.lines
    months = _complete_months(cd)
    last_m = months[-1] if months else None
    prev_m = months[-2] if len(months) > 1 else None

    def month_slice(frame: pd.DataFrame, period: pd.Period) -> pd.DataFrame:
        return frame[frame["Month"] == period]

    net_by_month = lines.groupby("Month")["LineRevenue"].sum()
    orders_by_month = sales.groupby("Month")["InvoiceNo"].nunique()
    cust_by_month = sales.groupby("Month")["CustomerKey"].nunique()

    last_net = float(net_by_month.get(last_m, np.nan)) if last_m is not None else np.nan
    prev_net = float(net_by_month.get(prev_m, np.nan)) if prev_m is not None else np.nan

    aov_last = (
        float(month_slice(sales, last_m).groupby("InvoiceNo")["LineRevenue"].sum().mean())
        if last_m is not None else np.nan
    )
    aov_prev = (
        float(month_slice(sales, prev_m).groupby("InvoiceNo")["LineRevenue"].sum().mean())
        if prev_m is not None else np.nan
    )

    # customer revenue concentration (identified customers only)
    cust_rev = (
        sales[sales["HasCustomer"]].groupby("CustomerKey")["LineRevenue"].sum().sort_values(ascending=False)
    )
    top_decile = int(max(len(cust_rev) * 0.1, 1))
    concentration = float(cust_rev.head(top_decile).sum() / cust_rev.sum()) if len(cust_rev) else 0.0

    return {
        "period_covered": {
            "from": cd.coverage["date_min"][:10],
            "to": cd.coverage["date_max"][:10],
            "complete_months": len(months),
            "latest_complete_month": str(last_m) if last_m else None,
        },
        "revenue_bridge": {
            "gross": round(cd.gross_revenue, 2),
            "returns": round(cd.returns_value, 2),
            "net": round(cd.net_revenue, 2),
            "return_rate": round(abs(cd.returns_value) / cd.gross_revenue, 4),
        },
        "kpis": [
            {
                "key": "net_revenue_last_month",
                "label": f"Net revenue · {last_m.strftime('%b %Y') if last_m else 'n/a'}",
                "value": round(last_net, 2),
                "format": "currency",
                "delta_pct": _pct_change(last_net, prev_net),
                "delta_basis": f"vs {prev_m.strftime('%b %Y')}" if prev_m else None,
            },
            {
                "key": "orders_last_month",
                "label": f"Orders · {last_m.strftime('%b %Y') if last_m else 'n/a'}",
                "value": int(orders_by_month.get(last_m, 0)) if last_m is not None else 0,
                "format": "count",
                "delta_pct": _pct_change(
                    float(orders_by_month.get(last_m, np.nan)) if last_m is not None else np.nan,
                    float(orders_by_month.get(prev_m, np.nan)) if prev_m is not None else np.nan,
                ),
                "delta_basis": f"vs {prev_m.strftime('%b %Y')}" if prev_m else None,
            },
            {
                "key": "aov_last_month",
                "label": f"Avg order value · {last_m.strftime('%b %Y') if last_m else 'n/a'}",
                "value": round(aov_last, 2) if aov_last == aov_last else None,
                "format": "currency",
                "delta_pct": _pct_change(aov_last, aov_prev),
                "delta_basis": f"vs {prev_m.strftime('%b %Y')}" if prev_m else None,
            },
            {
                "key": "active_customers_last_month",
                "label": f"Active customers · {last_m.strftime('%b %Y') if last_m else 'n/a'}",
                "value": int(cust_by_month.get(last_m, 0)) if last_m is not None else 0,
                "format": "count",
                "delta_pct": _pct_change(
                    float(cust_by_month.get(last_m, np.nan)) if last_m is not None else np.nan,
                    float(cust_by_month.get(prev_m, np.nan)) if prev_m is not None else np.nan,
                ),
                "delta_basis": f"vs {prev_m.strftime('%b %Y')}" if prev_m else None,
            },
            {
                "key": "return_rate",
                "label": "Return rate (value)",
                "value": round(abs(cd.returns_value) / cd.gross_revenue, 4),
                "format": "percent",
                "delta_pct": None,
                "delta_basis": "of gross revenue, full period",
            },
            {
                "key": "revenue_concentration",
                "label": "Revenue from top 10% of customers",
                "value": round(concentration, 4),
                "format": "percent",
                "delta_pct": None,
                "delta_basis": "identified customers only",
            },
        ],
        "data_quality": cd.audit,
    }


def monthly_revenue(cd: CleanData) -> list[dict]:
    lines = cd.lines
    gross = cd.sales.groupby("Month")["LineRevenue"].sum()
    rtn = cd.returns.groupby("Month")["LineRevenue"].sum()
    net = lines.groupby("Month")["LineRevenue"].sum()
    orders = cd.sales.groupby("Month")["InvoiceNo"].nunique()
    trailing = cd.coverage.get("trailing_month")

    out = []
    for period in sorted(net.index):
        out.append(
            {
                "month": str(period),
                "label": period.strftime("%b %Y"),
                "gross": round(float(gross.get(period, 0.0)), 2),
                "returns": round(float(rtn.get(period, 0.0)), 2),
                "net": round(float(net.get(period, 0.0)), 2),
                "orders": int(orders.get(period, 0)),
                "partial": str(period) == trailing and cd.coverage.get("trailing_month_is_partial", False),
            }
        )
    return out


def monthly_gross_series(cd: CleanData) -> pd.Series:
    """Month-start indexed gross revenue for the forecaster."""
    g = cd.sales.groupby("Month")["LineRevenue"].sum().sort_index()
    g.index = g.index.to_timestamp()
    return g


# --- customers / RFM ---------------------------------------------------------

def _rfm_table(cd: CleanData) -> pd.DataFrame:
    cust = cd.sales[cd.sales["HasCustomer"]].copy()
    snapshot = cust["InvoiceDate"].max() + pd.Timedelta(days=1)
    rfm = cust.groupby("CustomerKey").agg(
        recency=("InvoiceDate", lambda x: (snapshot - x.max()).days),
        frequency=("InvoiceNo", "nunique"),
        monetary=("LineRevenue", "sum"),
        first_seen=("InvoiceDate", "min"),
    )
    rfm = rfm[rfm["monetary"] > 0]

    rfm["R"] = pd.qcut(rfm["recency"], 5, labels=[5, 4, 3, 2, 1]).astype(int)
    rfm["F"] = pd.qcut(rfm["frequency"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5]).astype(int)
    rfm["M"] = pd.qcut(rfm["monetary"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5]).astype(int)

    def classify(row) -> str:
        r, f, m = int(row["R"]), int(row["F"]), int(row["M"])
        if r >= 4 and f >= 4:
            return "Champions"
        if r >= 3 and f >= 3:
            return "Loyal"
        if r >= 4 and f <= 2:
            return "New" if row["frequency"] <= 1 else "Potential Loyalist"
        if r <= 2 and m >= 4 and f >= 4:
            return "Can't Lose"
        if r <= 2 and m >= 3:
            return "At Risk"
        if r <= 2 and f <= 2:
            return "Hibernating"
        return "Needs Attention"

    rfm["segment"] = rfm.apply(classify, axis=1)
    return rfm


def segments(cd: CleanData) -> dict:
    rfm = _rfm_table(cd)
    total_rev = float(rfm["monetary"].sum())
    grouped = rfm.groupby("segment").agg(
        customers=("segment", "size"),
        revenue=("monetary", "sum"),
        avg_value=("monetary", "mean"),
        avg_orders=("frequency", "mean"),
        avg_days_since_order=("recency", "mean"),
    )
    order = grouped["revenue"].sort_values(ascending=False).index

    rows = []
    for seg in order:
        g = grouped.loc[seg]
        rows.append(
            {
                "segment": seg,
                "customers": int(g["customers"]),
                "revenue": round(float(g["revenue"]), 2),
                "revenue_share": round(float(g["revenue"]) / total_rev, 4),
                "avg_customer_value": round(float(g["avg_value"]), 2),
                "avg_orders": round(float(g["avg_orders"]), 1),
                "avg_days_since_order": round(float(g["avg_days_since_order"]), 0),
                "action": SEGMENT_ACTIONS.get(seg, ""),
            }
        )

    at_risk_rev = float(
        rfm.loc[rfm["segment"].isin(["At Risk", "Can't Lose"]), "monetary"].sum()
    )
    at_risk_n = int(rfm["segment"].isin(["At Risk", "Can't Lose"]).sum())

    return {
        "identified_customers": int(len(rfm)),
        "identified_revenue": round(total_rev, 2),
        "revenue_at_risk": round(at_risk_rev, 2),
        "customers_at_risk": at_risk_n,
        "segments": rows,
    }


# --- products --------------------------------------------------------------

def _desc_lookup(cd: CleanData) -> pd.Series:
    return cd.sales.groupby("StockCode")["Description"].agg(lambda s: s.mode().iat[0] if len(s.mode()) else s.iat[0])


def top_products(cd: CleanData, n: int = 10) -> dict:
    desc = _desc_lookup(cd)
    by_sku = cd.sales.groupby("StockCode").agg(
        revenue=("LineRevenue", "sum"),
        units=("Quantity", "sum"),
        orders=("InvoiceNo", "nunique"),
    ).sort_values("revenue", ascending=False)

    total = float(by_sku["revenue"].sum())
    n20 = int(max(len(by_sku) * 0.2, 1))
    pareto_share = float(by_sku["revenue"].head(n20).sum() / total)

    rows = [
        {
            "stock_code": code,
            "description": str(desc.get(code, code)),
            "revenue": round(float(r["revenue"]), 2),
            "revenue_share": round(float(r["revenue"]) / total, 4),
            "units": int(r["units"]),
            "orders": int(r["orders"]),
        }
        for code, r in by_sku.head(n).iterrows()
    ]
    return {
        "total_skus": int(len(by_sku)),
        "pareto_note": f"The top 20% of SKUs ({n20}) drive {pareto_share * 100:.0f}% of product revenue.",
        "pareto_share": round(pareto_share, 4),
        "products": rows,
    }


def trending_products(cd: CleanData, n: int = 8, min_base_revenue: float = 250.0) -> dict:
    months = _complete_months(cd)
    if len(months) < 4:
        return {"basis": "insufficient history", "rising": [], "falling": []}

    latest = months[-1]
    base_periods = months[-4:-1]
    desc = _desc_lookup(cd)

    recent = cd.sales[cd.sales["Month"] == latest].groupby("StockCode")["LineRevenue"].sum()
    base = (
        cd.sales[cd.sales["Month"].isin(base_periods)].groupby("StockCode")["LineRevenue"].sum() / len(base_periods)
    )
    tbl = pd.DataFrame({"recent": recent, "base": base}).fillna(0.0)
    tbl = tbl[tbl["base"] >= min_base_revenue]
    tbl["growth"] = (tbl["recent"] - tbl["base"]) / tbl["base"]

    def pack(frame: pd.DataFrame) -> list[dict]:
        return [
            {
                "stock_code": code,
                "description": str(desc.get(code, code)),
                "recent_month_revenue": round(float(r["recent"]), 2),
                "prior_3m_avg_revenue": round(float(r["base"]), 2),
                "growth_pct": round(float(r["growth"]) * 100, 1),
            }
            for code, r in frame.iterrows()
        ]

    # "Falling" is most useful when the product is still selling — a line that
    # simply stopped is a discontinuation, not a trend. Prefer still-selling
    # decliners, then top up with fully-stopped lines if there aren't enough.
    still_selling = tbl[tbl["recent"] > 0].sort_values("growth")
    stopped = tbl[tbl["recent"] == 0].sort_values("base", ascending=False)
    falling = pd.concat([still_selling, stopped]).head(n)

    return {
        "basis": f"{latest.strftime('%b %Y')} vs average of {', '.join(p.strftime('%b') for p in base_periods)}",
        "rising": pack(tbl.sort_values("growth", ascending=False).head(n)),
        "falling": pack(falling),
    }


def returned_products(cd: CleanData, n: int = 8) -> dict:
    if cd.returns.empty:
        return {"total_returns_value": 0.0, "products": []}
    desc = _desc_lookup(cd)
    sales_by_sku = cd.sales.groupby("StockCode")["LineRevenue"].sum()
    r = cd.returns.groupby("StockCode").agg(
        returned_value=("LineRevenue", "sum"),
        returned_units=("Quantity", "sum"),
    )
    r["returned_value"] = r["returned_value"].abs()
    r["returned_units"] = r["returned_units"].abs()
    r = r.sort_values("returned_value", ascending=False)
    total_ret = float(r["returned_value"].sum())

    rows = []
    for code, row in r.head(n).iterrows():
        sold = float(sales_by_sku.get(code, 0.0))
        rows.append(
            {
                "stock_code": code,
                "description": str(desc.get(code, code)),
                "returned_value": round(float(row["returned_value"]), 2),
                "returned_units": int(row["returned_units"]),
                "return_rate_vs_sales": round(float(row["returned_value"]) / sold, 4) if sold else None,
            }
        )
    return {"total_returns_value": round(total_ret, 2), "products": rows}


# --- geography ------------------------------------------------------------

def geography(cd: CleanData, n: int = 10) -> dict:
    g = cd.sales.groupby("Country").agg(
        revenue=("LineRevenue", "sum"),
        orders=("InvoiceNo", "nunique"),
        customers=("CustomerKey", "nunique"),
    ).sort_values("revenue", ascending=False)
    total = float(g["revenue"].sum())
    g["aov"] = g["revenue"] / g["orders"]

    domestic = float(g["revenue"].iloc[0]) if len(g) else 0.0
    rows = [
        {
            "country": country,
            "revenue": round(float(r["revenue"]), 2),
            "revenue_share": round(float(r["revenue"]) / total, 4),
            "orders": int(r["orders"]),
            "customers": int(r["customers"]),
            "avg_order_value": round(float(r["aov"]), 2),
        }
        for country, r in g.head(n).iterrows()
    ]
    return {
        "markets": int(len(g)),
        "domestic_share": round(domestic / total, 4) if total else 0.0,
        "countries": rows,
    }


# --- operating patterns -------------------------------------------------

WEEKDAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def patterns(cd: CleanData) -> dict:
    wd = cd.sales.groupby("Weekday")["LineRevenue"].sum().reindex(WEEKDAY_ORDER).fillna(0.0)
    hr = cd.sales.groupby("Hour")["LineRevenue"].sum()
    hr_full = hr.reindex(range(0, 24)).fillna(0.0)

    dark_days = [d for d in WEEKDAY_ORDER if wd.get(d, 0.0) == 0.0]
    peak_hours = hr.sort_values(ascending=False).head(3).index.tolist()

    return {
        "weekday_revenue": [
            {"weekday": d, "revenue": round(float(wd[d]), 2)} for d in WEEKDAY_ORDER
        ],
        "hourly_revenue": [
            {"hour": int(h), "revenue": round(float(hr_full[h]), 2)} for h in range(0, 24)
        ],
        "non_trading_days": dark_days,
        "peak_hours": [int(h) for h in sorted(peak_hours)],
    }


# --- narrative insights ------------------------------------------------

def insights(cd: CleanData, forecast: dict | None = None) -> list[dict]:
    out: list[dict] = []
    sym = "£"

    seg = segments(cd)
    if seg["revenue_at_risk"] > 0:
        out.append(
            {
                "severity": "high",
                "title": f"{sym}{seg['revenue_at_risk']:,.0f} of customer value has gone quiet",
                "detail": (
                    f"{seg['customers_at_risk']} previously high-spending customers haven't ordered "
                    f"recently. That is {seg['revenue_at_risk'] / seg['identified_revenue'] * 100:.0f}% "
                    f"of identified lifetime revenue. Personal win-back outreach before the quarter closes."
                ),
                "metric": seg["revenue_at_risk"],
            }
        )

    ov = overview(cd)
    champ = next((s for s in seg["segments"] if s["segment"] == "Champions"), None)
    if champ:
        out.append(
            {
                "severity": "info",
                "title": f"Champions are {champ['revenue_share'] * 100:.0f}% of revenue from {champ['customers']} accounts",
                "detail": (
                    "Revenue is highly concentrated. Protect this group with first access to new "
                    "stock and reliable fulfilment; a churn here costs more than any acquisition campaign."
                ),
                "metric": champ["revenue_share"],
            }
        )

    tr = trending_products(cd)
    if tr["rising"]:
        top = tr["rising"][0]
        names = ", ".join(p["description"].title() for p in tr["rising"][:3])
        if top["growth_pct"] > 250:
            change = f"{1 + top['growth_pct'] / 100:.0f}x its prior run-rate"
        else:
            change = f"up {top['growth_pct']:.0f}%"
        out.append(
            {
                "severity": "opportunity",
                "title": f"Rising demand: {top['description'].title()} at {change}",
                "detail": (
                    f"{names} all grew sharply last month versus their prior 3-month average. "
                    f"Check stock cover before the Q4 peak repeats."
                ),
                "metric": top["growth_pct"] / 100,
            }
        )

    rp = returned_products(cd)
    if rp["products"]:
        worst = rp["products"][0]
        share = worst["returned_value"] / rp["total_returns_value"] if rp["total_returns_value"] else 0
        out.append(
            {
                "severity": "medium" if share > 0.2 else "info",
                "title": f"Returns are concentrated: {worst['description'].title()} is {share * 100:.0f}% of all return value",
                "detail": (
                    f"{sym}{worst['returned_value']:,.0f} of {sym}{rp['total_returns_value']:,.0f} total returns "
                    f"trace to a single SKU — usually a bulk order reversed, not a quality trend. "
                    f"Confirm before treating the headline return rate as systemic."
                ),
                "metric": share,
            }
        )

    geo = geography(cd)
    non_dom = [c for c in geo["countries"] if c["country"] != geo["countries"][0]["country"]]
    high_aov = sorted(non_dom, key=lambda c: c["avg_order_value"], reverse=True)[:2]
    if high_aov:
        names = " and ".join(c["country"] for c in high_aov)
        mult = high_aov[0]["avg_order_value"] / geo["countries"][0]["avg_order_value"]
        out.append(
            {
                "severity": "opportunity",
                "title": f"{names} order like wholesalers — {mult:.0f}x the domestic order value",
                "detail": (
                    "A handful of export accounts place very large orders. Low volume, high value: "
                    "worth a named account manager and freight terms built for pallets, not parcels."
                ),
                "metric": mult,
            }
        )

    pat = patterns(cd)
    if pat["non_trading_days"]:
        out.append(
            {
                "severity": "info",
                "title": f"No trading on {', '.join(pat['non_trading_days'])}",
                "detail": (
                    "Order flow is a weekday operation with a strong 10:00-15:00 window. "
                    "Staffing, dispatch cut-offs and send-time for campaigns should follow that curve."
                ),
                "metric": None,
            }
        )

    if forecast and forecast.get("points"):
        total_fc = sum(p["forecast"] for p in forecast["points"])
        lo = sum(p["lower_80"] for p in forecast["points"])
        hi = sum(p["upper_80"] for p in forecast["points"])
        out.append(
            {
                "severity": "info",
                "title": f"Next {len(forecast['points'])} months: ~{sym}{total_fc:,.0f} gross ({sym}{lo:,.0f}-{sym}{hi:,.0f})",
                "detail": (
                    f"{forecast['method_reason']} Seasonality is not modelled, so if the Sep-Nov "
                    f"pattern repeats the true figure is likely to land in the upper half of that range."
                ),
                "metric": total_fc,
            }
        )

    return out
