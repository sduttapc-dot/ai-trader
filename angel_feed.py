# v6.4 - Anti-Reversal Guard + 2-Step Early Alert + MACD (12,26,9) + Smart Money + Price Action + OI + Auto-Retry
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
                    columns=["timestamp", "Open", "High", "Low", "Close", "Volume"],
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
        return {"pattern": "HAMMER / BUYER REJECTION", "bias": "BULLISH", "note": "Buyers defended support."}
    if upper_wick >= 2 * body and lower_wick <= body * 0.8:
        return {"pattern": "SHOOTING STAR / SELLER REJECTION", "bias": "BEARISH", "note": "Sellers rejected higher price."}
    if body <= rng * 0.2:
        return {"pattern": "DOJI / INDECISION", "bias": "NEUTRAL", "note": "Clear breakout/breakdown wait koro."}

    return (
        {"pattern": "NORMAL GREEN", "bias": "BULLISH", "note": "Normal buying candle."}
        if cl > o
        else {"pattern": "NORMAL RED", "bias": "BEARISH", "note": "Normal selling candle."}
    )


def fetch_option_chain_oi(smart_api, asset_name, spot_price):
    result = {
        "available": False,
        "pcr": 1.0,
        "ce_oi": 0,
        "pe_oi": 0,
        "writer_bias": "NEUTRAL",
        "alert": "OI data ei somoy fetch kora jayni (API limit ba market off).",
        "strikes": [],
    }
    if not smart_api or spot_price <= 0:
        return result

    try:
        data = get_scrip_master()
        now = datetime.now()

        if asset_name == "MCX CRUDEOILM (₹)":
            exch, name, step, inst_type = "MCX", "CRUDEOILM", 50, "OPTFUT"
        elif asset_name == "MCX NATURALGAS (₹)":
            exch, name, step, inst_type = "MCX", "NATURALGAS", 5, "OPTFUT"
        elif asset_name == "NIFTY 50":
            exch, name, step, inst_type = "NFO", "NIFTY", 50, "OPTIDX"
        elif asset_name == "BANK NIFTY":
            exch, name, step, inst_type = "NFO", "BANKNIFTY", 100, "OPTIDX"
        else:
            exch, name, step, inst_type = "BFO", "SENSEX", 100, "OPTIDX"

        atm = round(spot_price / step) * step
        target_strikes = [atm + i * step for i in range(-2, 3)]

        expiries, filtered = set(), []
        for item in data:
            if (
                item.get("exch_seg") == exch
                and item.get("name") == name
                and item.get("instrumenttype") == inst_type
            ):
                try:
                    exp_dt = datetime.strptime(item["expiry"], "%d%b%Y")
                    if exp_dt >= now - timedelta(days=1):
                        expiries.add((exp_dt, item["expiry"]))
                        filtered.append(item)
                except Exception:
                    continue

        if not expiries:
            return result

        nearest_exp = sorted(list(expiries), key=lambda x: x[0])[0][1]
        ce_tokens, pe_tokens = {}, {}
        for item in filtered:
            if item.get("expiry") != nearest_exp:
                continue
            try:
                strike_val = float(item.get("strike", 0)) / 100.0
            except Exception:
                continue
            for ts in target_strikes:
                if abs(strike_val - ts) < 1:
                    sym = item.get("symbol", "")
                    if sym.endswith("CE"):
                        ce_tokens[int(ts)] = item["token"]
                    elif sym.endswith("PE"):
                        pe_tokens[int(ts)] = item["token"]

        all_tokens = list(ce_tokens.values()) + list(pe_tokens.values())
        if not all_tokens:
            return result

        quote_res = smart_api.getMarketData(mode="FULL", exchangeTokens={exch: [str(t) for t in all_tokens]})
        if not quote_res or not quote_res.get("status"):
            return result

        oi_map = {}
        for row in quote_res.get("data", {}).get("fetched", []):
            tok = str(row.get("symbolToken", ""))
            oi_map[tok] = {"oi": int(row.get("opnInterest", 0) or 0)}

        total_ce_oi, total_pe_oi, strike_rows = 0, 0, []
        for ts in target_strikes:
            c_oi = oi_map.get(str(ce_tokens.get(int(ts), "")), {}).get("oi", 0)
            p_oi = oi_map.get(str(pe_tokens.get(int(ts), "")), {}).get("oi", 0)
            total_ce_oi += c_oi
            total_pe_oi += p_oi
            strike_rows.append({
                "Strike": int(ts),
                "Call OI (Writers)": c_oi,
                "Put OI (Writers)": p_oi,
                "Bias": "Support (PE)" if p_oi > c_oi * 1.15 else ("Resist (CE)" if c_oi > p_oi * 1.15 else "Fight"),
            })

        pcr = round(total_pe_oi / total_ce_oi, 2) if total_ce_oi > 0 else 1.0
        if pcr >= 1.2:
            w_bias = "BULLISH (Put Writers Strong)"
            alert = f"Put Writers bhari support toiri korche (PCR: {pcr})."
        elif pcr <= 0.8:
            w_bias = "BEARISH (Call Writers Strong)"
            alert = f"Call Writers upore chape ache (PCR: {pcr})."
        else:
            w_bias = "NEUTRAL (Tug of War)"
            alert = f"Call ar Put Writers soman lorai korche (PCR: {pcr})."

        result.update({
            "available": True,
            "pcr": pcr,
            "ce_oi": total_ce_oi,
            "pe_oi": total_pe_oi,
            "writer_bias": w_bias,
            "alert": alert,
            "strikes": strike_rows,
            "expiry": nearest_exp,
        })
        return result
    except Exception as e:
        result["alert"] = f"OI fetch skip hoyeche: {e}"
        return result


