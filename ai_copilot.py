import os
from datetime import datetime
import pandas as pd
import streamlit as st
from streamlit_autorefresh import st_autorefresh
import plotly.graph_objects as go
from angel_feed import angel_login, fetch_mtf_bundle
from news_radar import fetch_market_news

st.set_page_config(
    page_title="Auto Live MTF AI Trading Co-Pilot",
    page_icon="📈",
    layout="wide",
)

st_autorefresh(interval=60 * 1000, key="auto_refresh")

JOURNAL_FILE = "trade_journal.csv"

def load_journal():
    if os.path.exists(JOURNAL_FILE):
        return pd.read_csv(JOURNAL_FILE)
    return pd.DataFrame(
        columns=[
            "Date_Time",
            "Instrument",
            "Side",
            "Qty_LotSize",
            "Entry",
            "Exit",
            "PnL_INR",
            "Result",
            "Mistake_Tag",
            "Note",
        ]
    )

def save_journal(df):
    df.to_csv(JOURNAL_FILE, index=False)

@st.cache_resource(ttl=3600)
def init_angel():
    return angel_login()

@st.cache_data(ttl=300)
def get_cached_news(asset_name):
    return fetch_market_news(asset_name, max_items=6)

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
        st.info(f"🟢 Angel One: {status_msg}")
    else:
        st.error(f"🔴 {status_msg}")

    if st.button("🔄 Refresh All Data & News", use_container_width=True):
        st.cache_data.clear()

    st.divider()
    st.markdown("### 🛡️ Fixed 10-Point Risk Settings")
    capital = st.number_input("Total Capital (₹)", min_value=1000, value=15000, step=1000)
    risk_pct = st.slider("Per-Trade Risk Limit (%)", 0.25, 5.0, 0.75, 0.25)
    st.caption(f"Fixed SL: **10 Points** | Max Risk: **₹{capital * (risk_pct / 100):,.2f}**")

if smart_api is None:
    st.stop()

st.title("Auto Live MTF AI Trading Co-Pilot (v7)")
st.caption("MTF • Smart Money • Price Action • Option Chain OI • বাংলা মার্কেট নিউজ • Trade Journal")

with st.spinner("Live MTF, Smart Money, OI & বাংলা নিউজ load hochhe..."):
    data = fetch_mtf_bundle(smart_api, selected_asset)
    news_data = get_cached_news(selected_asset)

# ---- TOP HIGH-IMPACT NEWS ALERT BANNER ----
if news_data["ok"] and news_data["high_impact_count"] >= 2:
    st.error(
        f"🚨 **NEWS VOLATILITY ALERT ({news_data['high_impact_count']} High-Impact News):** "
        f"{news_data['summary']} বিস্তারিত দেখতে **'📰 বাংলা নিউজ ও ইম্প্যাক্ট'** ট্যাব খোলো।"
    )
elif news_data["ok"] and news_data["bias"] in ("BULLISH", "BEARISH"):
    st.warning(f"📰 **News Bias: {news_data['bias']}** — {news_data['summary']}")

# ---- MAIN TABS ----
tab_live, tab_smc, tab_news, tab_journal = st.tabs([
    "📊 Live Dashboard & Alerts",
    "🦈 Smart Money, PA & Writer OI",
    "📰 বাংলা নিউজ ও ইম্প্যাক্ট",
    "📓 Trade Journal & Notes",
])

with tab_live:
    score = 50 + sum(
        w if data[k]["trend"] == "BULLISH" else (-w if data[k]["trend"] == "BEARISH" else 0)
        for k, w in [("m5", 20), ("m15", 15), ("h1", 15)]
    )
    st.subheader(f"📊 Multi-Timeframe Live Status — {data['label']}")
    c1, c2, c3 = st.columns(3)
    for col, title, info in [
        (c1, "5 Min Trend", data["m5"]),
        (c2, "15 Min Trend", data["m15"]),
        (c3, "1 Hour Trend", data["h1"]),
    ]:
        with col:
            st.markdown(f"**{title}**")
            st.markdown(f"## {info['color']} {info['trend']}")
            st.caption(f"RSI: {info['rsi']} | Vol: {info['vol_ratio']}x | {info['pa']['pattern']}")
            st.write(f"Price: **₹{info['price']}** | VWAP: **₹{info['vwap']}**")

    st.divider()
    m1, m2 = st.columns([1.05, 1.35])
    with m1:
        fig = go.Figure(
            go.Indicator(
                mode="gauge+number",
                value=max(0, min(100, int(score))),
                title={"text": "<b>MTF Momentum Meter</b>", "font": {"size": 18}},
                number={"suffix": " / 100"},
                gauge={
                    "axis": {"range": [0, 100]},
                    "bar": {"color": "#111827"},
                    "steps": [
                        {"range": [0, 25], "color": "#ef4444"},
                        {"range": [25, 45], "color": "#f97316"},
                        {"range": [45, 55], "color": "#facc15"},
                        {"range": [55, 75], "color": "#84cc16"},
                        {"range": [75, 100], "color": "#22c55e"},
                    ],
                },
            )
        )
        fig.update_layout(height=270, margin=dict(l=20, r=20, t=45, b=
                                                  
