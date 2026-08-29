# SALES-DASHBOARD — Ledger Revenue Intelligence

Turns one year of line-level retail transactions (`data.csv`, the UCI Online
Retail export — a UK online homewares & gift wholesaler, Dec 2010 – Dec 2011)
into decision-ready analytics, served by a FastAPI backend with a responsive
vanilla-JS dashboard.

## Run locally

```
python -m venv .venv && .venv\Scripts\activate      # Windows
pip install -r requirements.txt
python -m uvicorn fastapi_app:app --reload

Dashboard : http://127.0.0.1:8000/
API docs  : http://127.0.0.1:8000/docs
```

## Run with Docker

```
docker build -t revenue-intelligence .
docker run --rm -p 8000:8000 revenue-intelligence
```

The image bakes a pre-cleaned data cache at build time, so the container is
healthy in ~4 s (vs ~13 s to clean the CSV live) and settles at ~270 MB RAM.

## Deploy (free tiers)

### Not Vercel

Vercel runs Python as **serverless functions**, which is the wrong shape here:

- The service loads the 44 MB CSV once and keeps the cleaned frames plus
  memoised analytics warm in a long-lived process. Serverless discards that
  between invocations and pays the load cost on every cold start.
- The dependency set (`pandas` + `numpy` + `scipy` + `statsmodels`) is ~900 MB
  unzipped — far over Vercel's 250 MB function bundle limit.
- A cold request would spend its whole function timeout just loading data.

Use a platform that runs a persistent container instead.

### Render (recommended — `render.yaml` included)

1. Push this repo to GitHub.
2. Render dashboard → **New + → Blueprint** → pick the repo → **Apply**.
3. It builds the `Dockerfile`, provisions a free web service, and health-checks
   `/api/health`.

Free plan: 512 MB RAM, sleeps after 15 min idle (~1 min to wake the first
request after that). To enable `POST /api/admin/refresh`, set `ADMIN_TOKEN` in
the service's Environment tab.

### Hugging Face Spaces (Docker SDK)

Best if Render's 512 MB ever feels tight — the free CPU tier has 16 GB RAM.
Create a **Docker** Space, push this repo, and add to the Space `README.md`
front-matter: `app_port: 8000`.

### Fly.io

`fly launch` (it detects the `Dockerfile`), pick a 512 MB machine, and set
`min_machines_running = 0` in `fly.toml` to scale to zero within the free
allowance.

---

## 1. What the dataset actually contains

| Fact | Value | Consequence for the product |
|---|---|---|
| Raw rows | 541,909 | — |
| Exact duplicate rows | 5,268 | dropped |
| Rows with no `CustomerID` | 135,080 (24.9%) | kept as **guest** revenue (≈15% of sales); excluded from RFM |
| Cancellation invoices (`C`-prefix) / negative qty | 8,670 product lines | **netted** into revenue, not discarded |
| `UnitPrice <= 0` | ~2,500 | manual adjustments / debt — removed from product economics |
| Non-product stock codes | `POST`, `DOT`, `M`, `D`, `S`, `CRUK`, `AMAZONFEE`, `PADS`, `BANK CHARGES`, `DCGS*`, gift vouchers, … | removed via "code contains no digit" (broader & case-insensitive than a hand-kept list) |
| Date span | 2010-12-01 → **2011-12-09** | only **12 complete months**; Dec 2011 is 29% elapsed |
| Countries | 38, but United Kingdom = 85% of revenue | domestic vs a thin band of high-AOV export accounts |

**Headline economics after cleaning:** gross £10.25M − returns £0.48M (4.6%) =
**net £9.78M**. Revenue is highly concentrated: the top 10% of identified
customers drive ~61% of revenue; the top 20% of SKUs drive ~79%.

## 2. What the shipped model was

`sales_forecast_model.pkl` is a Holt-Winters `ExponentialSmoothing(trend="add",
seasonal=None)` fit on **13 monthly totals** (partial months included).

Introspecting it: `smoothing_level ≈ 1.5e-8`, `smoothing_trend ≈ 3e-10` — both
optimised to ~zero. The model had collapsed to a **pure deterministic straight
line**, `level + k·33,205`, that never updates from observed data and
extrapolates a permanent boom. On a rolling-origin backtest it scored **~38%
MAPE at 3 months and 125% at 1 month — worse than a naive last-value forecast**,
largely because (a) the partial Dec 2011 month was treated as a real collapse
and (b) a 13-point line through the Sep–Nov Q4 ramp has nowhere to go but up.