def analyze_timeframe(df):
    if df is None or df.empty or len(df) < 26:
        return {
            "trend": "NO DATA",
            "color": "🟡",
            "rsi": 50.0,
            "vol_ratio": 1.0,
            "price": 0.0,
            "vwap": 0.0,
            "ema9": 0.0,
            "ema21": 0.0,
            "macd": 0.0,
            "macd_signal": 0.0,
            "macd_hist": 0.0,
            "macd_status": "NEUTRAL",
            "last_candle": "NEUTRAL",
            "pa": {"pattern": "NO DATA", "bias": "NEUTRAL", "note": ""},
        }

    close = df["Close"]
    volume = df["Volume"].replace(0, 1)
    ema9 = close.ewm(span=9, adjust=False).mean().iloc[-1]
    ema21 = close.ewm(span=21, adjust=False).mean().iloc[-1]

    # MACD (12, 26, 9)
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    macd_line = ema12 - ema26
    signal_line = macd_line.ewm(span=9, adjust=False).mean()
    hist_line = macd_line - signal_line

    macd_val = float(macd_line.iloc[-1])
    sig_val = float(signal_line.iloc[-1])
    hist_val = float(hist_line.iloc[-1])
    prev_hist = float(hist_line.iloc[-2]) if len(hist_line) >= 2 else hist_val

    if macd_val > sig_val and hist_val >= prev_hist:
        macd_status = "BULLISH"
    elif macd_val < sig_val and hist_val <= prev_hist:
        macd_status = "BEARISH"
    else:
        macd_status = "NEUTRAL"

    delta = close.diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    rsi = (100 - (100 / (1 + (gain / loss.replace(0, np.nan))))).iloc[-1]
    rsi = 50.0 if pd.isna(rsi) else rsi

    tp = (df["High"] + df["Low"] + df["Close"]) / 3
    vwap = (tp * volume).cumsum().iloc[-1] / volume.cumsum().iloc[-1]
    avg_vol = volume.tail(20).mean()
    vol_ratio = volume.iloc[-1] / avg_vol if avg_vol > 0 else 1.0
    price = float(close.iloc[-1])
    last_open = float(df["Open"].iloc[-1])
    last_candle = "GREEN" if price > last_open else ("RED" if price < last_open else "DOJI")
    pa = detect_price_action(df)

    if price > vwap and ema9 >= ema21 and rsi >= 52 and macd_val >= sig_val:
        trend, color = "BULLISH", "🟢"
    elif price < vwap and ema9 <= ema21 and rsi <= 48 and macd_val <= sig_val:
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
        "macd": round(macd_val, 2),
        "macd_signal": round(sig_val, 2),
        "macd_hist": round(hist_val, 2),
        "macd_status": macd_status,
        "last_candle": last_candle,
        "pa": pa,
    }


