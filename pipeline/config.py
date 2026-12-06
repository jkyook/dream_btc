"""공통 설정. ETF 별 차이는 pipeline/profile.py 에만 둔다."""
from __future__ import annotations

import json
from pathlib import Path

from .profile import (  # noqa: F401
    ETF_FEE,
    ETF_NAME,
    ETF_TICKER,
    HISTORY_START,
    HOLDINGS,
    INDUSTRY_NEWS,
    KIND,
    MACRO,
    SLUG,
    UI,
)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CACHE = DATA / "cache"
SITE_DATA = ROOT / "site" / "data"

HORIZONS = [6, 12, 24, 36, 60]  # 개월

# 현지통화 → 야후 환율 티커(현지통화 per USD)
FX_OF = {
    "KRW": "KRW=X",
    "JPY": "JPY=X",
    "TWD": "TWD=X",
    "CNY": "CNY=X",
    "HKD": "HKD=X",
    "EUR": "EUR=X",
    "GBP": "GBP=X",
    "CHF": "CHF=X",
    "CAD": "CAD=X",
    "AUD": "AUD=X",
    "SEK": "SEK=X",
    "NOK": "NOK=X",
    "DKK": "DKK=X",
    "ILS": "ILS=X",
    "INR": "INR=X",
    "AED": "AED=X",
    "SGD": "SGD=X",
}

# iShares 거래소명 → 야후 접미사
EXCH_SUFFIX = {
    "Taiwan Stock Exchange": ".TW",
    "Gretai Securities Market": ".TWO",
    "Korea Exchange (Stock Market)": ".KS",
    "Korea Exchange (Kosdaq)": ".KQ",
    "Tokyo Stock Exchange": ".T",
    "Nyse Euronext - Euronext Paris": ".PA",
    "Euronext Amsterdam": ".AS",
    "Xetra": ".DE",
    "London Stock Exchange": ".L",
    "SIX Swiss Exchange": ".SW",
    "Toronto Stock Exchange": ".TO",
    "Asx - All Markets": ".AX",
    "Hong Kong Exchanges And Clearing Ltd": ".HK",
    "Shanghai Stock Exchange": ".SS",
    "Shenzhen Stock Exchange": ".SZ",
    "Tel Aviv Stock Exchange": ".TA",
    "Borsa Italiana": ".MI",
    "Bolsa De Madrid": ".MC",
    "Nasdaq Omx Helsinki Ltd.": ".HE",
    "Omx Nordic Exchange Copenhagen A/S": ".CO",
    "Nasdaq Omx Nordic": ".ST",
    "Oslo Bors Asa": ".OL",
    "Abu Dhabi Securities Exchange": ".AD",
    "National Stock Exchange Of India": ".NS",
    "Singapore Exchange": ".SI",
}
US_EXCH = {
    "NASDAQ",
    "NYSE",
    "New York Stock Exchange Inc.",
    "Cboe BZX formerly known as BATS",
    "NYSE Arca",
    "NYSE MKT LLC",
    "Nyse Mkt Llc",
}
COUNTRY_PREFIX = {
    ".TW": "TW",
    ".TWO": "TW",
    ".KS": "KR",
    ".KQ": "KR",
    ".T": "JP",
    ".HK": "HK",
    ".SS": "CN",
    ".SZ": "CN",
}


def universe() -> list:
    """data/holdings/latest.json 의 members(비중 내림차순). collect 가 만든다."""
    p = DATA / "holdings" / "latest.json"
    if not p.exists():
        return []
    return json.loads(p.read_text(encoding="utf-8")).get("members", [])


def fx_tickers(members: list) -> list:
    return sorted({m["fx"] for m in members if m.get("fx")})
