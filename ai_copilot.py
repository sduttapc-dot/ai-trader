import streamlit as st
from streamlit_autorefresh import st_autorefresh
import plotly.graph_objects as go
from angel_feed import angel_login, fetch_mtf_bundle

st.set_page_config(
    page_title="Auto Live MTF AI Trading Co-Pilot",
    page_icon="📈",
    layout="wide",
)

st_autorefresh(interval=60 * 1000, key="auto_refresh")

@st.cache_resource(ttl=3600)
def init_angel():
    return angel_login()

smart_api, status_msg = init_angel()

# ---- LEFT SIDEBAR ----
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
    capital = st.number_input("Total Capital (₹)", min_value=1000, value=15000, step=1000)
    risk_pct = st.slider("Per-Trade Risk Limit (%)", min_value=0.25, max_value=5.0, value=0.75, step=0.25)
    max_risk_amt = capital * (risk_pct / 100)
    st.caption("Fixed Stop-Loss: **10 Points**")
    st.caption(f"Max Risk / Trade: **₹{max_risk_amt:,.2f}**")

if smart_api is None:
    st.error(f"Angel One connection error: {status_msg}")
    st.stop()

with st.spinner("Live MTF, Pullback & S/R data load hochhe..."):
    data = fetch_mtf_bundle(smart_api, selected_asset)

st.title("Auto Live MTF AI Trading Co-Pilot")
st.caption("MTF Trend • Pullback Indicator • Live Support/Resistance • Fixed 10-Point SL • Indian MCX (₹)")

def calculate_meter_score(mtf_data):
    score = 50.0
    for key, w in [("m5", 20), ("m15", 15), ("h1", 15)]:
        t = mtf_data[key]["trend"]
        if t == "BULLISH":
            score += w
        elif t == "BEARISH":
            score -= w
    return max(0, min(100, int(score)))

meter_score = calculate_meter_score(data)

# ---- 3-COLUMN MTF STATUS ----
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

# ---- METER + PULLBACK INDICATOR ----
m_col1, m_col2 = st.columns([1.05, 1.35])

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
                    {"range": [0, 25], "color": "#ef4444"},
                    {"range": [25, 45], "color": "#f97316"},
                    {"range": [45, 55], "color": "#facc15"},
                    {"range": [55, 75], "color": "#84cc16"},
                    {"range": [75, 100], "color": "#22c55e"},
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
    st.subheader("🎯 Pullback Entry Indicator (5M EMA 9 / 21)")
    pb = data["pullback"]
    if pb["status"] == "PULLBACK READY":
        st.success(f"**{pb['badge']}**\n\n{pb['reason']}")
    elif pb["status"] == "OVEREXTENDED":
        st.warning(f"**{pb['badge']}**\n\n{pb['reason']}")
    else:
        st.info(f"**{pb['badge']}**\n\n{pb['reason']}")

    p1, p2, p3 = st.columns(3)
    p1.metric("Current Price", f"₹{data['m5']['price']}")
    p2.metric("Ideal Zone Low", f"₹{pb['zone_low']}")
    p3.metric("Ideal Zone High", f"₹{pb['zone_high']}")

st.divider()

# ---- SUPPORT & RESISTANCE + ORB ----
st.subheader("🧱 Live Support & Resistance (15M Swing Levels)")
sr = data["sr"]
s1, s2, s3, s4 = st.columns(4)
s1.metric("🔴 Resistance 2 (R2)", f"₹{sr['r2']}")
s2.metric("🟠 Resistance 1 (R1)", f"₹{sr['r1']}")
s3.metric("🟢 Support 1 (S1)", f"₹{sr['s1']}")
s4.metric("🔵 Support 2 (S2)", f"₹{sr['s2']}")

st.markdown("#### 🕒 First Candle (9:15 – 9:30 AM) Opening Range")
if data["orb_high"] is not None and data["orb_low"] is not None:
    o1, o2 = st.columns(2)
    o1.metric("ORB High", f"₹{data['orb_high']}")
    o2.metric("ORB Low", f"₹{data['orb_low']}")
else:
    st.info("ORB High/Low data ei somoy available nei.")
