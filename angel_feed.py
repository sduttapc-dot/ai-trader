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
    curr
