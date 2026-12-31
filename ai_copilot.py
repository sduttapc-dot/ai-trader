import os
import datetime
import pandas as pd
import streamlit as st
import yfinance as yf
from dotenv import load_dotenv
from streamlit_autorefresh import st_autorefresh
import google.generativeai as genai
from angel_feed import get_angel_session, fetch_angel_candles

# Load API Key from .env file
load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

st.set_page_config(page_title="Angel One Live AI Trading Co-Pilot", page_icon="🤖", layout="wide")

st.title("🤖 Auto Live AI Trading Co-Pilot (Angel One + 9:15–9:30 ORB + MTF)")
st.caption("Angel One Real-Time Feed • 5M/15M/1H MTF • Auto-Refresh • Fixed 10-Point SL")

if not GEMINI_API_KEY:
    st.error("⚠️ Tomar `.env` file-e `GEMINI_API_KEY` paoa jayni. Age `.env` check koro!")
    st.stop()

genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel("gemini-3.5-flash-lite")

INSTRUMENTS = {
    "NIFTY 50 (F&O)": {
        "exchange": "NSE", "token": "99926000", "yf": "^NSEI",
        "type": "F&O", "lot": 75, "note": "Angel One NSE Live Index"
    },
    "BANK NIFTY (F&O)": {
        "exchange": "NSE", "token": "99926009", "yf": "^NSEBANK",
        "type": "F&O", "lot": 30, "note": "Angel One NSE Live Index"
    },
    "SENSEX (F&O)": {
        "exchange": "BSE", "token": "99919000", "yf": "^BSESN",
        "type": "F&O", "lot": 20, "note": "Angel One BSE Live Index"
    },
    "Crude Oil (Global/WTI)": {
        "exchange": "MCX", "token": "", "yf": "CL=F",
        "type": "Commodity", "lot": 10, "note": "WTI Futures (Fallback via yfinance)"
    },
    "Natural Gas (Global)": {
        "exchange": "MCX", "token": "", "yf": "NG=F",
        "type": "Commodity", "lot": 250, "note": "US Natural Gas Futures (Fallback via yfinance)"
    },
}

# --- ANGEL ONE SESSION (CACHED) ---
@st.cache_resource(ttl=3600)
def init_angel():
    return get_angel_session()

def calc_rsi(series, period=14):
    delta = series.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss.replace(0, 1e-10)
    return 100 - (100 / (1 + rs))

@st.cache_data(ttl=55)
def fetch_yf_data(ticker, interval, period):
    try:
        df = yf.Ticker(ticker).history(period=period, interval=interval)
        if df is None or df.empty or len(df) < 25:
            return pd.DataFrame()
        df["EMA5"] = df["Close"].ewm(span=5, adjust=False).mean()
        df["EMA20"] = df["Close"].ewm(span=20, adjust=False).mean()
        df["EMA50"] = df["Close"].ewm(span=50, adjust=False).mean()
        df["RSI"] = calc_rsi(df["Close"], 14)
        tp = (df["High"] + df["Low"] + df["Close"]) / 3
        df["VWAP"] = (tp * df["Volume"]).cumsum() / df["Volume"].replace(0, 1).cumsum()
        df["VolMA20"] = df["Volume"].rolling(20).mean()
        return df
    except Exception:
        return pd.DataFrame()

def get_tf_status(df):
    if df.empty:
        return "NO DATA", 0.0, 50.0, 0.0, 1.0
    last = df.iloc[-1]
    price = float(last["Close"])
    ema5 = float(last["EMA5"])
    ema20 = float(last["EMA20"])
    vwap = float(last["VWAP"])
    rsi = float(last["RSI"]) if pd.notna(last["RSI"]) else 50.0
    vol = float(last["Volume"])
    vol_ma = float(last["VolMA20"]) if pd.notna(last["VolMA20"]) and last["VolMA20"] > 0 else vol
    vol_ratio = vol / vol_ma if vol_ma > 0 else 1.0

    if price > ema20 and ema5 >= ema20 and rsi >= 50:
        trend = "BULLISH"
    elif price < ema20 and ema5 <= ema20 and rsi <= 50:
        trend = "BEARISH"
    else:
        trend = "SIDEWAYS"
    return trend, price, rsi, vwap, vol_ratio

