"""비트코인 온체인·채굴·심리·레버리지 지표(자동 수집, 2026-12-07~).

무료 공개 자료만 쓴다(키 없음). 실패한 항목은 비워 두고 나머지로 계속한다.
- MVRV(시장가 ÷ 실현가)·해시레이트·가격: CoinMetrics 커뮤니티 API
- Puell 배수(채굴 수입 ÷ 1년 평균): blockchain.info 채굴자 수입
- 다음 난이도 조정: mempool.space
- 공포·탐욕 지수: alternative.me
- 스테이블코인 시가총액: DefiLlama
- 선물 펀딩비·미결제약정: 바이낸스 공개 API(BTCUSDT)

타당성 검증(2026-12-07, 월초 표본, 이후 12개월 수익과 비교):
- MVRV: 2018~ 순위 상관 −0.45(높을수록 이후 수익 낮음). MVRV<1 이면 2018~ 11개월 모두 12개월 뒤 상승(중앙값 +79%),
  2.5 초과면 상승 40%(중앙값 −11%). 2012~17 에는 상관이 약했다(+0.05). → 가치 평가 지표로 채택.
- Puell: 2018~ 상관 −0.31. 0.6 미만 9개월 모두 12개월 뒤 상승, 2 초과 5개월 중 1개월만 상승. MVRV 와 겹친다. → 채택.
- 해시리본·해시레이트 변화·공포탐욕·스테이블코인: 상관 ±0.1 안팎으로 약해 상황 설명용으로만 쓴다.
- 표본이 겹친다(월초 표본, 12개월 수익). 독립된 바닥 국면은 2018·2022 두 번뿐이다.
"""
from __future__ import annotations

import datetime as dt
import json
from typing import Any, Dict, List, Optional

import requests

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}
CM = "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics"


def _get(url: str, params: Optional[dict] = None) -> Any:
    res = requests.get(url, params=params, headers=UA, timeout=40)
    res.raise_for_status()
    return res.json()


def _day(ts: float) -> str:
    return dt.datetime.utcfromtimestamp(float(ts)).strftime("%Y-%m-%d")


def _coinmetrics(days: int = 400) -> Dict[str, Dict[str, float]]:
    start = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    params = {
        "assets": "btc",
        "metrics": "CapMVRVCur,PriceUSD,HashRate",
        "frequency": "1d",
        "page_size": 10000,
        "start_time": start,
        "paging_from": "start",
    }
    out: Dict[str, Dict[str, float]] = {}
    for row in _get(CM, params).get("data") or []:
        out[row["time"][:10]] = {
            k: float(row[k])
            for k in ("CapMVRVCur", "PriceUSD", "HashRate")
            if row.get(k) not in (None, "")
        }
    return out


def _mean(values: List[Optional[float]]) -> Optional[float]:
    vals = [v for v in values if v is not None]
    return sum(vals) / len(vals) if vals else None


def _ago(series: Dict[str, float], days: List[str], back: int) -> Optional[float]:
    if len(days) <= back:
        return None
    return series.get(days[-1 - back])


def _trend(now: Optional[float], before: Optional[float], tol: float = 0.0) -> str:
    if now is None or before is None:
        return "flat"
    if now > before * (1 + tol):
        return "up"
    if now < before * (1 - tol):
        return "down"
    return "flat"


def _mvrv_zone(m: float) -> str:
    if m < 1.0:
        return "시장가가 실현가(평균 매입가) 아래 — 과거 바닥권"
    if m < 1.5:
        return "실현가 근처 — 저평가 쪽"
    if m < 2.5:
        return "보통"
    if m < 3.5:
        return "과열 접근"
    return "과열(과거 고점권)"


def _puell_zone(p: float) -> str:
    if p < 0.6:
        return "채굴 수입이 1년 평균보다 크게 낮음 — 과거 바닥권"
    if p < 1.0:
        return "채굴 수입 평균 이하"
    if p < 2.0:
        return "보통"
    return "채굴 수입 과열 — 과거 고점권"