## 3. What the backend does now

`backend/` package, environment-driven config, structured logging, CORS + GZip,
data loaded and cleaned once at startup and memoised (`backend/store.py`).

### Forecasting (`backend/forecasting.py`) — honest, not confident

- The trailing **partial month is excluded** from fitting.
- Five transparent candidates (`naive`, `drift`, `moving_average_3m`, `mean`,
  `damped_holt`) are run through a **one-step expanding-window backtest**; the
  lowest-MAPE model is chosen. On this data `drift` wins at **11.6% MAPE** vs
  12.1% naive; the trend/HW models lose badly — and the API says so.
- An **80% interval** is derived from the chosen model's backtest residuals and
  widened with √horizon.
- Every response carries `backtest` (all model scores), `method_reason`, and
  `caveats` (no seasonality possible with <24 months, expected error, etc.).

### Analytics (`backend/analytics.py`) — biased toward decisions

| Endpoint | Insight it produces |
|---|---|
| `GET /api/overview` | gross→returns→net **revenue bridge**, KPIs with **prior-month deltas**, revenue concentration, full cleaning audit |
| `GET /api/revenue/monthly` | gross / returns / net / order count per month, partial-month flagged |
| `GET /api/forecast?months=` | see above |
| `GET /api/customers/segments` | RFM segments sorted by revenue carried, **£ revenue at risk** (£1.05M across 695 quiet high-value customers), a one-line action per segment |
| `GET /api/products/top` | revenue Pareto (top 20% SKUs = 79%) |
| `GET /api/products/trending` | SKUs gaining / losing momentum: latest complete month vs prior-3-month average |
| `GET /api/products/returns` | return value by SKU + return-rate vs its own sales — surfaces that one bulk-order reversal is ~35% of all returns |
| `GET /api/geography` | revenue, AOV and customer count by market; Netherlands / Australia order at ~6× domestic AOV |
| `GET /api/patterns` | revenue by weekday and hour; flags the non-trading day (Saturday) and the 10:00–15:00 peak |
| `GET /api/insights` | the above, written as ranked plain-language findings |
| `GET /api/health` | readiness, data span, version |
| `POST /api/admin/refresh` | re-read `data.csv` and recompute; **disabled unless `ADMIN_TOKEN` is set**, then requires the `X-Admin-Token` header |

### Configuration (env vars, see `backend/config.py`)

`DATA_PATH`, `DATA_ENCODING`, `CORS_ALLOW_ORIGINS`, `ADMIN_TOKEN`,
`ENVIRONMENT`, `LOG_LEVEL`, `FORECAST_DEFAULT_MONTHS`, `FORECAST_MAX_MONTHS`, …

## 4. Frontend (`frontend/`)

Static `index.html` + `styles.css` + `app.js`, served by the same app. No build
step, no chart library, no CDN dependency — every chart is hand-rolled inline
SVG (`app.js`). Dark "desk" ground with paper ledger sheets, mono figures, one
signal-green accent, aged gold reserved for the forecast (uncertain) layer. The
signature element is the **revenue bridge waterfall** on the overview sheet:
gross → returns → net → next-quarter projection with its confidence whisker.
Responsive to mobile; respects `prefers-reduced-motion`; keyboard-focusable nav.

## 5. Files

```
fastapi_app.py         app factory, middleware, static mount, startup warm-up
backend/
  config.py            env-driven settings
  pipeline.py          CSV -> tidy frames + cleaning audit + partial-month facts + clean cache
  forecasting.py       backtested model selection + intervals
  analytics.py         KPIs, RFM, Pareto, momentum, geography, patterns, insights
  store.py             load-once + memoise + guarded refresh
  schemas.py           Pydantic response contracts (shown in /docs)
  api.py               routers
frontend/              dashboard (index.html, styles.css, app.js)
scripts/build_cache.py builds the pre-cleaned pickle (run at Docker build time)
Dockerfile             single-container image (Render / Fly / HF Spaces / Railway)
render.yaml            Render blueprint
app.py                 legacy Streamlit dashboard (superseded; kept for reference)
sales_forecast_model.pkl   legacy artifact; no longer used by the API
```
