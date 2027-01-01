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
