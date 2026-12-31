# v3 - Added Pullback Indicator & Support/Resistance
import os
import requests
import pyotp
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from SmartApi import SmartConnect

_SCRIP_MASTER = None


def get_secret(key, default=""):
    try:
        import streamlit as st
        if key in st.secrets:
            return str(st.secrets[key])
    except Exception:
        pass
    return os.getenv(key, default)


def angel_login():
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
    global _SCRIP_MASTER
    if _SCRIP_MASTER is None:
        url = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
        _SCRIP_MASTER = requests.get(url, timeout=20).json()
    return _SCRIP_MASTER


def get_mcx_front_month_token(symbol_name="CRUDEOILM"):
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
    if df is None or df.empty or len(df) < 22:
        return {
            "trend": "NO DATA",
            "color": "🟡",
            "rsi": 50.0,
            "vol_ratio": 1.0,
            "price": 0.0,
            "vwap": 0.0,
            "ema9": 0.0,
            "ema21": 0.0,
        }

    close = df["Close"]
    volume = df["Volume"].replace(0, 1)

    ema9 = close.ewm(span=9, adjust=False).mean().iloc[-1]
    ema21 = close.ewm(span=21, adjust=False).mean().iloc[-1]

    delta = close.diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi = (100 - (100 / (1 + rs))).iloc[-1]
    if pd.isna(rsi):
        rsi = 50.0

    tp = (df["High"] + df["Low"] + df["Close"]) / 3
    vwap = (tp * volume).cumsum().iloc[-1] / volume.cumsum().iloc[-1]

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
        "ema9": round(float(ema9), 2),
        "ema21": round(float(ema21), 2),
    }


def calculate_support_resistance(df_15m):
    """15M chart theke swing-based Support (S1, S2) ar Resistance (R1, R2) ber kore."""
    if df_15m is None or df_15m.empty or len(df_15m) < 20:
        return {"r1": 0.0, "r2": 0.0, "s1": 0.0, "s2": 0.0}

    recent = df_15m.tail(40)
    highs = recent["High"].values
    lows = recent["Low"].values
    curr_price = float(recent["Close"].iloc[-1])

    swing_highs = []
    swing_lows = []
    for i in range(2, len(recent) - 2):
        if highs[i] == max(highs[i - 2 : i + 3]):
            swing_highs.append(float(highs[i]))
        if lows[i] == min(lows[i - 2 : i + 3]):
            swing_lows.append(float(lows[i]))

    # Current price-er oporer resistance ar nicher support
    res_above = sorted([h for h in swing_highs if h >= curr_price])
    sup_below = sorted([l for l in swing_lows if l <= curr_price], reverse=True)

    r1 = res_above[0] if len(res_above) >= 1 else float(recent["High"].max())
    r2 = res_above[1] if len(res_above) >= 2 else float(r1 + (r1 - curr_price) * 0.6)

    s1 = sup_below[0] if len(sup_below) >= 1 else float(recent["Low"].min())
    s2 = sup_below[1] if len(sup_below) >= 2 else float(s1 - (curr_price - s1) * 0.6)

    return {
        "r1": round(r1, 2),
        "r2": round(r2, 2),
        "s1": round(s1, 2),
        "s2": round(s2, 2),
    }