def calculate_support_resistance(df_15m):
    if df_15m is None or df_15m.empty or len(df_15m) < 20:
        return {"r1": 0.0, "r2": 0.0, "s1": 0.0, "s2": 0.0}

    recent = df_15m.tail(40)
    highs, lows = recent["High"].values, recent["Low"].values
    curr_price = float(recent["Close"].iloc[-1])
    swing_highs, swing_lows = [], []

    for i in range(2, len(recent) - 2):
        if highs[i] == max(highs[i - 2 : i + 3]):
            swing_highs.append(float(highs[i]))
        if lows[i] == min(lows[i - 2 : i + 3]):
            swing_lows.append(float(lows[i]))

    res_above = sorted([h for h in swing_highs if h >= curr_price])
    sup_below = sorted([l for l in swing_lows if l <= curr_price], reverse=True)
    r1 = res_above[0] if len(res_above) >= 1 else float(recent["High"].max())
    r2 = res_above[1] if len(res_above) >= 2 else float(r1 + (r1 - curr_price) * 0.6)
    s1 = sup_below[0] if len(sup_below) >= 1 else float(recent["Low"].min())
    s2 = sup_below[1] if len(sup_below) >= 2 else float(s1 - (curr_price - s1) * 0.6)

    return {"r1": round(r1, 2), "r2": round(r2, 2), "s1": round(s1, 2), "s2": round(s2, 2)}


