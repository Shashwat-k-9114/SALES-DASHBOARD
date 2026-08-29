import streamlit as st
import pandas as pd
import matplotlib.pyplot as plt
import plotly.express as px
import plotly.graph_objects as go
from statsmodels.tsa.holtwinters import ExponentialSmoothing

st.set_page_config(page_title="Sales Analytics Dashboard", layout="wide", page_icon="📒")

# ----------------------------------------------------------------
# CUSTOM STYLING — "ledger" theme: serif headings, mono numbers,
# amber-accented metric cards on a warm paper background.
# ----------------------------------------------------------------
st.markdown("""
<link href="https://fonts.googleapis.com/css2?family=Fraunces:wght@500;700&family=Inter:wght@400;500;600&family=IBM+Plex+Mono:wght@500;600&display=swap" rel="stylesheet">
<style>
    html, body, [class*="css"] {
        font-family: 'Inter', sans-serif;
    }
    h1, h2, h3 {
        font-family: 'Fraunces', serif !important;
        color: #1C2B33 !important;
        font-weight: 700 !important;
    }
    h1 {
        border-bottom: 3px solid #D9A441;
        padding-bottom: 0.4rem;
        margin-bottom: 1.5rem !important;
    }
    /* Metric cards */
    div[data-testid="stMetric"] {
        background: #FFFFFF;
        border-left: 4px solid #D9A441;
        border-radius: 6px;
        padding: 1rem 1.2rem;
        box-shadow: 0 1px 3px rgba(28,43,51,0.08);
    }
    div[data-testid="stMetricValue"] {
        font-family: 'IBM Plex Mono', monospace !important;
        color: #2D6A5F !important;
    }
    div[data-testid="stMetricLabel"] {
        font-family: 'Inter', sans-serif !important;
        color: #6B6459 !important;
        text-transform: uppercase;
        font-size: 0.75rem !important;
        letter-spacing: 0.05em;
    }
    /* Sidebar */
    section[data-testid="stSidebar"] {
        background-color: #1C2B33;
    }
    section[data-testid="stSidebar"] * {
        color: #FAF7F2 !important;
    }
    /* Dividers */
    hr {
        border-color: #E5DCC9 !important;
    }
    /* Dataframe corners */
    div[data-testid="stDataFrame"] {
        border-radius: 6px;
        overflow: hidden;
    }
</style>
""", unsafe_allow_html=True)

# ----------------------------------------------------------------
# 1. LOAD + CLEAN DATA  (cached so it only runs once per session)
# ----------------------------------------------------------------
NON_PRODUCT_CODES = ["POST", "DOT", "M", "BANK CHARGES", "AMAZONFEE", "CRUK", "D", "S", "PADS"]

@st.cache_data
def load_and_clean(path):
    df = pd.read_csv(path, encoding="latin1")
    df = df.drop_duplicates()
    df = df.dropna(subset=["Description", "CustomerID"])

    df["Sales"] = df["Quantity"] * df["UnitPrice"]
    df["IsReturn"] = df["Quantity"] < 0
    df["IsProduct"] = ~df["StockCode"].isin(NON_PRODUCT_CODES)

    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"], format="mixed", errors="coerce")
    df["CustomerID"] = df["CustomerID"].astype(int)

    # keep only real product sales, drop returns (mirrors the notebook)
    df = df[df["IsProduct"] & ~df["IsReturn"]].copy()
    df["Month"] = df["InvoiceDate"].dt.to_period("M").astype(str)
    df["Weekday"] = df["InvoiceDate"].dt.day_name()
    return df

DATA_PATH = "data.csv"  # replace with your file name in the repo
df = load_and_clean(DATA_PATH)

# Shared palette so every chart matches the ledger theme
LEDGER_COLORS = ["#2D6A5F", "#D9A441", "#1C2B33", "#8FA6A0", "#B5762C", "#5C7C74"]
PLOTLY_LAYOUT = dict(
    font_family="Inter, sans-serif",
    title_font_family="Fraunces, serif",
    title_font_color="#1C2B33",
    plot_bgcolor="#FFFFFF",
    paper_bgcolor="rgba(0,0,0,0)",
    margin=dict(t=50, l=10, r=10, b=10),
)

# ----------------------------------------------------------------
# 2. SIDEBAR FILTERS
# ----------------------------------------------------------------
st.sidebar.header("Filters")

countries = st.sidebar.multiselect(
    "Country", options=sorted(df["Country"].unique()), default=None
)
date_min, date_max = df["InvoiceDate"].min(), df["InvoiceDate"].max()
date_range = st.sidebar.date_input("Date range", (date_min, date_max))

filtered = df.copy()
if countries:
    filtered = filtered[filtered["Country"].isin(countries)]
