import streamlit as st
from streamlit_autorefresh import st_autorefresh
from angel_feed import angel_login, fetch_mtf_bundle

st.set_page_config(page_title="AI Trading Co-Pilot", layout="centered")

# Proti 60 second-e auto refresh
st_autorefresh(interval=60 * 1000, key="auto_refresh")

st.title("📈 AI Trading Co-Pilot")

# Angel One login (cached so bar bar login na kore)
@st.cache_resource(ttl=3600)
def init_angel():
    return angel_login()

smart_api, status_msg = init_angel()

if smart_api is None:
    st.error(f"Angel One connection error: {status_msg}")
    st.stop()
else:
    st.caption(f"🟢 Angel One SmartAPI: {status_msg}")

# Asset Dropdown (Indian MCX Rupees!)
selected_asset = st.selectbox(
    "Market select koro",
    [
        "MCX CRUDEOILM (₹)",
        "MCX NATURALGAS (₹)",
        "NIFTY 50",
        "BANK NIFTY",
        "SENSEX",
    ],
)

if st.button("🔄 Refresh Data"):
    st.cache_data.clear()

with st.spinner("Live data load hochhe..."):
    data = fetch_mtf_bundle(smart_api, selected_asset)

st.subheader(f"📊 Multi-Timeframe Live Status — {data['label']}")

for title, info in [
    ("5 Min Trend", data["m5"]),
    ("15 Min Trend", data["m15"]),
    ("1 Hour Trend", data["h1"]),
]:
    st.markdown(f"**{title}**")
    st.markdown(f"## {info['color']} {info['trend']}")
    st.caption(f"↑ RSI: {info['rsi']} | Vol: {info['vol_ratio']}x")
    st.write(f"Price: **₹{info['price']}** | VWAP: **₹{info['vwap']}**")
    st.divider()

# Opening Range Breakout (ORB)
st.subheader("🕒 First Candle (Opening Range)")
if data["orb_high"] is not None and data["orb_low"] is not None:
    col1, col2 = st.columns(2)
    col1.metric("ORB High", f"₹{data['orb_high']}")
    col2.metric("ORB Low", f"₹{data['orb_low']}")
else:
    st.info("ORB High/Low data ei somoy available nei.")

# Simple Final Signal
trends = [data["m5"]["trend"], data["m15"]["trend"], data["h1"]["trend"]]
if all(t == "BULLISH" for t in trends):
    st.success("🚀 **STRONG BUY BIAS** — 5M, 15M ar 1H tinte-i BULLISH!")
elif all(t == "BEARISH" for t in trends):
    st.error("🔻 **STRONG SELL BIAS** — 5M, 15M ar 1H tinte-i BEARISH!")
else:
    st.warning("⏳ **WAIT / NO TRADE** — Sob timeframe ek-i dike nei.")