def evaluate_pullback(m5, m15, h1, sr, oi_data, smc):
    base = m5 if (m5["price"] > 0 and m5["ema21"] > 0) else (m15 if m15["price"] > 0 else h1)
    price = base["price"]
    ema9, ema21 = base["ema9"], base["ema21"]
    rsi5, rsi15 = m5["rsi"], m15["rsi"]
    macd5 = m5.get("macd_status", "NEUTRAL")
    hist5 = m5.get("macd_hist", 0.0)
    candle5, vol5 = m5["last_candle"], m5["vol_ratio"]
    pa_pattern = m5["pa"]["pattern"]
    pa_bias = m5["pa"]["bias"]
    pcr = oi_data.get("pcr", 1.0)
    r1, s1 = sr.get("r1", 0.0), sr.get("s1", 0.0)

    zone_low = round(min(ema9, ema21), 2)
    zone_high = round(max(ema9, ema21), 2)

    if price == 0 or ema21 == 0:
        return {
            "status": "NO DATA",
            "badge": "🟡 WAIT",
            "reason": "Market data load hochhe na.",
            "zone_low": 0.0,
            "zone_high": 0.0,
        }

    if "EXIT" in smc["signal"]:
        return {
            "status": "TRAP WARNING",
            "badge": f"⚠️ {smc['signal']}",
            "reason": smc["alert"],
            "zone_low": zone_low,
            "zone_high": zone_high,
        }

    dist_ema21_pct = abs(price - ema21) / ema21 * 100
    htf_bull = m15["trend"] == "BULLISH" and h1["trend"] == "BULLISH"
    htf_bear = m15["trend"] == "BEARISH" and h1["trend"] == "BEARISH"
    all_bull = m5["trend"] == "BULLISH" and htf_bull
    all_bear = m5["trend"] == "BEARISH" and htf_bear

    # ---- STEP 1: EARLY FAST ALERT (SO YOU DON'T MISS THE MOVE) ----
    if htf_bull and not all_bull:
        near_zone = dist_ema21_pct <= 0.25
        not_at_res = not (r1 > price and ((r1 - price) / price) * 100 <= 0.15)
        if near_zone and not_at_res and 45 <= rsi5 <= 60 and hist5 >= -2:
            return {
                "status": "OVEREXTENDED",
                "badge": "⚡ EARLY BUY ALERT (BE READY)",
                "reason": f"15M/1H BULLISH + Price EMA21 zone-e (₹{price}). 5M Green candle + MACD up cross holei entry nite paro!",
                "zone_low": zone_low,
                "zone_high": zone_high,
            }

    if htf_bear and not all_bear:
        near_zone = dist_ema21_pct <= 0.25
        not_at_sup = not (0 < s1 < price and ((price - s1) / price) * 100 <= 0.15)
        if near_zone and not_at_sup and 40 <= rsi5 <= 55 and hist5 <= 2:
            return {
                "status": "OVEREXTENDED",
                "badge": "⚡ EARLY SELL ALERT (BE READY)",
                "reason": f"15M/1H BEARISH + Price EMA21 zone-e (₹{price}). 5M Red candle + MACD down cross holei entry nite paro!",
                "zone_low": zone_low,
                "zone_high": zone_high,
            }

    # ---- STEP 2: CONFIRMED ENTRY + ANTI-REVERSAL GUARD ----
    if all_bull:
        if r1 > price and ((r1 - price) / price) * 100 <= 0.15:
            return {
                "status": "TRAP WARNING",
                "badge": "⚠️ NEAR RESISTANCE (R1) — DON'T BUY",
                "reason": f"Price ₹{price} ekdom R1 (₹{r1})-er kache! Breakout confirmation chara reverse hote pare.",
                "zone_low": zone_low,
                "zone_high": zone_high,
            }
        if oi_data.get("available") and pcr <= 0.75:
            return {
                "status": "TRAP WARNING",
                "badge": "⚠️ CALL WRITER TRAP",
                "reason": f"PCR {pcr}—Call Writers heavy, upore reverse er chance ache!",
                "zone_low": zone_low,
                "zone_high": zone_high,
            }
        if candle5 == "RED" or rsi5 < 50 or pa_bias == "BEARISH" or macd5 != "BULLISH" or "SHOOTING STAR" in pa_pattern:
            return {
                "status": "FALLING",
                "badge": "🔴 DON'T ENTER (REVERSAL RISK / WEAK MACD)",
                "reason": f"5M {candle5}, PA: {pa_pattern}, RSI {rsi5}, MACD {macd5}. Strong green confirmation-er wait koro.",
                "zone_low": zone_low,
                "zone_high": zone_high,
            }
        if dist_ema21_pct > 0.35 or rsi5 >= 66 or rsi15 >= 72:
            return {
                "status": "OVEREXTENDED",
                "badge": "🟠 DON'T CHASE (TOO FAR FROM EMA21)",
                "reason": f"Price EMA21 theke {dist_ema21_pct:.2f}% dure (RSI {rsi5}/{rsi15})—pullback chara entry niyo na.",
                "zone_low": zone_low,
                "zone_high": zone_high,
            }
        if dist_ema21_pct <= 0.35 and candle5 == "GREEN" and 50 <= rsi5 <= 65 and vol5 >= 0.8 and macd5 == "BULLISH":
            return {
                "status": "PULLBACK READY",
                "badge": "🟢 CONFIRMED PULLBACK BUY (SAFE)",
                "reason": f"R1 dure + 5M Green + MACD BULLISH + RSI {rsi5} + Vol {vol5}x + SMC: {smc['signal']}.",
                "zone_low": zone_low,
                "zone_high": zone_high,
            }

    elif all_bear:
        if 0 < s1 < price and ((price - s1) / price) * 100 <= 0.15:
            return {
                "status": "TRAP WARNING",
                "badge": "⚠️ NEAR SUPPORT (S1) — DON'T SELL",
                "reason": f"Price ₹{price} ekdom S1 (₹{s1})-er kache! Breakdown confirmation chara upore bounce hote pare.",
                "zone_low": zone_low,
                "zone_high": zone_high,
            }
        if oi_data.get("available") and pcr >= 1.3:
            return {
                "status": "TRAP WARNING",
                "badge": "⚠️ PUT WRITER TRAP",
                "reason": f"PCR {pcr}—Put Writers support-e ache, bounce er chance ache!",
                "zone_low": zone_low,
                "zone_high": zone_high,
            }
        if candle5 == "GREEN" or rsi5 > 50 or pa_bias == "BULLISH" or macd5 != "BEARISH" or "HAMMER" in pa_pattern:
            return {
                "status": "FALLING",
                "badge": "🟠 DON'T SELL (BOUNCE RISK / WEAK MACD)",
                "reason": f"5M {candle5}, PA: {pa_pattern}, RSI {rsi5}, MACD {macd5}. Strong red confirmation-er wait koro.",
                "zone_low": zone_low,
                "zone_high": zone_high,
            }
        if dist_ema21_pct > 0.35 or rsi5 <= 34 or rsi15 <= 28:
            return {
                "status": "OVEREXTENDED",
                "badge": "🟠 DON'T CHASE (TOO FAR FROM EMA21)",
                "reason": f"Price EMA21 theke {dist_ema21_pct:.2f}% dure (RSI {rsi5}/{rsi15})—pullback chara sell koro na.",
                "zone_low": zone_low,
                "zone_high": zone_high,
            }
        if dist_ema21_pct <= 0.35 and candle5 == "RED" and 35 <= rsi5 <= 50 and vol5 >= 0.8 and macd5 == "BEARISH":
            return {
                "status": "PULLBACK READY",
                "badge": "🔴 CONFIRMED PULLBACK SELL (SAFE)",
                "reason": f"S1 dure + 5M Red + MACD BEARISH + RSI {rsi5} + Vol {vol5}x + SMC: {smc['signal']}.",
                "zone_low": zone_low,
                "zone_high": zone_high,
            }

    return {
        "status": "NO SETUP",
        "badge": "🟡 WAIT / NO CLEAR SETUP",
        "reason": "Sob safety condition ekshathe mile ni—reversal er risk ache.",
        "zone_low": zone_low,
        "zone_high": zone_high,
    }