if len(date_range) == 2:
    start, end = pd.Timestamp(date_range[0]), pd.Timestamp(date_range[1])
    filtered = filtered[(filtered["InvoiceDate"] >= start) & (filtered["InvoiceDate"] <= end)]

# ----------------------------------------------------------------
# 3. HEADLINE METRICS
# ----------------------------------------------------------------
st.title("📊 Sales Analytics Dashboard")

col1, col2, col3, col4 = st.columns(4)
col1.metric("Total Sales", f"£{filtered['Sales'].sum():,.0f}")
col2.metric("Avg Sale", f"£{filtered['Sales'].mean():,.2f}")
col3.metric("Orders", f"{filtered['InvoiceNo'].nunique():,}")
col4.metric("Customers", f"{filtered['CustomerID'].nunique():,}")

st.divider()

# ----------------------------------------------------------------
# 4. COUNTRY-WISE SALES
# ----------------------------------------------------------------
st.header("Sales by Country")
country_sales = filtered.groupby("Country")["Sales"].sum().sort_values(ascending=False).head(10)
fig = px.bar(country_sales, x=country_sales.index, y=country_sales.values,
             labels={"x": "Country", "y": "Sales"}, title="Top 10 Countries by Sales",
             color_discrete_sequence=[LEDGER_COLORS[0]])
fig.update_layout(**PLOTLY_LAYOUT)
st.plotly_chart(fig, width="stretch")

# ----------------------------------------------------------------
# 5. MONTHLY SALES TREND
# ----------------------------------------------------------------
st.header("Monthly Sales Trend")
monthly_sales = filtered.groupby("Month")["Sales"].sum()
fig2 = px.line(monthly_sales, x=monthly_sales.index, y=monthly_sales.values,
               markers=True, labels={"x": "Month", "y": "Sales"},
               color_discrete_sequence=[LEDGER_COLORS[1]])
fig2.update_traces(line_width=3, marker_size=8)
fig2.update_layout(**PLOTLY_LAYOUT)
st.plotly_chart(fig2, width="stretch")

# ----------------------------------------------------------------
# 5b. SALES FORECASTING
# ----------------------------------------------------------------
st.header("Sales Forecast")

n_periods = len(monthly_sales)

if n_periods < 6:
    st.info("Need at least 6 months of data to generate a reliable forecast.")
else:
    forecast_months = st.slider("Months to forecast ahead", min_value=1, max_value=12, value=3)

    # Use monthly sales as a clean time series indexed by period
    ts = monthly_sales.copy()
    ts.index = pd.PeriodIndex(ts.index, freq="M").to_timestamp()

    # Seasonal component only makes sense with 2+ full years of data
    use_seasonal = n_periods >= 24

    try:
        if use_seasonal:
            model = ExponentialSmoothing(
                ts, trend="add", seasonal="add", seasonal_periods=12
            ).fit()
        else:
            model = ExponentialSmoothing(ts, trend="add", seasonal=None).fit()

        forecast_values = model.forecast(forecast_months)
        forecast_index = pd.date_range(
            start=ts.index[-1] + pd.DateOffset(months=1), periods=forecast_months, freq="MS"
        )

        fig_fc = go.Figure()
        fig_fc.add_trace(go.Scatter(
            x=ts.index, y=ts.values, mode="lines+markers", name="Actual",
            line=dict(color=LEDGER_COLORS[0], width=3),
        ))
        fig_fc.add_trace(go.Scatter(
            x=forecast_index, y=forecast_values.values, mode="lines+markers", name="Forecast",
            line=dict(color=LEDGER_COLORS[1], width=3, dash="dash"),
        ))
        fig_fc.update_layout(
            **PLOTLY_LAYOUT, title=f"Actual vs Forecasted Sales (next {forecast_months} months)",
            xaxis_title="Month", yaxis_title="Sales",
        )
        st.plotly_chart(fig_fc, width="stretch")

        fc_col1, fc_col2 = st.columns(2)
        fc_col1.metric(f"Forecasted total (next {forecast_months} mo.)", f"£{forecast_values.sum():,.0f}")
        fc_col2.metric("Avg forecasted monthly sales", f"£{forecast_values.mean():,.0f}")

        with st.expander("View forecast numbers"):
            fc_table = pd.DataFrame({
                "Month": forecast_index.strftime("%b %Y"),
                "Forecasted Sales": forecast_values.values.round(2),
            })
            st.dataframe(fc_table, width="stretch")

        st.caption(
            "Forecast uses Holt-Winters Exponential Smoothing on total monthly sales. "
            "It captures overall trend" + (" and yearly seasonality" if use_seasonal else "")
            + ", but does not account for external factors like promotions, holidays, or market changes."
        )
    except Exception as e:
        st.warning(f"Could not generate forecast: {e}")