def evaluate_pullback(m5, m15, h1, sr):
    """Pullback entry-r alada indicator: safe zone, overextended, naki wait."""
    price = m5["price"]
    ema9 = m5["ema9"]
    ema21 = m5["ema21"]
    rsi5 = m5["rsi"]
    rsi15 = m15["rsi"]

    if price == 0 or ema21 == 0:
        return {
            "status": "NO DATA",
            "badge": "🟡 WAIT",
            "reason": "Market data load hochhe na.",
            "zone_low": 0.0,
            "zone_high": 0.0,
        }

    dist_ema21_pct = abs(price - ema21) / ema21 * 100
    all_bull = m5["trend"] == "BULLISH" and m15["trend"] == "BULLISH" and h1["trend"] == "BULLISH"
    all_bear = m5["trend"] == "BEARISH" and m15["trend"] == "BEARISH" and h1["trend"] == "BEARISH"

    if all_bull:
        if rsi5 >= 70 or rsi15 >= 75:
            return {
                "status": "OVEREXTENDED",
                "badge": "🟠 DON'T CHASE (OVERBOUGHT)",
                "reason": f"Price onekta upore dour mereche (5M RSI: {rsi5}, 15M RSI: {rsi15}). Ekhon BUY na kore EMA 9/21-er kache pullback asar wait koro.",
                "zone_low": round(min(ema9, ema21), 2),
                "zone_high": round(max(ema9, ema21), 2),
            }
        elif dist_ema21_pct <= 0.35 and 45 <= rsi5 <= 65:
            return {
                "status": "PULLBACK READY",
                "badge": "🟢 SAFE PULLBACK ZONE (BUY)",
                "reason": f"Trend Bullish ar price EMA 9/21-er kache thanda hoye eseche (5M RSI: {rsi5}). Green confirmation candle + volume dekhle 10-pt SL diye entry nite paro.",
                "zone_low": round(min(ema9, ema21), 2),
                "zone_high": round(max(ema9, ema21), 2),
            }
        else:
            return {
                "status": "WAIT PULLBACK",
                "badge": "🟡 WAIT FOR DIP",
                "reason": f"Trend Bullish, kintu price EMA zone ({min(ema9, ema21)} - {max(ema9, ema21)}) theke ektu dure ache. Pullback dile risk chhoto hobe.",
                "zone_low": round(min(ema9, ema21), 2),
                "zone_high": round(max(ema9, ema21), 2),
            }

    elif all_bear:
        if rsi5 <= 30 or rsi15 <= 25:
            return {
                "status": "OVEREXTENDED",
                "badge": "🟠 DON'T CHASE (OVERSOLD)",
                "reason": f"Price onekta niche pore geche (5M RSI: {rsi5}, 15M RSI: {rsi15}). Ekhon SELL na kore bounce/pullback-er wait koro.",
                "zone_low": round(min(ema9, ema21), 2),
                "zone_high": round(max(ema9, ema21), 2),
            }
        elif dist_ema21_pct <= 0.35 and 35 <= rsi5 <= 55:
            return {
                "status": "PULLBACK READY",
                "badge": "🔴 SAFE PULLBACK ZONE (SELL)",
                "reason": f"Trend Bearish ar price EMA 9/21-er kache bounce koreche (5M RSI: {rsi5}). Red confirmation candle dekhle 10-pt SL diye entry nite paro.",
                "zone_low": round(min(ema9, ema21), 2),
                "zone_high": round(max(ema9, ema21), 2),
            }
        else:
            return {
                "status": "WAIT PULLBACK",
                "badge": "🟡 WAIT FOR BOUNCE",
                "reason": f"Trend Bearish, kintu price EMA zone ({min(ema9, ema21)} - {max(ema9, ema21)}) theke ektu dure ache.",
                "zone_low": round(min(ema9, ema21), 2),
                "zone_high": round(max(ema9, ema21), 2),
            }

    return {
        "status": "NO SETUP",
        "badge": "🟡 NO PULLBACK SETUP",
        "reason": "Tinte timeframe ekshathe aligned noy (sideways/mixed). Clear trend na hole capital bachao.",
        "zone_low": round(min(ema9, ema21), 2),
        "zone_high": round(max(ema9, ema21), 2),
    }


def fetch_mtf_bundle(smart_api, asset_name):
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
    else:
        token, exchange, label = "99919000", "BSE", "SENSEX"

    df_5m = get_candles(smart_api, exchange, token, "FIVE_MINUTE", days=3)
    df_15m = get_candles(smart_api, exchange, token, "FIFTEEN_MINUTE", days=5)
    df_1h = get_candles(smart_api, exchange, token, "ONE_HOUR", days=15)

    m5 = analyze_timeframe(df_5m)
    m15 = analyze_timeframe(df_15m)
    h1 = analyze_timeframe(df_1h)
    sr = calculate_support_resistance(df_15m)
    pullback = evaluate_pullback(m5, m15, h1, sr)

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
        "m5": m5,
        "m15": m15,
        "h1": h1,
        "sr": sr,
        "pullback": pullback,
        "orb_high": orb_high,
        "orb_low": orb_low,
    }
