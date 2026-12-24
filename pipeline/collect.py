"""매일 자료 수집: ETF 보유종목, 장기 시세(1985~), 환율·매크로, 기업 펀더멘털, 뉴스 RSS.

실행: .venv/bin/python -m pipeline.collect
결과: data/cache/*.csv, data/holdings/latest.json, data/fundamentals/latest.json, data/news_raw/<날짜>.json
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
import sys
import time
import urllib.parse

import pandas as pd
import requests
import yfinance as yf

from .config import (
    CACHE,
    COUNTRY_PREFIX,
    DATA,
    ETF_TICKER,
    EXCH_SUFFIX,
    FX_OF,
    HISTORY_START,
    HOLDINGS,
    INDUSTRY_NEWS,
    MACRO,
    US_EXCH,
    fx_tickers,
    universe,
)
from .profile import ANALYST_N, EXTRA_TICKERS, FUND_N, NAME_KO, NEWS_N, YAHOO_OVERRIDE

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}


def _today_kst() -> dt.date:
    return (dt.datetime.utcnow() + dt.timedelta(hours=9)).date()


def _write_json(path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(obj, ensure_ascii=False, indent=1, default=str), encoding="utf-8"
    )


# ---------------------------------------------------------------- holdings
def _num(x) -> float:
    try:
        return float(str(x).replace(",", "").replace("%", "").strip() or 0)
    except ValueError:
        return 0.0


def _clean_name(n: str) -> str:
    n = re.sub(r"\s+(INC|CORP|CORPORATION|LTD|PLC|SA|NV|AG|CO|CLASS [A-Z]|HOLDINGS?|GROUP|TECHNOLOGIES|TECHNOLOGY)\.?$", "", n.strip(), flags=re.I)
    n = re.sub(r"\s+(INC|CORP|LTD|PLC)\.?$", "", n.strip(), flags=re.I)
    return n.title() if n.isupper() else n


def _member(ticker: str, name: str, weight: float, exchange: str = "", ccy: str = "USD", sector: str = "") -> dict | None:
    t = (ticker or "").strip().upper()
    if not t or t in ("-", "CASH", "USD"):
        return None
    if t in YAHOO_OVERRIDE:
        y = YAHOO_OVERRIDE[t]
        if y is None:
            return {"id": re.sub(r"[^A-Z0-9]", "", t), "yahoo": None, "name": _clean_name(name), "weight_raw": weight,
                    "exchange": exchange, "ccy": ccy, "fx": None, "sector": sector}
        ccy, exchange = ("USD", "NASDAQ") if "." not in y else (ccy, exchange)
        suf = ""
    else:
        suf = EXCH_SUFFIX.get(exchange, "")
        if not suf and exchange and exchange not in US_EXCH:
            suf = None
        if suf is None:
            return {"id": re.sub(r"[^A-Z0-9]", "", t), "yahoo": None, "name": _clean_name(name), "weight_raw": weight,
                    "exchange": exchange, "ccy": ccy, "fx": FX_OF.get(ccy), "sector": sector}
        base = t.replace(".", "-") if not suf or suf in (".TO",) else t
        if suf == ".HK":
            base = t.zfill(4)
        y = base + suf
    pre = COUNTRY_PREFIX.get(suf, "")
    mid = re.sub(r"[^A-Z0-9]", "", t)
    return {"id": (pre + mid) if pre and mid[:1].isdigit() else mid, "yahoo": y, "name": _clean_name(name),
            "weight_raw": weight, "exchange": exchange, "ccy": ccy if suf else "USD",
            "fx": FX_OF.get(ccy) if suf else None, "sector": sector}


def _fetch_text(url: str) -> requests.Response:
    r = requests.get(url, headers=UA, timeout=60)
    r.raise_for_status()
    return r


def _holdings_ishares(url: str) -> dict:
    txt = _fetch_text(url).text
    lines = txt.splitlines()
    as_of = None
    for l in lines[:6]:
        if l.startswith("Fund Holdings as of"):
            as_of = str(pd.Timestamp(l.split(",", 1)[1].strip().strip('"')).date())
    hi = next(i for i, l in enumerate(lines) if l.startswith("Ticker,"))
    rows = [r for r in csv.DictReader(io.StringIO("\n".join(lines[hi:]))) if r.get("Name")]
    members, other, lines_out = [], 0.0, []
    for r in rows:
        w = _num(r.get("Weight (%)"))
        lines_out.append({"ticker": r.get("Ticker"), "name": r.get("Name"), "weight": w, "asset": r.get("Asset Class"),
                          "market_value": _num(r.get("Market Value"))})
        if r.get("Asset Class") != "Equity":
            other += w
            continue
        m = _member(r.get("Ticker"), r.get("Name"), w, r.get("Exchange") or "", r.get("Market Currency") or "USD", r.get("Sector") or "")
        if m:
            members.append(m)
    mv = sum(x["market_value"] for x in lines_out)
    return {"as_of": as_of, "members": members, "other_pct": other, "lines": lines_out, "net_assets_usd": mv}


# 현금 대용 지수선물(예: "XAE ENERGY DEC26"). 주식 바스켓에 넣지 않는다.
_CASH_NAME = re.compile(r"^(US DOLLAR|U\.S\. DOLLAR|CASH\b|.*MONEY MARKET)")
_FUTURE_NAME = re.compile(r"\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\d{2}\s*$")


def _holdings_ssga(url: str) -> dict:
    x = pd.read_excel(io.BytesIO(_fetch_text(url).content), header=None)
    as_of = None
    for v in x.iloc[:4, 1].astype(str):
        if v.startswith("As of"):
            as_of = str(pd.Timestamp(v.replace("As of", "").strip()).date())
    hi = next(i for i in range(10) if str(x.iloc[i, 0]).strip() == "Name")
    df = x.iloc[hi + 1:, :8]
    df.columns = [str(c).strip() for c in x.iloc[hi, :8]]
    df = df[df["Name"].notna() & df["Weight"].notna()]
    members, other, lines_out = [], 0.0, []
    for _, r in df.iterrows():
        w = _num(r["Weight"])
        t = str(r["Ticker"]).strip()
        # 이름에 DOLLAR 가 든 종목(달러제너럴·달러트리)을 현금으로 오인하지 않게 현금 표기만 본다(2026-12-24)
        cash = t in ("", "-", "nan", "CASH_USD") or bool(_CASH_NAME.match(str(r["Name"]).upper().strip()))
        future = bool(_FUTURE_NAME.search(str(r["Name"]).upper()))
        lines_out.append({"ticker": t, "name": r["Name"], "weight": w,
                          "asset": "Cash" if cash else ("Future" if future else "Equity")})
        if cash or future:
            other += w
            continue
        m = _member(t, str(r["Name"]), w, "NYSE", "USD", "")
        if m:
            members.append(m)
    return {"as_of": as_of, "members": members, "other_pct": other, "lines": lines_out}


def _holdings_direxion(url: str) -> dict:
    lines = _fetch_text(url).text.splitlines()
    shares = None
    for l in lines[:5]:
        if l.startswith("Shares Outstanding"):
            shares = _num(l.split(":")[1])
    hi = next(i for i, l in enumerate(lines) if l.startswith('"TradeDate"'))
    rows = list(csv.DictReader(io.StringIO("\n".join(lines[hi:]))))
    as_of = str(pd.Timestamp(rows[0]["TradeDate"].split()[0]).date()) if rows else None
    lines_out, expo, other = [], 0.0, 0.0
    for r in rows:
        w = _num(r.get("HoldingsPercent"))
        d = (r.get("SecurityDescription") or "").upper()
        tlt = (r.get("StockTicker") or "").upper() == "TLT" or "TLT SWAP" in d
        lines_out.append({"ticker": r.get("StockTicker") or "", "name": r.get("SecurityDescription"), "weight": w,
                          "swap": "SWAP" in d, "asset": "TLT" if tlt else "Cash", "market_value": _num(r.get("MarketValue"))})
        if tlt:
            expo += w
        else:
            other += w
    mv = sum(x["market_value"] for x in lines_out if x["asset"] == "Cash") + sum(
        x["market_value"] for x in lines_out if x["asset"] == "TLT" and not x["swap"])
    members = [{"id": "TLT", "yahoo": "TLT", "name": "iShares 20+ Year Treasury Bond ETF", "weight_raw": expo,
                "exchange": "NASDAQ", "ccy": "USD", "fx": None, "sector": "미국 장기국채"}]
    return {"as_of": as_of, "members": members, "other_pct": other, "lines": lines_out, "net_assets_usd": mv,
            "shares_outstanding": shares, "leverage": expo / 100.0}


def _holdings_single(url) -> dict:
    """보유 파일이 없는 단일 자산(금 현물·비트코인). 가격 티커 하나를 100% 로 둔다."""
    from . import profile as _p

    if _p.KIND == "btc":
        uid, en, ko, ex, sec, news = "BTC", "Bitcoin (USD)", "비트코인(달러/BTC)", "CRYPTO", "가상자산", ["bitcoin price", "비트코인 시세"]
    else:
        uid, en, ko, ex, sec, news = "GOLD", "Gold spot (USD/oz)", "금 현물(달러/온스)", "COMEX", "귀금속", ["gold price", "금 시세"]
    members = [{"id": uid, "yahoo": ETF_TICKER, "name": en, "weight_raw": 100.0,
                "exchange": ex, "ccy": "USD", "fx": None, "sector": sec, "news": news}]
    lines = [{"ticker": ETF_TICKER, "name": ko, "weight": 100.0, "swap": False, "asset": uid,
              "market_value": None}]
    return {"as_of": _today_kst().isoformat(), "members": members, "other_pct": 0.0, "lines": lines}


def fetch_holdings() -> dict:
    kind, url = HOLDINGS["kind"], HOLDINGS["url"]
    h = {"ishares": _holdings_ishares, "ssga": _holdings_ssga, "direxion": _holdings_direxion,
         "single": _holdings_single}[kind](url)
    mem = sorted(h["members"], key=lambda m: -m["weight_raw"])
    seen = set()
    uniq = []
    for m in mem:  # 같은 id 중복(복수 클래스) 합산
        if m["id"] in seen:
            next(u for u in uniq if u["id"] == m["id"])["weight_raw"] += m["weight_raw"]
            continue
        seen.add(m["id"])
        uniq.append(m)
    eq = sum(m["weight_raw"] for m in uniq if m.get("yahoo")) or 1.0
    for m in uniq:
        m["weight"] = m["weight_raw"] / eq if m.get("yahoo") else 0.0
        m["name_ko"] = NAME_KO.get(m["id"])
    shares = h.get("shares_outstanding")
    na = h.get("net_assets_usd")
    return {
        "as_of": h["as_of"],
        "file_date": h["as_of"] or _today_kst().isoformat(),
        "source": kind,
        "members": uniq,
        "exposure_pct": {m["id"]: round(m["weight_raw"], 3) for m in uniq},
        "weights": {m["id"]: m["weight"] for m in uniq if m["weight"] > 0},
        "equity_exposure_pct": round(sum(m["weight_raw"] for m in uniq), 2),
        "cash_tbill_pct": round(h.get("other_pct", 0), 2),
        "net_assets_usd": na,
        "shares_outstanding": shares,
        "nav_per_share": (na / shares) if na and shares else None,
        "leverage": h.get("leverage"),
        "lines": h["lines"],
    }


# ---------------------------------------------------------------- prices

def clean_fx(close):
    """야후 환율(=X)의 튀는 틱 제거. TWD=X 가 2014-12-31 에 3.67(실제 약 31.7)로 찍혀
    대만 종목 USD 월수익이 +700% 넘게 계산된 적이 있다(2026-11-30). 21일 중앙값에서 20% 넘게 벗어난 값은 결측."""
    for col in [c for c in close.columns if str(c).endswith("=X")]:
        s = close[col]
        med = s.rolling(21, center=True, min_periods=5).median()
        bad = (s / med - 1).abs() > 0.20
        if bad.any():
            print("환율 이상치 제거:", col, [str(d.date()) for d in s.index[bad]][:5])
            close.loc[bad, col] = float("nan")
    return close

def fetch_prices() -> pd.DataFrame:
    U = universe()
    tickers = (
        [u["yahoo"] for u in U if u.get("yahoo")]
        + [m["yahoo"] for m in MACRO]
        + fx_tickers(U)
        + [ETF_TICKER]
        + list(EXTRA_TICKERS)
    )
    tickers = sorted(set(tickers))
    last = None
    for attempt in range(3):
        try:
            df = yf.download(
                tickers,
                start=HISTORY_START,
                interval="1d",
                auto_adjust=True,
                progress=False,
                threads=True,
            )
            close = df["Close"]
            if close.dropna(how="all").shape[0] > 500:
                break
        except Exception as e:  # 네트워크 일시 오류
            last = e
        time.sleep(5 * (attempt + 1))
    else:
        raise RuntimeError("야후 시세 다운로드 실패: %s" % last)
    close = close.sort_index()
    close.index = pd.to_datetime(close.index).tz_localize(None)
    close = clean_fx(close)
    CACHE.mkdir(parents=True, exist_ok=True)
    close.to_csv(CACHE / "prices_daily.csv")
    return close


def fetch_fundamentals() -> dict:
    keys = [
        "marketCap",
        "trailingPE",
        "forwardPE",
        "priceToBook",
        "bookValue",
        "profitMargins",
        "operatingMargins",
        "grossMargins",
        "revenueGrowth",
        "earningsGrowth",
        "returnOnEquity",
        "debtToEquity",
        "targetMeanPrice",
        "targetHighPrice",
        "targetLowPrice",
        "numberOfAnalystOpinions",
        "recommendationKey",
        "currentPrice",
        "fiftyTwoWeekHigh",
        "fiftyTwoWeekLow",
        "dividendYield",
        "enterpriseToEbitda",
        "freeCashflow",
        "totalRevenue",
        "currency",
    ]
    out = {}
    U = [u for u in universe() if u.get("yahoo")][:FUND_N]
    keys = keys + ["industry", "sector", "longName", "shortName"]
    for u in U + [{"id": ETF_TICKER, "yahoo": ETF_TICKER}]:
        if not u.get("yahoo"):
            continue
        try:
            info = yf.Ticker(u["yahoo"]).info or {}
        except Exception as e:
            out[u["id"]] = {"error": str(e)[:200]}
            continue
        out[u["id"]] = {k: info.get(k) for k in keys}
        # 분기 실적(최근 4~5개 분기) — 사이클 방향 확인용
        try:
            q = yf.Ticker(u["yahoo"]).quarterly_income_stmt
            if q is not None and not q.empty:
                rows = {}
                for lab in [
                    "Total Revenue",
                    "Operating Income",
                    "Gross Profit",
                    "Net Income",
                ]:
                    if lab in q.index:
                        rows[lab] = {
                            str(c.date()): (None if pd.isna(v) else float(v))
                            for c, v in q.loc[lab].items()
                        }
                out[u["id"]]["quarterly"] = rows
        except Exception:
            pass
        time.sleep(0.5)
    return out


# ---------------------------------------------------------------- news (RSS)
def _google_news(query: str, lang: str) -> list:
    import feedparser

    if lang == "ko":
        params = {"q": query + " when:3d", "hl": "ko", "gl": "KR", "ceid": "KR:ko"}
    else:
        params = {"q": query + " when:3d", "hl": "en-US", "gl": "US", "ceid": "US:en"}
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(params)
    try:
        r = requests.get(url, headers=UA, timeout=30)
        feed = feedparser.parse(r.content)
    except Exception:
        return []
    items = []
    for e in feed.entries[:15]:
        src = getattr(e, "source", None)
        items.append(
            {
                "title": re.sub(r"\s+-\s+[^-]+$", "", e.get("title", "")).strip(),
                "source": (
                    src.get("title")
                    if isinstance(src, dict)
                    else getattr(src, "title", None)
                )
                or "",
                "url": e.get("link"),
                "published": e.get("published"),
            }
        )
    return items


def fetch_news() -> dict:
    bucket = {}
    seen = set()

    def add(key, items):
        for it in items:
            k = it["title"].lower()[:90]
            if not it["title"] or k in seen:
                continue
            seen.add(k)
            bucket.setdefault(key, []).append(it)

    for u in [u for u in universe() if u.get("yahoo")][:NEWS_N]:
        qs = u.get("news") or ['"%s" stock' % u["name"]]
        if u.get("ccy") == "KRW" and u.get("name_ko"):
            qs = qs + [u["name_ko"]]
        for q in qs:
            lang = "ko" if re.search(r"[가-힣]", q) else "en"
            add(u["id"], _google_news(q, lang))
            time.sleep(0.4)
    for q in INDUSTRY_NEWS:
        lang = "ko" if re.search(r"[가-힣]", q) else "en"
        add("INDUSTRY", _google_news(q, lang))
        time.sleep(0.4)
    return {
        "collected_at": dt.datetime.now().isoformat(timespec="seconds"),
        "by_key": bucket,
    }


# ---------------------------------------------------------------- analyst actions (US 상장)
def fetch_analyst_actions(days: int = 180) -> dict:
    """야후 애널리스트 의견·목표가 변경 이력(증권사, 등급, 목표가). 비정상 목표가(현재가 6배↑, 0.15배↓)는 표시."""
    out = {}
    cut = pd.Timestamp.today() - pd.Timedelta(days=days)
    us = [u for u in universe() if u.get("yahoo") and "." not in u["yahoo"] and u.get("ccy") == "USD"][:ANALYST_N]
    for i, tk in [(u["id"], u["yahoo"]) for u in us]:
        try:
            t = yf.Ticker(tk)
            u = t.upgrades_downgrades
            px = float(t.fast_info.get("lastPrice") or 0)
        except Exception as e:
            out[i] = {"error": str(e)[:200]}
            continue
        rows = []
        if u is not None and len(u):
            u = u.copy()
            u.index = pd.to_datetime(u.index).tz_localize(None)
            u = u[u.index >= cut].sort_index(ascending=False)
            for d, r in u.iterrows():
                tgt = float(r.get("currentPriceTarget") or 0) or None
                prior = float(r.get("priorPriceTarget") or 0) or None
                odd = bool(tgt and px and (tgt > px * 6 or tgt < px * 0.15))
                rows.append({"date": str(d.date()), "firm": r.get("Firm"), "to": r.get("ToGrade"), "from": r.get("FromGrade"),
                             "action": r.get("Action"), "pt_action": r.get("priceTargetAction"), "target": tgt, "prior": prior,
                             "suspect": odd})
        out[i] = {"price": px, "actions": rows}
        time.sleep(0.5)
    return out


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    day = _today_kst().isoformat()
    steps = [a for a in argv if not a.startswith("-")] or [
        "holdings",
        "prices",
        "fundamentals",
        "news",
        "analysts",
        "onchain",
    ]
    if "holdings" in steps:
        try:
            h = fetch_holdings()
            _write_json(DATA / "holdings" / "latest.json", h)
            _write_json(DATA / "holdings" / ("%s.json" % h["file_date"]), h)
        except Exception as e:  # 운용사 사이트 장애·네트워크 지연: 전날 보유종목으로 계속
            prev = DATA / "holdings" / "latest.json"
            if not prev.exists():
                raise
            print("holdings 다운로드 실패, 이전 보유종목 사용:", repr(e)[:200])
            h = json.loads(prev.read_text(encoding="utf-8"))
        print("holdings", h["as_of"], len(h["members"]), "members, top:", [(m["id"], round(m["weight"], 3)) for m in h["members"][:6]])
    if "prices" in steps:
        c = fetch_prices()
        print("prices", c.index[0].date(), c.index[-1].date(), c.shape)
    if "fundamentals" in steps:
        f = fetch_fundamentals()
        _write_json(DATA / "fundamentals" / "latest.json", {"as_of": day, "data": f})
        print("fundamentals", len(f))
    if "news" in steps:
        n = fetch_news()
        _write_json(DATA / "news_raw" / ("%s.json" % day), n)
        print("news", {k: len(v) for k, v in n["by_key"].items()})
    from . import profile as _p

    if "onchain" in steps and _p.KIND == "btc":
        from .onchain import fetch_onchain

        prev = DATA / "fundamentals" / "onchain.json"
        o = fetch_onchain()
        if not o.get("indicators") and prev.exists():  # 자료원 전부 장애: 전날 값 유지
            print("onchain 수집 실패, 이전 값 사용:", o.get("errors"))
        else:
            _write_json(prev, o)
        print("onchain", [r["name"] for r in o.get("indicators", [])], o.get("errors") or "")
    if "analysts" in steps:
        a = fetch_analyst_actions()
        _write_json(DATA / "research" / "analyst_actions.json", {"as_of": day, "data": a})
        print("analysts", {k: len(v.get("actions", [])) for k, v in a.items()})
    return 0


if __name__ == "__main__":
    sys.exit(main())