# ----------------------------------------------------------------
# 6. TOP CUSTOMERS
# ----------------------------------------------------------------
st.header("Top 10 Customers by Spend")
top_customers = filtered.groupby("CustomerID")["Sales"].sum().sort_values(ascending=False).head(10)
fig3 = px.bar(top_customers, x=top_customers.index.astype(str), y=top_customers.values,
              labels={"x": "Customer ID", "y": "Total Sales"},
              color_discrete_sequence=[LEDGER_COLORS[0]])
fig3.update_layout(**PLOTLY_LAYOUT)
st.plotly_chart(fig3, width="stretch")

# ----------------------------------------------------------------
# 7. TOP PRODUCTS
# ----------------------------------------------------------------
st.header("Top 10 Best-Selling Products")
top_selling = filtered["StockCode"].value_counts().head(10)
name_map = filtered.groupby("StockCode")["Description"].first()
top_selling_names = name_map[top_selling.index]
fig4 = px.bar(x=top_selling.values, y=top_selling_names.values, orientation="h",
              labels={"x": "Times Sold", "y": "Product"},
              color_discrete_sequence=[LEDGER_COLORS[1]])
fig4.update_yaxes(autorange="reversed")
fig4.update_layout(**PLOTLY_LAYOUT)
st.plotly_chart(fig4, width="stretch")

# ----------------------------------------------------------------
# 8. SALES BY WEEKDAY
# ----------------------------------------------------------------
st.header("Sales by Weekday")
day_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
weekday_sales = filtered.groupby("Weekday")["Sales"].sum().reindex(day_order)
fig5 = px.bar(weekday_sales, x=weekday_sales.index, y=weekday_sales.values,
              color_discrete_sequence=[LEDGER_COLORS[0]])
fig5.update_layout(**PLOTLY_LAYOUT)
st.plotly_chart(fig5, width="stretch")

# ----------------------------------------------------------------
# 9. RFM SEGMENTATION
# ----------------------------------------------------------------
st.header("Customer Segmentation (RFM)")

snapshot_date = filtered["InvoiceDate"].max()
rfm = filtered.groupby("CustomerID").agg(
    Recency=("InvoiceDate", lambda x: (snapshot_date - x.max()).days),
    Frequency=("InvoiceNo", "nunique"),
    Monetary=("Sales", "sum"),
)

rfm["R_score"] = pd.qcut(rfm["Recency"], 5, labels=[5, 4, 3, 2, 1])
rfm["F_score"] = pd.qcut(rfm["Frequency"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5])
rfm["M_score"] = pd.qcut(rfm["Monetary"].rank(method="first"), 5, labels=[1, 2, 3, 4, 5])

def customer_segment(row):
    R, F, M = int(row["R_score"]), int(row["F_score"]), int(row["M_score"])
    if R >= 4 and F >= 4 and M >= 4:
        return "Champions"
    elif R >= 3 and F >= 4:
        return "Loyal Customers"
    elif R >= 4 and F <= 2:
        return "New Customers"
    elif R <= 2 and M >= 4:
        return "At Risk (High Value)"
    else:
        return "Others"

rfm["Segment"] = rfm.apply(customer_segment, axis=1)

seg_col1, seg_col2 = st.columns(2)
with seg_col1:
    seg_counts = rfm["Segment"].value_counts()
    fig6 = px.bar(seg_counts, x=seg_counts.index, y=seg_counts.values, title="Customers by Segment",
                  color=seg_counts.index, color_discrete_sequence=LEDGER_COLORS)
    fig6.update_layout(**PLOTLY_LAYOUT, showlegend=False)
    st.plotly_chart(fig6, width="stretch")

with seg_col2:
    seg_rev = rfm.groupby("Segment")["Monetary"].sum().sort_values(ascending=False)
    fig7 = px.bar(seg_rev, x=seg_rev.index, y=seg_rev.values, title="Revenue by Segment",
                  color=seg_rev.index, color_discrete_sequence=LEDGER_COLORS)
    fig7.update_layout(**PLOTLY_LAYOUT, showlegend=False)
    st.plotly_chart(fig7, width="stretch")

st.subheader("Segment Summary")
segment_summary = rfm.groupby("Segment").agg(
    Avg_Recency=("Recency", "mean"),
    Avg_Frequency=("Frequency", "mean"),
    Avg_Monetary=("Monetary", "mean"),
    Customer_Count=("Segment", "count"),
    Total_Revenue=("Monetary", "sum"),
).round(2).sort_values("Total_Revenue", ascending=False)
st.dataframe(segment_summary, width="stretch")

with st.expander("View raw RFM table"):
    st.dataframe(rfm, width="stretch")