def fetch_onchain() -> Dict[str, Any]:
    """오늘 스냅샷과 업황 지표 행. 항목별로 실패해도 나머지는 채운다."""
    snap: Dict[str, Any] = {"as_of": dt.date.today().isoformat(), "errors": {}}
    rows: List[Dict[str, Any]] = []

    # MVRV · 해시레이트
    try:
        cm = _coinmetrics()
        days = sorted(d for d in cm if "PriceUSD" in cm[d])
        mv = {d: cm[d]["CapMVRVCur"] for d in days if "CapMVRVCur" in cm[d]}
        hr = {d: cm[d]["HashRate"] for d in days if "HashRate" in cm[d]}
        mdays = sorted(mv)
        m_now = mv[mdays[-1]]
        price = cm[mdays[-1]]["PriceUSD"]
        m_30 = _ago(mv, mdays, 30)
        realized = price / m_now
        snap["mvrv"] = {
            "date": mdays[-1],
            "value": m_now,
            "d30": m_30,
            "realized_price": realized,
            "price": price,
        }
        rows.append(
            {
                "name": "MVRV(시장가÷실현가)",
                "value": "%.2f · 실현가 약 $%s (%s)"
                % (m_now, format(int(round(realized, -2)), ","), mdays[-1][5:]),
                "trend": _trend(m_now, m_30, 0.02),
                "note": "%s. 2018~ MVRV<1 뒤 12개월 상승 11/11개월(중앙값 +79%%), 2.5 초과 땐 40%%. 바닥 국면 표본 2번뿐."
                % _mvrv_zone(m_now),
                "source": "CoinMetrics(자동)",
                "url": "https://charts.coinmetrics.io/crypto-data/",
                "auto": True,
            }
        )
        hdays = sorted(hr)
        h30 = _mean([hr[d] for d in hdays[-30:]])
        h60 = _mean([hr[d] for d in hdays[-60:]])
        h7 = _mean([hr[d] for d in hdays[-7:]])
        h7_90 = _mean([hr[d] for d in hdays[-97:-90]]) if len(hdays) > 97 else None
        snap["hashrate"] = {
            "date": hdays[-1],
            "eh7": h7 / 1e6 if h7 else None,
            "ribbon": (h30 / h60) if h30 and h60 else None,
            "chg90": (h7 / h7_90 - 1) if h7 and h7_90 else None,
        }
    except Exception as exc:  # 자료원 장애
        snap["errors"]["coinmetrics"] = repr(exc)[:200]

    # 다음 난이도 조정
    try:
        adj = _get("https://mempool.space/api/v1/difficulty-adjustment")
        snap["difficulty"] = {
            "next_change": float(adj.get("difficultyChange") or 0) / 100,
            "prev_change": float(adj.get("previousRetarget") or 0) / 100,
            "remaining_blocks": adj.get("remainingBlocks"),
            "eta": _day(float(adj["estimatedRetargetDate"]) / 1000)
            if adj.get("estimatedRetargetDate")
            else None,
            "progress": float(adj.get("progressPercent") or 0) / 100,
        }
    except Exception as exc:
        snap["errors"]["mempool"] = repr(exc)[:200]
    hs, df = snap.get("hashrate"), snap.get("difficulty")
    if hs or df:
        parts = []
        if hs and hs.get("eh7"):
            parts.append(
                "해시 %.0f EH/s(90일 %+.0f%%)" % (hs["eh7"], (hs.get("chg90") or 0) * 100)
            )
        if df:
            parts.append(
                "다음 난이도 %+.1f%%(%s)"
                % (df["next_change"] * 100, (df.get("eta") or "")[5:])
            )
        ribbon = (hs or {}).get("ribbon")
        state = ""
        if ribbon is not None:
            state = "30일 평균 해시가 60일 평균 %s — %s. " % (
                "아래" if ribbon < 1 else "위",
                "채굴자 항복(채산성 악화로 장비 끄는 중)" if ribbon < 1 else "채굴 확장 중",
            )
        rows.append(
            {
                "name": "해시레이트·채굴 난이도",
                "value": " · ".join(parts),
                "trend": "down" if (ribbon or 1) < 1 else "up",
                "note": state + "가격 예측력은 약해(2018~ 상관 −0.2) 채굴 업황 설명용.",
                "source": "CoinMetrics·mempool.space(자동)",
                "url": "https://mempool.space/mining",
                "auto": True,
            }
        )

    # Puell 배수
    try:
        data = _get(
            "https://api.blockchain.info/charts/miners-revenue",
            {"timespan": "2years", "format": "json", "sampled": "false"},
        )
        vals = [
            (_day(v["x"]), float(v["y"]))
            for v in data.get("values") or []
            if v.get("y")
        ]
        vals.sort()
        rev = [v for _, v in vals]
        if len(rev) >= 365:
            ma365 = sum(rev[-365:]) / 365
            puell = rev[-1] / ma365
            ma365_30 = sum(rev[-395:-30]) / 365 if len(rev) >= 395 else None
            p30 = rev[-31] / ma365_30 if ma365_30 else None
            snap["puell"] = {
                "date": vals[-1][0],
                "value": puell,
                "d30": p30,
                "revenue_usd": rev[-1],
            }
            rows.append(
                {
                    "name": "Puell 배수(채굴수입÷1년평균)",
                    "value": "%.2f · 하루 채굴수입 $%.0f백만" % (puell, rev[-1] / 1e6),
                    "trend": _trend(puell, p30, 0.03),
                    "note": "%s. 2018~ 0.6 미만 9개월 모두 12개월 뒤 상승, 2 초과 땐 5개월 중 1개월. MVRV 와 겹치는 신호."
                    % _puell_zone(puell),
                    "source": "blockchain.com(자동)",
                    "url": "https://www.blockchain.com/explorer/charts/miners-revenue",
                    "auto": True,
                }
            )
    except Exception as exc:
        snap["errors"]["blockchain"] = repr(exc)[:200]

    # 선물 펀딩비 · 미결제약정 (바이낸스 BTCUSDT)
    try:
        fr = _get(
            "https://fapi.binance.com/fapi/v1/fundingRate",
            {"symbol": "BTCUSDT", "limit": 90},
        )
        rates = [float(x["fundingRate"]) for x in fr]
        f30 = sum(rates) / len(rates) * 3 * 365 if rates else None
        f7 = sum(rates[-21:]) / len(rates[-21:]) * 3 * 365 if rates else None
        oi = _get(
            "https://fapi.binance.com/futures/data/openInterestHist",
            {"symbol": "BTCUSDT", "period": "1d", "limit": 30},
        )
        oiv = [float(x["sumOpenInterestValue"]) for x in oi]
        snap["futures"] = {
            "funding_30d_ann": f30,
            "funding_7d_ann": f7,
            "oi_usd": oiv[-1] if oiv else None,
            "oi_chg30": (oiv[-1] / oiv[0] - 1) if len(oiv) > 1 else None,
        }
        heat = (
            "과열(롱 쏠림)"
            if (f7 or 0) > 0.15
            else "롱 우위"
            if (f7 or 0) > 0.05
            else "중립"
            if (f7 or 0) > -0.02
            else "숏 우위(비관)"
        )
        rows.append(
            {
                "name": "선물 펀딩비·미결제약정",
                "value": "펀딩 연 %+.1f%%(7일) · OI $%.0f억(30일 %+.0f%%)"
                % (
                    (f7 or 0) * 100,
                    (oiv[-1] if oiv else 0) / 1e8,
                    (snap["futures"]["oi_chg30"] or 0) * 100,
                ),
                "trend": _trend(f7, f30, 0.0)
                if f7 is not None and f30 is not None and abs(f7 - f30) > 0.01
                else "flat",
                "note": "레버리지 %s. 바이낸스 BTCUSDT 기준(우리 거래 상품). 장기 예측력은 검증 이력이 짧아 상황 설명용."
                % heat,
                "source": "바이낸스 공개 API(자동)",
                "url": "https://www.binance.com/en/futures/funding-history/perpetual/real-time-funding-rate",
                "auto": True,
            }
        )
    except Exception as exc:
        snap["errors"]["binance"] = repr(exc)[:200]

    # 공포·탐욕
    try:
        fg = _get("https://api.alternative.me/fng/", {"limit": 31}).get("data") or []
        now, wk, mo = int(fg[0]["value"]), int(fg[7]["value"]), int(fg[30]["value"])
        snap["fear_greed"] = {
            "value": now,
            "label": fg[0].get("value_classification"),
            "d7": wk,
            "d30": mo,
        }
        rows.append(
            {
                "name": "공포·탐욕 지수",
                "value": "%d(%s) · 1주 전 %d, 1달 전 %d"
                % (
                    now,
                    {
                        "Extreme Fear": "극단 공포",
                        "Fear": "공포",
                        "Neutral": "중립",
                        "Greed": "탐욕",
                        "Extreme Greed": "극단 탐욕",
                    }.get(
                        fg[0].get("value_classification"),
                        fg[0].get("value_classification"),
                    ),
                    wk,
                    mo,
                ),
                "trend": _trend(float(now), float(wk), 0.1),
                "note": "심리 참고용. 2018~ 20 이하 뒤 12개월 상승 56%로 역발상 신호로는 약함.",
                "source": "alternative.me(자동)",
                "url": "https://alternative.me/crypto/fear-and-greed-index/",
                "auto": True,
            }
        )
    except Exception as exc:
        snap["errors"]["fng"] = repr(exc)[:200]

    # 스테이블코인 시가총액
    try:
        st = _get("https://stablecoins.llama.fi/stablecoincharts/all")
        pts = [
            (
                _day(x["date"]),
                float((x.get("totalCirculatingUSD") or {}).get("peggedUSD") or 0),
            )
            for x in st
        ]
        pts = [p for p in pts if p[1] > 0]
        pts.sort()
        now_v = pts[-1][1]
        v90 = pts[-91][1] if len(pts) > 91 else None
        v30 = pts[-31][1] if len(pts) > 31 else None
        snap["stablecoins"] = {
            "date": pts[-1][0],
            "usd": now_v,
            "chg30": (now_v / v30 - 1) if v30 else None,
            "chg90": (now_v / v90 - 1) if v90 else None,
        }
        rows.append(
            {
                "name": "스테이블코인 시가총액",
                "value": "$%.0f억 · 30일 %+.1f%%, 90일 %+.1f%%"
                % (
                    now_v / 1e8,
                    (snap["stablecoins"]["chg30"] or 0) * 100,
                    (snap["stablecoins"]["chg90"] or 0) * 100,
                ),
                "trend": _trend(now_v, v30, 0.003),
                "note": "암호화폐 안 대기 자금(유동성). 늘면 매수 여력. 이후 수익과 관계는 약해 상황 설명용.",
                "source": "DefiLlama(자동)",
                "url": "https://defillama.com/stablecoins",
                "auto": True,
            }
        )
    except Exception as exc:
        snap["errors"]["defillama"] = repr(exc)[:200]

    snap["indicators"] = rows
    return snap


