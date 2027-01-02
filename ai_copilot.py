import os
import requests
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

# 1-minute auto-refresh (Auto Reading Mode)
st_autorefresh(interval=60 * 1000, key="auto_refresh")

# ---- NTFY PHONE ALARM CONFIG ----
NTFY_TOPIC = "subhajit_trade_alarm_2027"

def send_phone_alarm(title, message, priority="urgent", tags="rotating_light,chart_with_upwards_trend"):
    try:
        res = requests.post(
            f"https://ntfy.sh/{NTFY_TOPIC}",
            data=message.encode("utf-8"),
            headers={
                "Title": title,
                "Priority": priority,
                "Tags": tags,
            },
            timeout=5,
        )
        return res.status_code == 200
    except Exception:
        return False

def get_trade_plan(asset_name, spot_price, pb_badge):
    if spot_price <= 0:
        return None
    if "CRUDEOILM" in asset_name:
        step = 50
    elif "NATURALGAS" in asset_name:
        step = 5
    elif "NIFTY 50" in asset_name:
        step = 50
    else:  # BANK NIFTY, SENSEX
        step = 100

    atm_strike = int(round(spot_price / step) * step)
    is_buy = "BUY" in pb_badge
    is_sell = "SELL" in pb_badge

    if is_buy:
        opt_type = "CE"
        sl_spot = round(spot_price - 10, 2)
        target_spot = round(spot_price + 20, 2)
    elif is_sell:
        opt_type = "PE"
        sl_spot = round(spot_price + 10, 2)
        target_spot = round(spot_price - 20, 2)
    else:
        return {
            "strike": f"{atm_strike} (CE/PE)",
            "side": "WAIT",
            "entry": round(spot_price, 2),
            "sl": "10 Pts (Option)",
            "target": "20 Pts (1:2 RR)",
        }

    return {
        "strike": f"{atm_strike} {opt_type}",
        "side": "BUY" if is_buy else "SELL",
        "entry": round(spot_price, 2),
        "sl": f"10 Pts (Spot ~₹{sl_spot})",
        "target": f"20 Pts (Spot ~₹{target_spot})",
    }

if "last_alert_key" not in st.session_state:
    st.session_state["last_alert_key"] = ""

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

@st.cache_data(ttl=300, show_spinner=False)
def get_cached_news(asset_name):
    return fetch_market_news(asset_name, max_items=6)

@st.cache_data(ttl=60, show_spinner=False)
def get_cached_mtf(_smart_api, asset_name):
    return fetch_mtf_bundle(_smart_api, asset_name)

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
        st.cache_resource.clear()
        st.rerun()

    if st.button("🔔 Test Phone Alarm (ntfy)", use_container_width=True):
        ok = send_phone_alarm(
            "TEST: AI Trading Co-Pilot",
            "Tomar phone-er sathe ntfy alarm safolbhabe connect hoyeche! ✅",
            priority="urgent",
            tags="rotating_light,white_check_mark",
        )
        if ok:
            st.success("Phone-e test alarm geche!")
        else:
            st.error("ntfy send failed. Internet check koro.")

    st.divider()
    st.markdown("### 🛡️ Fixed 10-Point Risk Settings")
    capital = st.number_input("Total Capital (₹)", min_value=1000, value=15000, step=1000)
    risk_pct = st.slider("Per-Trade Risk Limit (%)", 0.25, 5.0, 0.75, 0.25)
    st.caption(f"Fixed SL: **10 Points** | Max Risk: **₹{capital * (risk_pct / 100):,.2f}**")

if smart_api is None:
    st.stop()

st.title("Auto Live MTF AI Trading Co-Pilot (v7.3)")
st.caption("Auto-Read (60s) • 2-Step ntfy Alarm • Auto Strike/SL/Target • MACD • Smart Money • PA • Option Chain OI • বাংলা নিউজ")

with st.spinner("Live MTF, Smart Money, OI & বাংলা নিউজ load hochhe..."):
    data = get_cached_mtf(smart_api, selected_asset)
    news_data = get_cached_news(selected_asset)

# ---- TOP HIGH-IMPACT NEWS ALERT BANNER ----
if isinstance(news_data, dict) and news_data.get("ok") and news_data.get("high_impact_count", 0) >= 2:
    st.error(
        f"🚨 **NEWS VOLATILITY ALERT ({news_data['high_impact_count']} High-Impact News):** "
        f"{news_data['summary']} বিস্তারিত দেখতে **'📰 বাংলা নিউজ ও ইম্প্যাক্ট'** ট্যাব খোলো।"
    )
elif isinstance(news_data, dict) and news_data.get("ok") and news_data.get("bias") in ("BULLISH", "BEARISH"):
    st.warning(f"📰 **News Bias: {news_data['bias']}** — {news_data['summary']}")

# ---- SAFETY CHECK AGAINST EMPTY/BAD CACHE ----
if not isinstance(data, dict) or not isinstance(data.get("m5"), dict):
    st.warning("Market data ei muhurte load hoyni. Ektu por **'🔄 Refresh All Data & News'** button-e click koro.")
    st.stop()

