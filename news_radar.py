# news_radar.py — Free Live Bengali Market News & Impact Alert (F&O + MCX)
import urllib.parse
import xml.etree.ElementTree as ET
import requests
from datetime import datetime

HIGH_IMPACT_WORDS = [
    # English
    "opec", "eia", "inventory", "fed", "fomc", "interest rate", "inflation", "cpi",
    "war", "strike", "attack", "sanction", "ban", "tariff", "crash", "surge", "plunge",
    "rbi", "policy", "budget", "gdp", "recession", "fii", "dii", "expiry", "nifty", "sensex",
    "bank nifty", "crude", "oil", "natural gas",
    # Bengali
    "যুদ্ধ", "হামলা", "নিষেধাজ্ঞা", "বাজেট", "আরবিআই", "সুদের হার", "মুদ্রাস্ফীতি", "ধস",
    "পতন", "মন্দা", "নিফটি", "সেনসেক্স", "ব্যাংক নিফটি", "শেয়ার বাজার", "শেয়ার বাজার",
    "অপরিশোধিত তেল", "ক্রুড অয়েল", "প্রাকৃতিক গ্যাস", "ফেড", "এফআইআই", "ব্রেকিং"
]

BULLISH_WORDS = [
    # English
    "surge", "jump", "rally", "rise", "gains", "cut output", "supply cut", "boom",
    "bullish", "high", "upgrade", "rate cut", "stimulus", "record",
    # Bengali
    "উত্থান", "লাফ", "তেজি", "বাড়ল", "বাড়ল", "বুলিস", "রেকর্ড", "বৃদ্ধি", "মুনাফা", "সবুজ"
]

BEARISH_WORDS = [
    # English
    "fall", "drop", "plunge", "crash", "slump", "decline", "surplus", "oversupply",
    "rate hike", "bearish", "low", "downgrade", "fear", "recession", "selloff",
    # Bengali
    "পতন", "ধস", "কমল", "বিয়ারিশ", "বিয়ারিশ", "মন্দা", "ক্ষতি", "লাল", "বিক্রি", "চাপ"
]

QUERY_MAP = {
    "MCX CRUDEOILM (₹)": "অপরিশোধিত তেল OR ক্রুড অয়েল OR তেলের দাম OR OPEC",
    "MCX NATURALGAS (₹)": "প্রাকৃতিক গ্যাস OR ন্যাচারাল গ্যাস OR গ্যাসের দাম",
    "NIFTY 50": "নিফটি ৫০ OR শেয়ার বাজার OR স্টক মার্কেট OR FII",
    "BANK NIFTY": "ব্যাংক নিফটি OR আরবিআই OR ব্যাংকিং শেয়ার OR সুদের হার",
    "SENSEX": "সেনসেক্স OR শেয়ার বাজার OR স্টক মার্কেট OR বাজেট",
}

def fetch_market_news(asset_name, max_items=6):
    query = QUERY_MAP.get(asset_name, "শেয়ার বাজার OR নিফটি OR সেনসেক্স")
    encoded_q = urllib.parse.quote(query)
    # Google News RSS — Bengali (India)
    url = f"https://news.google.com/rss/search?q={encoded_q}&hl=bn&gl=IN&ceid=IN:bn"

    news_list = []
    high_impact_count = 0
    bull_score = 0
    bear_score = 0

    try:
        res = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        if res.status_code != 200:
            return {
                "ok": False, "items": [], "summary": "বাংলা নিউজ ফিড লোড করা যায়নি।",
                "bias": "NEUTRAL", "high_impact_count": 0
            }

        root = ET.fromstring(res.content)
        items = root.findall(".//item")[:max_items]

        for item in items:
            title = item.find("title").text if item.find("title") is not None else ""
            link = item.find("link").text if item.find("link") is not None else "#"
            pub_date = item.find("pubDate").text if item.find("pubDate") is not None else ""

            t_low = title.lower()
            is_high = any(w in t_low for w in HIGH_IMPACT_WORDS)
            is_bull = any(w in t_low for w in BULLISH_WORDS)
            is_bear = any(w in t_low for w in BEARISH_WORDS)

            if is_high:
                high_impact_count += 1
                impact = "🔴 HIGH IMPACT"
            else:
                impact = "🟡 NORMAL"

            if is_bull and not is_bear:
                sentiment = "🟢 বুলিশ (উপরে যাওয়ার সম্ভাবনা)"
                bull_score += 2 if is_high else 1
            elif is_bear and not is_bull:
                sentiment = "🔴 বিয়ারিশ (নিচে নামার সম্ভাবনা)"
                bear_score += 2 if is_high else 1
            else:
                sentiment = "⚪ মিশ্র / সাইডওয়েজ"

            news_list.append({
                "title": title,
                "link": link,
                "pub_date": pub_date[:22] if pub_date else "",
                "impact": impact,
                "sentiment": sentiment,
            })

        if bull_score > bear_score + 1:
            bias = "BULLISH"
            summary = "বাংলা নিউজ সেন্টিমেন্ট পজিটিভ—মার্কেটে আপসাইড মোমেন্টাম থাকার সম্ভাবনা বেশি।"
        elif bear_score > bull_score + 1:
            bias = "BEARISH"
            summary = "বাংলা নিউজ সেন্টিমেন্ট নেগেটিভ—মার্কেটে প্রেশার বা পতন হতে পারে।"
        elif high_impact_count >= 2:
            bias = "VOLATILE"
            summary = "একাধিক HIGH IMPACT খবর চলছে! বড় আপ-ডাউন (spike) ও ফেকআউট হতে পারে, সাবধানে ট্রেড করো।"
        else:
            bias = "NEUTRAL"
            summary = "খবরের প্রভাব সাধারণ—টেকনিক্যাল ও প্রাইস অ্যাকশন ফলো করো।"

        return {
            "ok": True,
            "items": news_list,
            "summary": summary,
            "bias": bias,
            "high_impact_count": high_impact_count,
            "updated_at": datetime.now().strftime("%H:%M:%S"),
        }
    except Exception as e:
        return {
            "ok": False, "items": [], "summary": f"News error: {e}",
            "bias": "NEUTRAL", "high_impact_count": 0
        }
        