def merge_indicators(
    claude_rows: List[Dict[str, Any]], onchain: Optional[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """자동 지표를 앞에 두고, 클로드 지표 중 같은 항목(MVRV·Puell·해시·펀딩·공포탐욕·스테이블)은 뺀다."""
    auto = list((onchain or {}).get("indicators") or [])
    if not auto:
        return list(claude_rows or [])
    keys = ("MVRV", "실현가", "Puell", "해시", "난이도", "펀딩", "미결제", "공포", "탐욕", "스테이블")
    covered = [k for k in keys if any(k in r.get("name", "") for r in auto) or (k == "실현가" and any("MVRV" in r.get("name", "") for r in auto))]
    rest = [
        r
        for r in (claude_rows or [])
        if not any(k in (r.get("name") or "") for k in covered)
    ]
    return auto + rest


if __name__ == "__main__":
    print(json.dumps(fetch_onchain(), ensure_ascii=False, indent=1))


# ---------------------------------------------------------------- 업황 차트용 긴 이력
def history_daily(max_age_hours: float = 20.0) -> Dict[str, Dict[str, float]]:
    """차트용 일간 이력 {이름: {YYYY-MM-DD: 값}}. 하루 한 번 받고(data/cache), 실패하면 캐시."""
    import os
    import time

    from .config import DATA

    path = DATA / "cache" / "onchain_hist.json"
    cached: Dict[str, Dict[str, float]] = {}
    if path.exists():
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cached = {}
        if cached and time.time() - os.path.getmtime(path) < max_age_hours * 3600:
            return cached
    out: Dict[str, Dict[str, float]] = {}
    try:
        url = CM
        params: Optional[dict] = {
            "assets": "btc", "metrics": "CapMVRVCur,PriceUSD,HashRate", "frequency": "1d",
            "page_size": 10000, "start_time": "2010-07-01", "paging_from": "start",
        }
        mv, px, hr = {}, {}, {}
        while url:
            d = _get(url, params)
            for r in d.get("data") or []:
                day = r["time"][:10]
                if r.get("CapMVRVCur"):
                    mv[day] = float(r["CapMVRVCur"])
                if r.get("PriceUSD"):
                    px[day] = float(r["PriceUSD"])
                if r.get("HashRate"):
                    hr[day] = float(r["HashRate"])
            url, params = d.get("next_page_url"), None
        out["mvrv"], out["price"], out["hashrate"] = mv, px, hr
    except Exception as exc:
        print("onchain 이력(CoinMetrics) 실패:", repr(exc)[:160])
    try:
        data = _get("https://api.blockchain.info/charts/miners-revenue", {"timespan": "all", "format": "json", "sampled": "false"})
        out["miner_rev"] = {_day(v["x"]): float(v["y"]) for v in data.get("values") or [] if v.get("y")}
    except Exception as exc:
        print("onchain 이력(blockchain) 실패:", repr(exc)[:160])
    try:
        fg = _get("https://api.alternative.me/fng/", {"limit": 0}).get("data") or []
        out["fng"] = {_day(v["timestamp"]): float(v["value"]) for v in fg}
    except Exception as exc:
        print("onchain 이력(fng) 실패:", repr(exc)[:160])
    try:
        st = _get("https://stablecoins.llama.fi/stablecoincharts/all")
        out["stable"] = {_day(x["date"]): float((x.get("totalCirculatingUSD") or {}).get("peggedUSD") or 0) for x in st}
    except Exception as exc:
        print("onchain 이력(defillama) 실패:", repr(exc)[:160])
    for k, v in cached.items():  # 실패한 항목은 캐시로
        if not out.get(k):
            out[k] = v
    if out:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out), encoding="utf-8")
    return out