# ---- AUTO TRADE PLAN & 2-STEP PHONE ALARM TRIGGER ----
pb = data.get("pullback", {})
pb_badge = pb.get("badge", "")
pb_reason = pb.get("reason", "")
current_price = data.get("m5", {}).get("price", 0.0)
trade_plan = get_trade_plan(selected_asset, current_price, pb_badge)

is_early = ("EARLY BUY ALERT" in pb_badge) or ("EARLY SELL ALERT" in pb_badge)
is_confirmed = ("CONFIRMED PULLBACK BUY" in pb_badge) or ("CONFIRMED PULLBACK SELL" in pb_badge)

if (is_early or is_confirmed) and trade_plan:
    alert_key = f"{selected_asset}|{pb_badge}"
    if st.session_state["last_alert_key"] != alert_key:
        if is_confirmed:
            prio = "urgent"
            tags = "rotating_light,rocket"
            prefix = "🔥 CONFIRMED ENTRY"
        else:
            prio = "high"
            tags = "warning,eyes"
            prefix = "⚡ BE READY"

        alarm_msg = (
            f"Strike: {trade_plan['strike']} ({trade_plan['side']})\n"
            f"Entry (Spot): ₹{trade_plan['entry']}\n"
            f"SL: {trade_plan['sl']}\n"
            f"Target: {trade_plan['target']}\n"
            f"Reason: {pb_reason}\n"
            f"Time: {datetime.now().strftime('%H:%M:%S')}"
        )
        ok = send_phone_alarm(
            f"{prefix} | {selected_asset}",
            alarm_msg,
            priority=prio,
            tags=tags,
        )
        if ok:
            st.session_state["last_alert_key"] = alert_key
            st.toast(f"📲 ফোনে অ্যালার্ম গেছে ({prio.upper()}): {trade_plan['strike']}", icon="🔔")
else:
    st.session_state["last_alert_key"] = ""

# ---- MAIN TABS ----
tab_live, tab_smc, tab_news, tab_journal = st.tabs([
    "📊 Live Dashboard & Alerts",
    "🦈 Smart Money, PA & Writer OI",
    "📰 বাংলা নিউজ ও ইম্প্যাক্ট",
    "📓 Trade Journal & Notes",
])

with tab_live:
    score = 50 + sum(
        w if data.get(k, {}).get("trend") == "BULLISH" else (-w if data.get(k, {}).get("trend") == "BEARISH" else 0)
        for k, w in [("m5", 20), ("m15", 15), ("h1", 15)]
    )
    st.subheader(f"📊 Multi-Timeframe Live Status — {data.get('label', selected_asset)}")
    c1, c2, c3 = st.columns(3)
    for col, title, info in [
        (c1, "5 Min Trend", data["m5"]),
        (c2, "15 Min Trend", data["m15"]),
        (c3, "1 Hour Trend", data["h1"]),
    ]:
        with col:
            st.markdown(f"**{title}**")
            st.markdown(f"## {info['color']} {info['trend']}")
            st.caption(
                f"RSI: {info.get('rsi', 50.0)} | MACD: {info.get('macd_status', 'NEUTRAL')} ({info.get('macd', 0.0)}) | "
                f"Vol: {info.get('vol_ratio', 1.0)}x | {info.get('pa', {}).get('pattern', 'NO DATA')}"
            )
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
        fig.update_layout(height=270, margin=dict(l=20, r=20, t=45, b=10))
        st.plotly_chart(fig, use_container_width=True)

    with m2:
        st.subheader("🎯 Final Combined Alert")
        if pb["status"] == "PULLBACK READY":
            st.success(f"**{pb['badge']}**\n\n{pb['reason']}")
        elif pb["status"] in ("FALLING", "TRAP WARNING"):
            st.error(f"**{pb['badge']}**\n\n{pb['reason']}")
        elif pb["status"] == "OVEREXTENDED":
            st.warning(f"**{pb['badge']}**\n\n{pb['reason']}")
        else:
            st.info(f"**{pb['badge']}**\n\n{pb['reason']}")

        p1, p2, p3 = st.columns(3)
        p1.metric("Current Price", f"₹{data['m5']['price']}")
        p2.metric("Ideal Zone Low", f"₹{pb['zone_low']}")
        p3.metric("Ideal Zone High", f"₹{pb['zone_high']}")

        if trade_plan:
            st.markdown("#### 📌 Suggested Trade Plan (1:2 Risk-Reward)")
            tp1, tp2, tp3, tp4 = st.columns(4)
            tp1.metric("Strike (ATM)", trade_plan["strike"])
            tp2.metric("Entry (Spot)", f"₹{trade_plan['entry']}")
            tp3.metric("Stop Loss", trade_plan["sl"])
            tp4.metric("Target", trade_plan["target"])

    st.divider()
    sr = data["sr"]
    st.subheader("🧱 Live Support & Resistance (15M Swing Levels)")
    s1, s2, s3, s4 = st.columns(4)
    s1.metric("🔴 R2", f"₹{sr['r2']}")
    s2.metric("🟠 R1", f"₹{sr['r1']}")
    s3.metric("🟢 S1", f"₹{sr['s1']}")
    s4.metric("🔵 S2", f"₹{sr['s2']}")

