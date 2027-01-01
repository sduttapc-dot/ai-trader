# v6.2 - Smart Money (Institutional) + Price Action + OI + Falling Knife Guard + Auto-Retry & S&R Fallback
import os
import time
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


def get_candles(smart_api, exchange, token, interval, days=5, retries=2):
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

    for attempt in range(retries + 1):
        try:
            res = smart_api.getCandleData(params)
            if res and res.get("status") and res.get("data"):
                df = pd.DataFrame(
                    res["data"],
                    columns=["timestamp", "Open", "High", "Low", "Close", "Volume"]
                )
                df["timestamp"] = pd.to_datetime(df["timestamp"])
                for col in ["Open", "High", "Low", "Close", "Volume"]:
                    df[col] = pd.to_numeric(df[col], errors="coerce")
                df.dropna(inplace=True)
                if not df.empty:
                    return df
        except Exception:
            pass
        if attempt < retries:
            time.sleep(0.8)

    return pd.DataFrame()


def detect_smart_money(df_5m, df_15m, oi_data):
    """Smart Money / Big Player (FII/DII/Operators) er Entry, SL Hunt ar Exit trace kore."""
    out = {
        "signal": "NEUTRAL / NO FOOTPRINT",
        "bias": "NEUTRAL",
        "alert": "Boro player-der clear volume spike ba liquidity sweep ekhono dekha jayni.",
        "ob_low": 0.0,
        "ob_high": 0.0,
        "vol_spike": 1.0,
    }
    base_df = df_5m if (df_5m is not None and len(df_5m) >= 25) else df_15m
    if base_df is None or len(base_df) < 25:
        return out

    recent = base_df.tail(22).reset_index(drop=True)
    curr = recent.iloc[-1]
    prev_window = recent.iloc[:-1]

    avg_vol = prev_window["Volume"].replace(0, 1).mean()
    curr_vol = float(curr["Volume"])
    vol_ratio = curr_vol / avg_vol if avg_vol > 0 else 1.0
    out["vol_spike"] = round(vol_ratio, 2)

    prev_high = float(prev_window["High"].max())
    prev_low = float(prev_window["Low"].min())

    c_open = float(curr["Open"])
    c_high = float(curr["High"])
    c_low = float(curr["Low"])
    c_close = float(curr["Close"])
    body = abs(c_close - c_open)

    ob_candidates = prev_window[prev_window["Volume"] >= avg_vol * 1.6]
    if not ob_candidates.empty:
        last_ob = ob_candidates.iloc[-1]
        out["ob_low"] = round(float(last_ob["Low"]), 2)
        out["ob_high"] = round(float(last_ob["High"]), 2)
    else:
        out["ob_low"] = round(float(prev_window["Low"].tail(5).min()), 2)
        out["ob_high"] = round(float(prev_window["High"].tail(5).max()), 2)

    if c_low < prev_low and c_close > prev_low and c_close >= c_open:
        out["signal"] = "BULLISH LIQUIDITY SWEEP (SL HUNT)"
        out["bias"] = "BULLISH"
        out["alert"] = f"Retail buyer-der SL kete (niche {prev_low} break kore) Smart Money abar upore tene tuleche! Vol: {vol_ratio:.2f}x."
        return out

    if c_high > prev_high and c_close < prev_high and c_close <= c_open:
        out["signal"] = "BEARISH LIQUIDITY SWEEP (SL HUNT)"
        out["bias"] = "BEARISH"
        out["alert"] = f"Upore {prev_high} break kore retail seller-der trap kore Smart Money niche namalo! Vol: {vol_ratio:.2f}x."
        return out

    if vol_ratio >= 1.8 and body > 0:
        if c_close > c_open and c_close >= prev_high * 0.999:
            out["signal"] = "SMART MONEY BUY ENTRY (VOL SPIKE)"
            out["bias"] = "BULLISH"
            out["alert"] = f"Big Player aggressive buying! Normal volume-er {vol_ratio:.2f}x diye breakout."
            return out
        elif c_close < c_open and c_close <= prev_low * 1.001:
            out["signal"] = "SMART MONEY SELL ENTRY (VOL SPIKE)"
            out["bias"] = "BEARISH"
            out["alert"] = f"Big Player aggressive selling! Normal volume-er {vol_ratio:.2f}x diye breakdown."
            return out

    if oi_data.get("available"):
        pcr = oi_data.get("pcr", 1.0)
        if c_close >= prev_high * 0.998 and pcr <= 0.8 and vol_ratio >= 1.3:
            out["signal"] = "SMART MONEY EXIT / DISTRIBUTION"
            out["bias"] = "BEARISH"
            out["alert"] = f"High price-e boro volume ({vol_ratio:.2f}x) kintu Call Writers heavy (PCR {pcr})—profit booking/reversal hote pare!"
            return out

    return out


def detect_price_action(df):
    if df is None or len(df) < 3:
        return {"pattern": "NO DATA", "bias": "NEUTRAL", "note": "Price action data nei."}

    c, p = df.iloc[-1], df.iloc[-2]
    o, h, l, cl = float(c["Open"]), float(c["High"]), float(c["Low"]), float(c["Close"])
    po, ph, pl, pcl = float(p["Open"]), float(p["High"]), float(p["Low"]), float(p["Close"])

    body = abs(cl - o)
    rng = max(h - l, 0.001)
    upper_wick = h - max(o, cl)
    lower_wick = min(o, cl) - l

    if pcl < po and cl > o and cl >= po and o <= pcl:
        return {"pattern": "BULLISH ENGULFING", "bias": "BULLISH", "note": "Strong buyers entered!"}
    if pcl > po and cl < o and cl <= po and o >= pcl:
        return {"pattern": "BEARISH ENGULFING", "bias": "BEARISH", "note": "Strong sellers entered!"}
    if lower_wick >= 2 * body and upper_wick <= body * 0.8:
        return {"pattern": "HAMMER / BUYER REJECTION", "bias": "BULLISH", "note":