def get_orb_915_930(df_15m):
    if df_15m.empty:
        return None, None, "NO DATA"
    try:
        idx = df_15m.index
        idx_ist = idx.tz_convert("Asia/Kolkata") if idx.tz is not None else idx
        today_date = idx_ist[-1].date()
        today_df = df_15m[idx_ist.date == today_date].copy()
        if today_df.empty:
            return None, None, "NO DATA"
        first_candle = today_df.iloc[0]
        orb_high = float(first_candle["High"])
        orb_low = float(first_candle["Low"])
        curr_price = float(today_df.iloc[-1]["Close"])

        if curr_price > orb_high:
            status = "BREAKOUT ABOVE"
        elif curr_price < orb_low:
            status = "BREAKDOWN BELOW"
        else:
            status = "INSIDE RANGE"
        return orb_high, orb_low, status
    except Exception:
        return None, None, "NO DATA"

def show_tf_card(col, label, trend, price, rsi, vwap, vol_ratio):
    color = "🟢" if trend == "BULLISH" else ("🔴" if trend == "BEARISH" else "🟡")
    col.metric(f"{label} Trend", f"{color} {trend}", f"RSI: {rsi:.1f} | Vol: {vol_ratio:.2f}x")
    col.caption(f"Price: {price:.2f} | VWAP: {vwap:.2f}")

# --- SIDEBAR ---
st.sidebar.header("📈 Select Market / Segment")
selected_name = st.sidebar.selectbox("Instrument", list(INSTRUMENTS.keys()))
inst = INSTRUMENTS[selected_name]
st.sidebar.caption(f"ℹ️ {inst['note']}")

# --- DATA SOURCE ---
st.sidebar.markdown("---")
st.sidebar.header("📡 Live Data Feed")
use_angel = st.sidebar.toggle("Use Angel One Live Feed", value=True)
angel_api, angel_msg = (None, "Disabled")
if use_angel:
    angel_api, angel_msg = init_angel()
    if angel_api:
        st.sidebar.success("🟢 Angel One Connected")
    else:
        st.sidebar.warning(f"⚠️ Angel One Error: {angel_msg}")

# --- 9:15–9:30 ORB LOCK ---
st.sidebar.markdown("---")
st.sidebar.header("🕘 9:15–9:30 ORB Filter")
orb_lock_on = st.sidebar.toggle("Enforce 9:30 AM Trade Lock", value=True)

# --- AUTO-REFRESH CONTROLS ---
st.sidebar.markdown("---")
st.sidebar.header("⏱️ Auto-Refresh Settings")
auto_on = st.sidebar.toggle("Enable Auto-Refresh", value=True)
refresh_sec = st.sidebar.selectbox("Refresh Every", [30, 60, 120, 300], index=1, format_func=lambda x: f"{x} seconds")

if auto_on:
    st_autorefresh(interval=refresh_sec * 1000, key="mtf_auto_refresh")
    st.sidebar.success(f"🟢 Live Auto-Refresh ON ({refresh_sec}s)")

if st.sidebar.button("🔄 Manual Refresh Now", use_container_width=True):
    st.cache_data.clear()

now_ist = datetime.datetime.now()
now_time_str = now_ist.strftime("%I:%M:%S %p")
current_hhmm = (now_ist.hour, now_ist.minute)
is_before_930 = (9, 0) <= current_hhmm < (9, 30)

st.caption(f"🕒 **Last Updated:** {now_time_str} IST")

st.sidebar.markdown("---")
st.sidebar.header("🛡️ Fixed 10-Point Risk Settings")
capital = st.sidebar.number_input("Total Capital (₹)", value=15000, step=1000)
risk_pct = st.sidebar.slider("Per-Trade Risk Limit (%)", 0.5, 2.0, 0.75, 0.25)
fixed_sl_pts = st.sidebar.number_input("Fixed Stop-Loss (Points)", value=10.0, min_value=1.0, step=1.0)
rr_ratio = st.sidebar.slider("Target Risk-Reward (1:X)", 1.5, 4.0, 2.0, 0.5)
max_risk_amt = capital * (risk_pct / 100)
st.sidebar.metric("Max Risk Per Trade", f"₹{max_risk_amt:.2f}")