with tab_smc:
    st.subheader("🦈 Smart Money (Big Player) Entry / Exit Radar")
    smc = data["smc"]
    if smc["bias"] == "BULLISH":
        st.success(f"**{smc['signal']}**\n\n{smc['alert']}")
    elif smc["bias"] == "BEARISH":
        st.error(f"**{smc['signal']}**\n\n{smc['alert']}")
    else:
        st.info(f"**{smc['signal']}**\n\n{smc['alert']}")

    sm1, sm2, sm3 = st.columns(3)
    sm1.metric("5M Volume Spike", f"{smc['vol_spike']}x")
    sm2.metric("Order Block Low", f"₹{smc['ob_low']}")
    sm3.metric("Order Block High", f"₹{smc['ob_high']}")

    st.divider()
    st.subheader("🔥 Call Writer vs Put Writer OI Battle")
    oi = data["oi"]
    if oi["available"]:
        o1, o2, o3 = st.columns(3)
        o1.metric("Live PCR", oi["pcr"])
        o2.metric("Total Call OI", f"{oi['ce_oi']:,}")
        o3.metric("Total Put OI", f"{oi['pe_oi']:,}")
        st.dataframe(pd.DataFrame(oi["strikes"]), use_container_width=True)
    else:
        st.warning(oi["alert"])

with tab_news:
    st.subheader(f"📰 লাইভ বাংলা মার্কেট নিউজ ও ইম্প্যাক্ট — {selected_asset}")
    if isinstance(news_data, dict) and news_data.get("ok") and news_data.get("items"):
        n1, n2, n3 = st.columns(3)
        n1.metric("Overall News Bias", news_data["bias"])
        n2.metric("High-Impact News", news_data["high_impact_count"])
        n3.metric("Last Updated", news_data.get("updated_at", ""))

        st.info(news_data["summary"])
        st.divider()

        for item in news_data["items"]:
            st.markdown(f"**{item['impact']} | {item['sentiment']}**")
            st.markdown(f"[{item['title']}]({item['link']})")
            if item["pub_date"]:
                st.caption(f"🕒 {item['pub_date']}")
            st.markdown("---")
    else:
        st.warning(news_data.get("summary", "নিউজ লোড হয়নি।") if isinstance(news_data, dict) else "নিউজ লোড হয়নি।")

with tab_journal:
    st.subheader("📓 Add Trade Note & Lesson")
    j_df = load_journal()
    with st.form("journal_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        j_inst = c1.text_input("Instrument", value="CRUDEOILM 7600 CE")
        j_side = c2.selectbox("Side", ["BUY", "SELL"])
        j_qty = c3.number_input("Qty / Lot Size", min_value=1, value=10)
        c4, c5, c6 = st.columns(3)
        j_entry = c4.number_input("Entry Price (₹)", min_value=0.0, value=281.70, step=0.1)
        j_exit = c5.number_input("Exit Price (₹)", min_value=0.0, value=272.90, step=0.1)
        j_tag = c6.selectbox(
            "Mistake / Setup Tag",
            [
                "Followed Rules (Good)",
                "Traded During High-Impact News",
                "Entered Against Smart Money",
                "Red Candle Entry",
                "OI Trap Ignored",
                "FOMO Top/Bottom",
                "Normal SL Hit",
            ],
        )
        j_note = st.text_area("Tomar Note")
        if st.form_submit_button("💾 Save Trade", use_container_width=True):
            pnl = (j_exit - j_entry) * j_qty if j_side == "BUY" else (j_entry - j_exit) * j_qty
            res = "WIN" if pnl > 0 else ("LOSS" if pnl < 0 else "BREAKEVEN")
            new_row = pd.DataFrame(
                [
                    {
                        "Date_Time": datetime.now().strftime("%Y-%m-%d %H:%M"),
                        "Instrument": j_inst,
                        "Side": j_side,
                        "Qty_LotSize": j_qty,
                        "Entry": round(j_entry, 2),
                        "Exit": round(j_exit, 2),
                        "PnL_INR": round(pnl, 2),
                        "Result": res,
                        "Mistake_Tag": j_tag,
                        "Note": j_note,
                    }
                ]
            )
            j_df = pd.concat([new_row, j_df], ignore_index=True)
            save_journal(j_df)
            st.success(f"Saved! P&L: ₹{pnl:,.2f} ({res})")

    if not j_df.empty:
        st.dataframe(j_df, use_container_width=True)
        st.download_button(
            "⬇️ Download Journal CSV",
            data=j_df.to_csv(index=False).encode("utf-8"),
            file_name="subhajit_trade_journal.csv",
            mime="text/csv",
        )
