import os
import datetime
import pandas as pd
import pyotp
from dotenv import load_dotenv
from SmartApi import SmartConnect

load_dotenv()

def get_angel_session():
    api_key = os.getenv("ANGEL_API_KEY")
    client_code = os.getenv("ANGEL_CLIENT_CODE")
    pin = os.getenv("ANGEL_PIN")
    totp_secret = os.getenv("ANGEL_TOTP_SECRET")

    if not all([api_key, client_code, pin, totp_secret]):
        return None, "Missing Angel One credentials in .env file."

    try:
        smart_api = SmartConnect(api_key=api_key)
        totp = pyotp.TOTP(totp_secret).now()
        data = smart_api.generateSession(client_code, pin, totp)
        if data.get("status"):
            return smart_api, "Connected"
        return None, data.get("message", "Login failed")
    except Exception as e:
        return None, str(e)

def fetch_angel_candles(smart_api, exchange, symbol_token, interval="FIVE_MINUTE", days=5):
    """
    interval options: FIVE_MINUTE, FIFTEEN_MINUTE, ONE_HOUR
    exchange options: NSE, BSE, MCX
    """
    try:
        to_date = datetime.datetime.now()
        from_date = to_date - datetime.timedelta(days=days)
        params = {
            "exchange": exchange,
            "symboltoken": str(symbol_token),
            "interval": interval,
            "fromdate": from_date.strftime("%Y-%m-%d %H:%M"),
            "todate": to_date.strftime("%Y-%m-%d %H:%M"),
        }
        res = smart_api.getCandleData(params)
        if not res.get("status") or not res.get("data"):
            return pd.DataFrame()

        df = pd.DataFrame(res["data"], columns=["Timestamp", "Open", "High", "Low", "Close", "Volume"])
        df["Timestamp"] = pd.to_datetime(df["Timestamp"])
        df.set_index("Timestamp", inplace=True)

        df["EMA5"] = df["Close"].ewm(span=5, adjust=False).mean()
        df["EMA20"] = df["Close"].ewm(span=20, adjust=False).mean()
        df["EMA50"] = df["Close"].ewm(span=50, adjust=False).mean()

        delta = df["Close"].diff()
        gain = (delta.where(delta > 0, 0)).rolling(14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
        rs = gain / loss.replace(0, 1e-10)
        df["RSI"] = 100 - (100 / (1 + rs))

        tp = (df["High"] + df["Low"] + df["Close"]) / 3
        df["VWAP"] = (tp * df["Volume"]).cumsum() / df["Volume"].replace(0, 1).cumsum()
        df["VolMA20"] = df["Volume"].rolling(20).mean()
        return df
    except Exception:
        return pd.DataFrame()
        import requests
from datetime import datetime, timedelta
import pandas as pd

# Cached scrip master so app doesn't slow down
_SCRIP_MASTER = None

def get_scrip_master():
    global _SCRIP_MASTER
    if _SCRIP_MASTER is None:
        url = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
        _SCRIP_MASTER = requests.get(url, timeout=15).json()
    return _SCRIP_MASTER

def get_mcx_front_month_token(symbol_name="CRUDEOILM"):
    """
    symbol_name: "CRUDEOILM" (Crude Oil Mini) or "NATURALGAS" (Natural Gas)
    Returns nearest future contract (token, tradingsymbol)
    """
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
    return candidates[0][1], candidates[0][2]  # (token, trading_symbol)

def get_mcx_candles(smart_api, symbol_name="CRUDEOILM", interval="FIVE_MINUTE", days=5):
    """
    interval: "FIVE_MINUTE", "FIFTEEN_MINUTE", "ONE_HOUR"
    Returns DataFrame with Open, High, Low, Close, Volume
    """
    token, tradingsymbol = get_mcx_front_month_token(symbol_name)
    if not token:
        return pd.DataFrame(), None

    to_date = datetime.now()
    from_date = to_date - timedelta(days=days)

    params = {
        "exchange": "MCX",
        "symboltoken": token,
        "interval": interval,
        "fromdate": from_date.strftime("%Y-%m-%d %H:%M"),
        "todate": to_date.strftime("%Y-%m-%d %H:%M"),
    }

    res = smart_api.getCandleData(params)
    if not res or not res.get("status") or not res.get("data"):
        return pd.DataFrame(), tradingsymbol

    df = pd.DataFrame(res["data"], columns=["timestamp", "Open", "High", "Low", "Close", "Volume"])
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df, tradingsymbol
