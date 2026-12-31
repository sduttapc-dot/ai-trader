import streamlit as st
from streamlit_autorefresh import st_autorefresh
import plotly.graph_objects as go
from angel_feed import angel_login, fetch_mtf_bundle

# Wide layout & title
st.set_page_config(
    page_title="Auto Live MTF AI Trading Co-Pilot",
    page_icon="📈",
    layout="wide",
)

# Proti 60 second-e auto refresh
st_autorefresh(interval=60 * 1000, key="auto_refresh")

# ---- ANGEL ONE LOGIN (Cached) ----
@st.cache_resource(ttl=3600)
def init_angel():
    return angel_login()

smart_api, status_msg = init_angel()

# ---- LEFT SIDEBAR (Ager Moton!) ----
with st.sidebar:
    st.markdown("### 📈 Select Market / Segment")
    selected_asset = st.selectbox(
        "Instrument",
        [
            "MCX CRUDEOILM (₹)",
            "MCX NATURALGAS (₹)",
            "NIFTY 50",
            "BANK NIFTY",
            "SENSEX",
        ],
    )

    if smart_api is not None:
        st.info(f"🟢 Angel One SmartAPI: {status_msg}")
    else:
        st.error(f"🔴 Login Error: {status_msg}")

    if st.button("🔄 Refresh All 3 Timeframes", use_container_width=True):
        st.cache_data.clear()

    st.divider()

    st.markdown("### 🛡️ Fixed 10-Point Risk Settings")
    capital = st.number_input(
        "Total Capital (₹)", min_value=1000, value=15000, step=1000
    )
    risk_pct = st.slider(
        "Per-Trade Risk Limit (%)", min_value=0.25, max_value=5.0, value=0.75, step=0.25
    )
    sl_points = 10
    max_risk_amt = capital * (risk_pct / 100)
    st.caption(f"Fixed Stop-Loss: **{sl_points} Points**")
    st.caption(f"Max Risk / Trade: **₹{max_risk_amt:,.2f}**")

# Stop if Angel One is not connected
if smart_api is None:
    st.error(f"Angel One connection error: {status_msg}")
    st.stop()

# ---- FETCH LIVE DATA ----
with st.spinner("Live MTF data load hochhe..."):
    data = fetch_mtf_bundle(smart_api, selected_asset)

# ---- HEADER ----
st.title("Auto Live MTF AI Trading Co-Pilot")
st.caption(
    "Multi-Timeframe Confirmation • Auto EMA/RSI/VWAP • Fixed 10-Point SL • Indian MCX (₹) + F&O"
)

# ---- MOMENTUM / SIGNAL METER CALCULATION (0 - 100) ----
def calculate_meter_score(mtf_data):
    score = 50.0
    weights = {"m5": 20, "m15": 15, "h1": 15}
    for key, w in weights.items():
        t = mtf_data[key]["trend"]
        if t == "BULLISH":
            score += w
        elif t == "BEARISH":
            score -= w
    return max(0, min(100, int(score)))

meter_score = calculate_meter_score(data)

# ---- MAIN STATUS: 3 COLUMNS SIDE-BY-SIDE ----
st.subheader(f"📊 Multi-Timeframe Live Status — {data['label']}")

col1, col2, col3 = st.columns(3)

for col, title, info in [
    (col1, "5 Min Trend", data["m5"]),
    (col2, "15 Min Trend", data["m15"]),
    (col3, "1 Hour Trend", data["h1"]),
]:
    with col:
        st.markdown(f"**{title}**")
        st.markdown(f"## {info['color']} {info['trend']}")
        st.markdown(
            f"<span style='background-color:#e6f4ea; color:#137333; padding:3px 8px; border-radius:6px; font-size:13px;'>↑ RSI: {info['rsi']} | Vol: {info['vol_ratio']}x</span>",
            unsafe_allow_html=True,
        )
        st.write("")
        st.write(f"Price: **₹{info['price']}** | VWAP: **₹{info['vwap']}**")

st.divider()

# ---- METER + SIGNAL SECTION (HOT LOOK!) ----
m_col1, m_col2 = st.columns([1.1, 1.3])

with m_col1:
    fig = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=meter_score,
            title={"text": "<b>MTF Momentum Meter</b>", "font": {"size": 18}},
            number={"suffix": " / 100", "font": {"size": 26}},
            gauge={
                "axis": {"range": [0, 100], "tickwidth": 1},
                "bar": {"color": "#111827", "thickness": 0.28},
                "steps": [
                    {"range": [0, 25], "color": "#ef4444"},    # Strong Sell
                    {"range": [25, 45], "color": "#f97316"},   # Sell
                    {"range": [45, 55], "color": "#facc15"},   # Neutral / Wait
                    {"range": [55, 75], "color": "#84cc16"},   # Buy
                    {"range": [75, 100], "color": "#22c55e"},  # Strong Buy
                ],
                "threshold": {
                    "line": {"color": "black", "width": 3},
                    "thickness": 0.75,
                    "value": meter_score,
                },
            },
        )
    )
    fig.update_layout(height=270, margin=dict(l=20, r=20, t=45, b=10))
    st.plotly_chart(fig, use_container_width=True)

with m_col2:
    st.subheader("🎯 Perfect Entry Confirmation Signal")
    trends = [data["m5"]["trend"], data["m15"]["trend"], data["h1"]["trend"]]

    if all(t == "BULLISH" for t in trends):
        st.success(
            "🟢 **STRONG BUY BIAS:** 5M, 15M ar 1H tinte-i ekshathe **BULLISH** aligned! Fixed 10-point SL diye pullback entry dekhte paro."
        )
    elif all(t == "BEARISH" for t in trends):
        st.error(
            "🔴 **STRONG SELL BIAS:** 5M, 15M ar 1H tinte-i ekshathe **BEARISH** aligned! Fixed 10-point SL diye pullback entry dekhte paro."
        )
    else:
        st.info(
            "🟡 **WAIT / NO CLEAR SETUP:** Tinte timeframe ekshathe aligned noy (sideways/mixed). Capital bachan ar perfect alignment-er wait korun."
        )

    st.markdown("#### 🕒 First Candle (9:15 – 9:30 AM) Opening Range")
    if data["orb_high"] is not None and data["orb_low"] is not None:
        o1, o2 = st.columns(2)
        o1.metric("ORB High", f"₹{data['orb_high']}")
        o2.metric("ORB Low", f"₹{data['orb_low']}")
    else:
        st.info("ORB High/Low data ei somoy available nei.")