def fetch_mtf_bundle(smart_api, asset_name):
    if asset_name == "MCX CRUDEOILM (₹)":
        token, sym = get_mcx_front_month_token("CRUDEOILM")
        exchange, label = "MCX", f"MCX {sym} (₹)" if sym else "MCX CRUDEOILM (₹)"
    elif asset_name == "MCX NATURALGAS (₹)":
        token, sym = get_mcx_front_month_token("NATURALGAS")
        exchange, label = "MCX", f"MCX {sym} (₹)" if sym else "MCX NATURALGAS (₹)"
    elif asset_name == "NIFTY 50":
        token, exchange, label = "99926000", "NSE", "NIFTY 50"
    elif asset_name == "BANK NIFTY":
        token, exchange, label = "99926009", "NSE", "BANK NIFTY"
    else:
        token, exchange, label = "99919000", "BSE", "SENSEX"

    df_5m = get_candles(smart_api, exchange, token, "FIVE_MINUTE", days=5)
    time.sleep(0.5)
    df_15m = get_candles(smart_api, exchange, token, "FIFTEEN_MINUTE", days=7)
    time.sleep(0.5)
    df_1h = get_candles(smart_api, exchange, token, "ONE_HOUR", days=15)

    m5 = analyze_timeframe(df_5m)
    m15 = analyze_timeframe(df_15m)
    h1 = analyze_timeframe(df_1h)

    sr_df = df_15m if (df_15m is not None and len(df_15m) >= 20) else (df_1h if (df_1h is not None and len(df_1h) >= 20) else df_5m)
    sr = calculate_support_resistance(sr_df)

    spot_price = m5["price"] if m5["price"] > 0 else (m15["price"] if m15["price"] > 0 else h1["price"])
    time.sleep(0.5)
    oi_data = fetch_option_chain_oi(smart_api, asset_name, spot_price)
    smc = detect_smart_money(df_5m, df_15m, oi_data)
    pullback = evaluate_pullback(m5, m15, h1, sr, oi_data, smc)

    return {
        "label": label,
        "m5": m5,
        "m15": m15,
        "h1": h1,
        "sr": sr,
        "oi": oi_data,
        "smc": smc,
        "pullback": pullback,
    }
