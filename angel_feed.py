import os
import requests
import pyotp
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from SmartApi import SmartConnect

_SCRIP_MASTER = None


def get_secret(key, default=""):
    """Streamlit Cloud Secrets ba local .env theke value ney."""
    try:
        import streamlit as st
        if key in st.secrets:
            return str(st.secrets[key])
    except Exception:
        pass
    return os.getenv(key, default)


def angel_login():
    """Angel One SmartAPI-te auto login kore."""
    api_key = get_secret("ANGEL_API_KEY")
    client_code = get_secret("ANGEL_CLIENT_CODE")
    pin = get_secret("ANGEL_PIN")
    totp_secret = get_secret("ANGEL_TOTP_SECRET")

    if not all([api_key, client_code, pin, totp_secret]):
        return None, "Secrets missing: ANGEL_API_KEY / CLIENT_CODE / PIN / TOTP check koro."

    try:
        totp = pyotp.TOTP(totp_secret).now()
        smart_api = SmartConnect(api_key=api_key)
        data = smart_api.generateSession(client_code, pin, totp)
        if data and data.get("status"):
            return smart_api, "Connected"
        return None, data.get("message", "Angel One login failed")
    except Exception as e:
        return None, str(e)


def get_scrip_master():
    """Angel One er live Scrip Master cache kore rakhe."""
    global _SCRIP_MASTER
    if _SCRIP_MASTER is None:
        url = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
        _SCRIP_MASTER = requests.get(url, timeout=20).json()
    return _SCRIP_MASTER


def get_mcx_front_month_token(symbol_name="CRUDEOILM"):
    """Indian MCX (₹) CRUDEOILM ba NATURALGAS er kacher expiry futures khuje ber kore."""
    data = get_scrip_master()
    now = datetime.now()
    candidates = []

    for item in data:
        if (
            item.get("exch_seg") == "MCX"
            and item.get("instrumenttype") == "FUTCOM"
            and item.get("name") == symbol_name
        ):
            try:
                exp_date = datetime.strptime(item["expiry"], "%d%b%Y")
                if exp_date >= now - timedelta(days=1):
                    candidates.append((exp_date, item["token"], item["symbol"]))
            except Exception:
                continue

    if not candidates:
        return None, None

    candidates.sort(key=lambda x: x[0])
    return candidates[0][1], candidates[0][2]


def get_candles(smart_api, exchange, token, interval, days=5):
    """Angel One theke historical candle data (5M / 15M / 1H) tane."""
    if not smart_api or not token:
        return pd.DataFrame()

    to_date = datetime.now()
    from_date = to_date - timedelta(days=days)

    params = {
        "exchange": exchange,
        "symboltoken": str(token),
        "interval": interval,
        "fromdate": from_date.strftime("%Y-%m-%d %H:%M"),
        "todate": to_date.strftime("%Y-%m-%d %H:%M"),
    }

    try:
        res = smart_api.getCandleData(params)
        if not res or not res.get("status") or not res.get("data"):
            return pd.DataFrame()

        df = pd.DataFrame(
            res["data"],
            columns=["timestamp", "Open", "High", "Low", "Close", "Volume"]
        )
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        for col in ["Open", "High", "Low", "Close", "Volume"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df.dropna(inplace=True)
        return df
    except Exception:
        return pd.DataFrame()


def analyze_timeframe(df):
    """Trend, RSI (14), Volume Ratio, Price ar VWAP calculate kore."""
    if df is None or df.empty or len(df) < 15:
        return {
            "trend": "NO DATA",
            "color": "🟡",
            "rsi": 50.0,
            "vol_ratio": 1.0,
            "price": 0.0,
            "vwap": 0.0,
        }

    close = df["Close"]
    volume = df["Volume"].replace(0, 1)

    # EMA 9 & 21
    ema9 = close.ewm(span=9, adjust=False).mean().iloc[-1]
    ema21 = close.ewm(span=21, adjust=False).mean().iloc[-1]

    # RSI 14
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi = (100 - (100 / (1 + rs))).iloc[-1]
    if pd.isna(rsi):
        rsi = 50.0

    # VWAP
    tp = (df["High"] + df["Low"] + df["Close"]) / 3
    vwap = (tp * volume).cumsum().iloc[-1] / volume.cumsum().iloc[-1]

    # Volume Ratio
    avg_vol = volume.tail(20).mean()
    vol_ratio = volume.iloc[-1] / avg_vol if avg_vol > 0 else 1.0

    price = float(close.iloc[-1])

    if price > vwap and ema9 >= ema21 and rsi >= 52:
        trend, color = "BULLISH", "🟢"
    elif price < vwap and ema9 <= ema21 and rsi <= 48:
        trend, color = "BEARISH", "🔴"
    else:
        trend, color = "SIDEWAYS", "🟡"

    return {
        "trend": trend,
        "color": color,
        "rsi": round(float(rsi), 1),
        "vol_ratio": round(float(vol_ratio), 2),
        "price": round(price, 2),
        "vwap": round(float(vwap), 2),
    }


def fetch_mtf_bundle(smart_api, asset_name):
    """Selected asset er 5M, 15M, 1H data + ORB High/Low return kore."""
    if asset_name == "MCX CRUDEOILM (₹)":
        token, sym = get_mcx_front_month_token("CRUDEOILM")
        exchange = "MCX"
        label = f"MCX {sym} (₹)" if sym else "MCX CRUDEOILM (₹)"
    elif asset_name == "MCX NATURALGAS (₹)":
        token, sym = get_mcx_front_month_token("NATURALGAS")
        exchange = "MCX"
        label = f"MCX {sym} (₹)" if sym else "MCX NATURALGAS (₹)"
    elif asset_name == "NIFTY 50":
        token, exchange, label = "99926000", "NSE", "NIFTY 50"
    elif asset_name == "BANK NIFTY":
        token, exchange, label = "99926009", "NSE", "BANK NIFTY"
    else:  # SENSEX
        token, exchange, label = "99919000", "BSE", "SENSEX"

    df_5m = get_candles(smart_api, exchange, token, "FIVE_MINUTE", days=3)
    df_15m = get_candles(smart_api, exchange, token, "FIFTEEN_MINUTE", days=5)
    df_1h = get_candles(smart_api, exchange, token, "ONE_HOUR", days=15)

    # First candle ORB (ajker 9:15-9:30 AM candle thakle)
    orb_high, orb_low = None, None
    if not df_15m.empty:
        today = datetime.now().date()
        today_df = df_15m[df_15m["timestamp"].dt.date == today]
        if not today_df.empty:
            first_c = today_df.iloc[0]
            orb_high = round(float(first_c["High"]), 2)
            orb_low = round(float(first_c["Low"]), 2)

    return {
        "label": label,
        "m5": analyze_timeframe(df_5m),
        "m15": analyze_timeframe(df_15m),
        "h1": analyze_timeframe(df_1h),
        "orb_high": orb_high,
        "orb_low": orb_low,
    }