# --- FETCH 3 TIMEFRAMES ---
data_source_label = "yfinance"
with st.spinner(f"Scanning {selected_name} across 5M, 15M & 1H..."):
    if use_angel and angel_api and inst["token"]:
        df_5m = fetch_angel_candles(angel_api, inst["exchange"], inst["token"], "FIVE_MINUTE", 5)
        df_15m = fetch_angel_candles(angel_api, inst["exchange"], inst["token"], "FIFTEEN_MINUTE", 7)
        df_1h = fetch_angel_candles(angel_api, inst["exchange"], inst["token"], "ONE_HOUR", 20)
        if not df_5m.empty or not df_15m.empty:
            data_source_label = "Angel One SmartAPI (Live)"
        else:
            df_5m = fetch_yf_data(inst["yf"], "5m", "5d")
            df_15m = fetch_yf_data(inst["yf"], "15m", "5d")
            df_1h = fetch_yf_data(inst["yf"], "1h", "1mo")
            data_source_label = "yfinance (Fallback)"
    else:
        df_5m = fetch_yf_data(inst["yf"], "5m", "5d")
        df_15m = fetch_yf_data(inst["yf"], "15m", "5d")
        df_1h = fetch_yf_data(inst["yf"], "1h", "1mo")

st.info(f"📡 **Active Data Source:** {data_source_label}")

t5, p5, r5, v5, vr5 = get_tf_status(df_5m)
t15, p15, r15, v15, vr15 = get_tf_status(df_15m)
t1h, p1h, r1h, v1h, vr1h = get_tf_status(df_1h)
orb_high, orb_low, orb_status = get_orb_915_930(df_15m)

# --- DISPLAY 3 TIMEFRAME CARDS ---
st.subheader(f"📊 Multi-Timeframe Live Status — {selected_name}")
c1, c2, c3 = st.columns(3)
show_tf_card(c1, "5 Min", t5, p5, r5, v5, vr5)
show_tf_card(c2, "15 Min", t15, p15, r15, v15, vr15)
show_tf_card(c3, "1 Hour", t1h, p1h, r1h, v1h, vr1h)

# --- DISPLAY 9:15–9:30 ORB BOX ---
st.markdown("---")
st.subheader("🕘 First Candle (9:15 – 9:30 AM) Opening Range")
o1, o2, o3 = st.columns(3)
if orb_high is not None and orb_low is not None:
    o1.metric("9:15–9:30 High", f"{orb_high:.2f}")
    o2.metric("9:15–9:30 Low", f"{orb_low:.2f}")
    o3.metric("ORB Status", orb_status)
else:
    o1.info("ORB High/Low data ei somoy available nei.")

# --- PERFECT CONFLUENCE + ORB ENGINE ---
st.markdown("---")
st.subheader("🎯 Perfect Entry Confirmation Signal (After 9:30 AM)")

auto_side = "BUY / Long / Call"

if orb_lock_on and is_before_930 and inst["type"] == "F&O":
    st.warning("⏳ **WAIT (9:15–9:30 AM Candle Running):** Ekhon 9:30 AM hoyni! Prothom 15-min candle close hote din—tarpor trade decide korben.")
elif orb_lock_on and orb_status == "INSIDE RANGE":
    st.warning("🟡 **NO TRADE (Inside 9:15–9:30 Range):** Price ekhono prothom candle-er High ar Low-er majhkane ache! Breakout/Breakdown-er wait korun.")
    auto_side = "SELL / Short" if t1h == "BEARISH" else "BUY / Long / Call"
elif t5 == "BULLISH" and t15 == "BULLISH" and t1h == "BULLISH" and (not orb_lock_on or orb_status == "BREAKOUT ABOVE"):
    st.success("🟢 **CONFIRMED BUY / CALL (CE) ENTRY!** — 9:15–9:30 High breakout + 5M, 15M, 1H tinte-i Bullish!")
    auto_side = "BUY / Long / Call"
elif t5 == "BEARISH" and t15 == "BEARISH" and t1h == "BEARISH" and (not orb_lock_on or orb_status == "BREAKDOWN BELOW"):
    st.error("🔴 **CONFIRMED SELL / PUT (PE) ENTRY!** — 9:15–9:30 Low breakdown + 5M, 15M, 1H tinte-i Bearish!")
    auto_side = "SELL / Short"
elif (t5 == "BULLISH" and t15 == "BULLISH" and t1h == "BEARISH") or (t5 == "BEARISH" and t15 == "BEARISH" and t1h == "BULLISH"):
    st.warning("🟡 **NO TRADE (Timeframe Conflict!):** 5M/15M er sathe 1H trend milche na! Wait korun.")
    auto_side = "SELL / Short" if t1h == "BEARISH" else "BUY / Long / Call"
else:
    if t1h == "BEARISH":
        st.warning("🟡 **WAIT / BEARISH BIAS:** Sob timeframe ekshathe aligned noy, kintu 1H **BEARISH (PUT/SELL)** trend-e ache.")
        auto_side = "SELL / Short"
    elif t1h == "BULLISH":
        st.info("🟡 **WAIT / BULLISH BIAS:** Sob timeframe ekshathe aligned noy, kintu 1H **BULLISH (CALL/BUY)** trend-e ache.")
        auto_side = "BUY / Long / Call"
    else:
        st.info("🟡 **WAIT / NO CLEAR SETUP:** Clear ORB breakout o MTF alignment-er wait korun.")
        auto_side = "BUY / Long / Call"

if not df_15m.empty:
    st.line_chart(df_15m[["Close", "EMA20", "VWAP"]].tail(60))

# --- AUTO 10-POINT SL & RISK CALCULATOR ---
st.markdown("---")
st.subheader("🛡️ Auto 10-Point SL & Risk Calculator")
k1, k2, k3, k4 = st.columns(4)
with k1:
    trade_side = st.radio(
        "Trade Direction",
        ["BUY / Long / Call", "SELL / Short"],
        index=0 if "BUY" in auto_side else 1,
        horizontal=True,
    )
with k2:
    lot_size = st.number_input("Lot Size", value=inst["lot"], step=5)
with k3:
    entry_price = st.number_input("Your Option Entry (₹)", value=255.0, step=1.0)
with k4:
    lots_qty = st.number_input("No. of Lots", value=1, min_value=1, step=1)

total_qty = lot_size * lots_qty
target_pts = fixed_sl_pts * rr_ratio
sl_price = entry_price - fixed_sl_pts if "BUY" in trade_side else entry_price + fixed_sl_pts
target_price = entry_price + target_pts if "BUY" in trade_side else entry_price - target_pts
trail_price = entry_price + fixed_sl_pts if "BUY" in trade_side else entry_price - fixed_sl_pts
total_sl_loss = fixed_sl_pts * total_qty
potential_profit = target_pts * total_qty

r1, r2, r3, r4 = st.columns(4)
r1.metric("Auto Stop-Loss", f"₹{sl_price:.2f}", f"-{fixed_sl_pts:.0f} pts", delta_color="inverse")
r2.metric(f"Auto Target (1:{rr_ratio:.1f})", f"₹{target_price:.2f}", f"+{target_pts:.0f} pts")
r3.metric("Max SL Loss", f"₹{total_sl_loss:.2f}", f"Limit: ₹{max_risk_amt:.2f}", delta_color="inverse")
r4.metric("Target Profit", f"₹{potential_profit:.2f}")

# --- GEMINI AI FINAL CHECK ---
if st.button("🚀 Verify Perfect Entry with Gemini AI", use_container_width=True, type="primary"):
    with st.spinner("Gemini ORB, 5M, 15M & 1H data verify korche..."):
        prompt = (
            f"Tumi ekjon strict Indian F&O o Commodity trading coach (Banglish-e answer debe).\n"
            f"Instrument: {selected_name} ({data_source_label})\n"
            f"- 9:15–9:30 ORB -> High: {orb_high}, Low: {orb_low}, Status: {orb_status}\n"
            f"- 5M: {t5} (RSI: {r5:.1f}, Vol: {vr5:.2f}x)\n"
            f"- 15M: {t15} (RSI: {r15:.1f}, Vol: {vr15:.2f}x)\n"
            f"- 1H: {t1h} (RSI: {r1h:.1f}, Vol: {vr1h:.2f}x)\n"
            f"- Risk: Entry Rs {entry_price}, SL Rs {sl_price}, Target Rs {target_price}\n\n"
            f"Short o clear 3 point-e bolo:\n"
            f"1. Verdict: CONFIRMED CALL, CONFIRMED PUT, naki WAIT?\n"
            f"2. Keno? (9:15–9:30 ORB ar MTF milie 2 line-e)\n"
            f"3. Exact Entry & Cost-to-Cost trailing rule (at Rs {trail_price:.2f})."
        )
        try:
            response = model.generate_content(prompt)
            st.success("### 🤖 Gemini AI Final Confirmation")
            st.markdown(response.text)
        except Exception as e:
            st.error(f"AI Response error: {e}")