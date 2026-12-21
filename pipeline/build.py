"""모델 실행 + 사이트 데이터(site/data/latest.json) 생성.

실행: .venv/bin/python -m pipeline.build
입력: data/cache/prices_daily.csv, data/holdings/latest.json, data/fundamentals/latest.json,
      data/news_raw/<날짜>.json, data/analysis/<날짜>.json(클로드 일별 분석, 없으면 가장 최근 것)
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import sys
import warnings

import numpy as np
import pandas as pd

from . import evaluate, model, profile
from .config import (
    DATA,
    ETF_NAME,
    ETF_TICKER,
    HORIZONS,
    KIND,
    MACRO,
    SITE_DATA,
    UI,
    universe,
)

warnings.filterwarnings("ignore", category=RuntimeWarning)


def _latest(dirname: str, upto: str | None = None):
    d = DATA / dirname
    files = sorted(
        p
        for p in d.glob("*.json")
        if p.stem[:4].isdigit() and (upto is None or p.stem <= upto)
    )
    if not files:
        return None, None
    p = files[-1]
    return p.stem, json.loads(p.read_text(encoding="utf-8"))


def macro_panel(close: pd.DataFrame, basket_m: pd.Series) -> list:
    out = []
    bfwd = np.log1p(basket_m).rolling(12).sum().shift(-12)
    for m in MACRO:
        if m["yahoo"] not in close:
            continue
        s = close[m["yahoo"]].dropna()
        s = s[s > 0]
        if s.empty:
            continue
        mo = s.resample("ME").last()
        lvl = m.get("unit") == "%"
        chg12 = (mo - mo.shift(12)) if lvl else (np.log(mo) - np.log(mo.shift(12)))
        last10 = mo[mo.index >= mo.index[-1] - pd.DateOffset(years=10)]
        z = float((mo.iloc[-1] - last10.mean()) / (last10.std() + 1e-12))
        j = pd.concat([chg12, bfwd], axis=1).dropna()
        j = j[j.index >= "2000-01-01"]
        lead = float(j.corr().iloc[0, 1]) if len(j) > 24 else None
        c12 = chg12.dropna()
        cz = (
            float((c12.iloc[-1] - c12[-120:].mean()) / (c12[-120:].std() + 1e-12))
            if len(c12) > 24
            else 0.0
        )
        signal = m["sign"] * cz
        spark = (
            s[s.index >= s.index[-1] - pd.DateOffset(years=3)]
            .resample("W-FRI")
            .last()
            .dropna()
        )
        out.append(
            {
                "id": m["id"],
                "name": m["name"],
                "value": float(s.iloc[-1]),
                "date": str(s.index[-1].date()),
                "chg_1m": float(s.iloc[-1] / s.iloc[max(-22, -len(s))] - 1),
                "chg_12m": float(chg12.iloc[-1])
                if not np.isnan(chg12.iloc[-1])
                else None,
                "z_level_10y": z,
                "z_chg": cz,
                "signal": float(np.clip(signal, -3, 3)),
                "lead_corr_12m": lead,
                "sign": m["sign"],
                "unit": m.get("unit"),
                "spark": [round(float(v), 4) for v in spark.values],
            }
        )
    return out


def relative_strength(close: pd.DataFrame) -> list:
    """업종 상대강도(프로필 RELATIVE)."""
    out = []
    for r in profile.RELATIVE:
        a, b = r["a"], r["b"]
        if a not in close or b not in close:
            continue
        s = (close[a] / close[b]).dropna()
        s = s.resample("W-FRI").last().dropna()
        s = s[s.index >= s.index[-1] - pd.DateOffset(years=5)]
        if len(s) < 53:
            continue
        out.append(
            {
                "name": r["name"],
                "chg_3m": float(s.iloc[-1] / s.iloc[-13] - 1),
                "chg_12m": float(s.iloc[-1] / s.iloc[-52] - 1),
                "spark": [round(float(v / s.iloc[0]), 4) for v in s.values],
            }
        )
    return out


def fundamentals_view(fund: dict) -> dict:
    out = {}
    for k, f in (fund or {}).items():
        if not isinstance(f, dict) or "error" in f:
            continue
        q = f.get("quarterly") or {}
        rev = q.get("Total Revenue") or {}
        oi = q.get("Operating Income") or {}
        qs = sorted(rev)[-5:]
        out[k] = {
            "pe_ttm": f.get("trailingPE"),
            "pe_fwd": f.get("forwardPE"),
            "pb": f.get("priceToBook"),
            "op_margin": f.get("operatingMargins"),
            "gross_margin": f.get("grossMargins"),
            "rev_growth": f.get("revenueGrowth"),
            "eps_growth": f.get("earningsGrowth"),
            "roe": f.get("returnOnEquity"),
            "ev_ebitda": f.get("enterpriseToEbitda"),
            "mcap": f.get("marketCap"),
            "ccy": f.get("currency"),
            "industry": f.get("industry"),
            "revenue": f.get("totalRevenue"),
            "price": f.get("currentPrice"),
            "target": f.get("targetMeanPrice"),
            "target_hi": f.get("targetHighPrice"),
            "target_lo": f.get("targetLowPrice"),
            "n_analysts": f.get("numberOfAnalystOpinions"),
            "rating": f.get("recommendationKey"),
            "hi52": f.get("fiftyTwoWeekHigh"),
            "lo52": f.get("fiftyTwoWeekLow"),
            "q_revenue": [{"q": d, "v": rev.get(d)} for d in qs],
            "q_op_margin": [
                {
                    "q": d,
                    "v": (oi.get(d) / rev[d])
                    if rev.get(d) and oi.get(d) is not None
                    else None,
                }
                for d in qs
            ],
        }
        t, p = out[k]["target"], out[k]["price"]
        out[k]["target_upside"] = (t / p - 1) if t and p else None
    return out


def cycle_heat(fv: dict, weights: dict) -> dict:
    """가중평균 밸류에이션·이익률·성장 → 프로필별 과열 점검 문구."""
    acc = {"op_margin": 0.0, "rev_growth": 0.0, "pe_fwd": 0.0, "pe_ttm": 0.0}
    wsum = {k: 0.0 for k in acc}
    for k, w in weights.items():
        f = fv.get(k) or {}
        no_rev = bool(f) and not (f.get("revenue") or 0) > 0
        for m in acc:
            v = f.get(m)
            if no_rev and m in ("op_margin", "rev_growth"):
                continue  # 매출 없는 임상 단계(야후가 0 으로 채움) 제외
            if (
                v is not None
                and np.isfinite(v)
                and not (m.startswith("pe") and (v <= 0 or v > 300))
            ):
                if m == "op_margin":
                    v = float(np.clip(v, -2.0, 1.0))  # 매출이 거의 없는 기업의 극단값 제한
                elif m == "rev_growth":
                    v = float(np.clip(v, -1.0, 3.0))
                acc[m] += w * v
                wsum[m] += w
    res = {m: (acc[m] / wsum[m] if wsum[m] else None) for m in acc}
    om = []
    for k, w in weights.items():
        f = fv.get(k)
        if not f:
            continue
        v = f.get("op_margin")
        if not (f.get("revenue") or 0) > 0:  # 매출이 없는 임상 단계 기업 = 적자
            v = -1.0
        elif v is None or not np.isfinite(v):
            v = None
        if v is not None:
            om.append((w, v))
    res["loss_share"] = (
        (sum(w for w, v in om if v < 0) / sum(w for w, _ in om)) if om else None
    )
    res["coverage"] = {m: wsum[m] for m in acc}
    res["flags"] = profile.heat_flags(res)
    return res


def _period_x(p: str) -> float:
    """'2026Q3' → 2026.625(분기 중앙), '2027' → 2027.5"""
    if "Q" in p:
        y, q = p.split("Q")
        return int(y) + (int(q) - 1) / 4 + 0.125
    return int(p) + 0.5


def industry_series() -> dict | None:
    """data/industry_series.json → 차트용 시계열.

    mode=level: points 의 v 를 그대로(단위 unit), mode=qoq: QoQ 누적 지수(첫 연속구간, base 기간=100).
    실적·추정은 실선, 전망(type=forecast)은 점선. range=[lo,hi] 는 전망 범위(level 이면 값, qoq 면 변동률)."""
    p = DATA / "industry_series.json"
    if not p.exists():
        return None
    d = json.loads(p.read_text(encoding="utf-8"))
    out = []
    for s in d.get("series", []):
        mode = s.get("mode", "level")
        key = "qoq" if mode == "qoq" else "v"
        pts = sorted(
            [x for x in s.get("points", []) if x.get(key) is not None],
            key=lambda x: _period_x(str(x["p"])),
        )
        if len(pts) < 2:
            continue
        rows = []
        if mode == "qoq":
            step = 0.25 if s.get("freq", "Q") == "Q" else 1.0
            run = pts[-1:]
            for x in reversed(pts[:-1]):
                if (
                    abs(_period_x(str(run[0]["p"])) - _period_x(str(x["p"])) - step)
                    < 1e-6
                ):
                    run.insert(0, x)
                else:
                    break
            pts = run
            lvl, lo, hi = 100.0, None, None
            for x in pts:
                q = float(x["qoq"])
                lvl *= 1 + q
                fc = x.get("type") == "forecast"
                rng = x.get("range") or [q, q]
                if fc:
                    lo = (lo if lo is not None else lvl / (1 + q)) * (1 + float(rng[0]))
                    hi = (hi if hi is not None else lvl / (1 + q)) * (1 + float(rng[1]))
                rows.append(
                    {
                        "p": str(x["p"]),
                        "x": _period_x(str(x["p"])),
                        "v": lvl,
                        "qoq": q,
                        "type": x.get("type", "actual"),
                        "lo": lo if fc else None,
                        "hi": hi if fc else None,
                        "src": x.get("src"),
                    }
                )
            base_key = s.get("base") or rows[0]["p"]
            base = next((r["v"] for r in rows if r["p"] == base_key), None) or rows[0][
                "v"
            ] / (1 + rows[0]["qoq"])
            for r in rows:
                for k in ("v", "lo", "hi"):
                    if r[k] is not None:
                        r[k] = round(r[k] / base * 100, 2)
        else:
            prev = None
            for x in pts:
                v = float(x["v"])
                rng = x.get("range")
                rows.append(
                    {
                        "p": str(x["p"]),
                        "x": _period_x(str(x["p"])),
                        "v": v,
                        "type": x.get("type", "actual"),
                        "chg": (v / prev - 1) if prev and prev > 0 and v > 0 else None,
                        "lo": float(rng[0]) if rng else None,
                        "hi": float(rng[1]) if rng else None,
                        "src": x.get("src"),
                    }
                )
                prev = v
        last_act = [r for r in rows if r["type"] != "forecast"]
        fc = [r for r in rows if r["type"] == "forecast"]
        out.append(
            {
                "id": s["id"],
                "name": s.get("name", s["id"]),
                "group": s.get("group", "main"),
                "freq": s.get("freq", "Q"),
                "mode": mode,
                "unit": s.get("unit", ""),
                "color": s.get("color"),
                "default": s.get("default", True),
                "source": s.get("source"),
                "points": rows,
                "last": last_act[-1] if last_act else None,
                "fc_end": fc[-1] if fc else None,
            }
        )
    return {
        "updated": d.get("updated"),
        "note": d.get("note"),
        "groups": d.get("groups") or [{"id": "main", "name": "지표"}],
        "series": out,
    }


def research_view(price_now: dict) -> dict:
    """증권사·전문가: 야후 애널리스트 의견 변경(미국 상장 상위 종목) + 클로드가 모은 리포트·전문가 전망."""
    out = {"actions": {}, "outlooks": [], "updated": None}
    p = DATA / "research" / "analyst_actions.json"
    if p.exists():
        a = json.loads(p.read_text(encoding="utf-8"))
        cut = (pd.Timestamp(a.get("as_of")) - pd.Timedelta(days=90)).date().isoformat()
        for k, v in (a.get("data") or {}).items():
            acts = [x for x in v.get("actions", []) if x["date"] >= cut]
            ok = [x for x in acts if x.get("target") and not x.get("suspect")]
            latest = {}
            for x in ok:  # 증권사별 최신 목표가
                latest.setdefault(x["firm"], x)
            tg = [x["target"] for x in latest.values()]
            px = v.get("price") or 0
            out["actions"][k] = {
                "price": px,
                "n": len(acts),
                "up": sum(1 for x in acts if x.get("action") == "up"),
                "down": sum(1 for x in acts if x.get("action") == "down"),
                "pt_raise": sum(1 for x in acts if x.get("pt_action") == "Raises"),
                "pt_lower": sum(1 for x in acts if x.get("pt_action") == "Lowers"),
                "n_firms": len(latest),
                "median_target": float(np.median(tg)) if tg else None,
                "max_target": max(tg) if tg else None,
                "min_target": min(tg) if tg else None,
                "median_upside": (float(np.median(tg)) / px - 1) if tg and px else None,
                "recent": acts[:10],
            }
    q = DATA / "research" / "outlooks.json"
    if q.exists():
        d = json.loads(q.read_text(encoding="utf-8"))
        items = sorted(
            d.get("items", []), key=lambda x: x.get("date", ""), reverse=True
        )
        out["outlooks"] = items[:150]
        out["updated"] = d.get("updated")
        cut = (pd.Timestamp.today() - pd.Timedelta(days=45)).date().isoformat()
        rec = [
            x for x in items if x.get("date", "") >= cut and x.get("stance") is not None
        ]
        out["stance_hist"] = {
            str(k): sum(1 for x in rec if round(float(x["stance"])) == k)
            for k in (-2, -1, 0, 1, 2)
        }
        by = {}
        for x in rec:
            by.setdefault(x.get("org_type") or "기타", []).append(float(x["stance"]))
        out["stance_by_type"] = {
            k: {"n": len(v), "mean": float(np.mean(v))} for k, v in by.items()
        }
        subj = {}
        for x in rec:
            subj.setdefault(x.get("subject") or "INDUSTRY", []).append(
                float(x["stance"])
            )
        out["stance_by_subject"] = {
            k: {"n": len(v), "mean": float(np.mean(v))} for k, v in subj.items()
        }
    return out


ORG_ALIAS = {
    "모건스탠리": "Morgan Stanley",
    "골드만삭스": "Goldman Sachs",
    "씨티그룹": "Citigroup",
    "씨티": "Citigroup",
    "JP모간": "JP Morgan",
    "제이피모간": "JP Morgan",
    "뱅크오브아메리카": "B of A Securities",
    "BofA": "B of A Securities",
    "번스타인": "Bernstein",
    "UBS": "UBS",
    "맥쿼리": "Macquarie",
    "노무라": "Nomura",
    "제프리스": "Jefferies",
    "바클레이즈": "Barclays",
    "도이치뱅크": "Deutsche Bank",
    "에버코어": "Evercore ISI Group",
    "BNP파리바": "BNP Paribas",
    "미즈호": "Mizuho",
    "웰스파고": "Wells Fargo",
    "니덤": "Needham",
    "로젠블랫": "Rosenblatt",
    "CLSA": "CLSA",
}


def target_board(research_dir, fv: dict) -> dict:
    """종목별·기관별 최신 목표주가(최근 180일). 클로드 리포트 목록 + 야후 의견 변경(미국 상장)."""
    cut = (pd.Timestamp.today() - pd.Timedelta(days=180)).date().isoformat()
    rows = {}

    def add(subj, org, date, tgt, prior, ccy, rating, src, url=None):
        if not subj or subj == "INDUSTRY" or not tgt or tgt <= 0 or (date or "") < cut:
            return
        key = (subj, ORG_ALIAS.get(org.strip(), org.strip()).lower())
        cur = rows.get(key)
        if cur is None or (date or "") > cur["date"]:
            rows[key] = {
                "org": org.strip(),
                "date": date,
                "target": float(tgt),
                "prior": float(prior) if prior else None,
                "ccy": ccy,
                "rating": rating,
                "src": src,
                "url": url,
            }

    q = research_dir / "outlooks.json"
    if q.exists():
        for x in json.loads(q.read_text(encoding="utf-8")).get("items", []):
            add(
                x.get("subject"),
                x.get("org") or "?",
                x.get("date"),
                x.get("target_price"),
                x.get("prior_target"),
                x.get("currency"),
                x.get("rating"),
                "리포트",
                x.get("url"),
            )
    a = research_dir / "analyst_actions.json"
    if a.exists():
        for k, v in (
            json.loads(a.read_text(encoding="utf-8")).get("data") or {}
        ).items():
            for x in v.get("actions", []):
                if x.get("suspect"):
                    continue
                add(
                    k,
                    x.get("firm") or "?",
                    x.get("date"),
                    x.get("target"),
                    x.get("prior"),
                    "USD",
                    x.get("to"),
                    "야후",
                )
    out = {}
    for (subj, _), r in rows.items():
        out.setdefault(subj, []).append(r)
    res = {}
    for subj, lst in out.items():
        f = fv.get(subj) or {}
        px = f.get("price")
        ccy = f.get("ccy")
        # 통화가 현재가와 다르면 제외(예: 원화 종목에 달러 목표가)
        lst = [r for r in lst if not r["ccy"] or not ccy or r["ccy"] == ccy]
        # 현재가 대비 비정상(0.2배 미만·6배 초과) 제외
        if px:
            lst = [r for r in lst if 0.2 * px <= r["target"] <= 6 * px]
        if not lst:
            continue
        lst.sort(key=lambda r: r["target"], reverse=True)
        t = [r["target"] for r in lst]
        res[subj] = {
            "price": px,
            "ccy": ccy,
            "n": len(lst),
            "median": float(np.median(t)),
            "mean": float(np.mean(t)),
            "high": max(t),
            "low": min(t),
            "median_upside": (float(np.median(t)) / px - 1) if px else None,
            "n_raise": sum(1 for r in lst if r["prior"] and r["target"] > r["prior"]),
            "n_lower": sum(1 for r in lst if r["prior"] and r["target"] < r["prior"]),
            "firms": lst,
        }
    return res


def append_log(row: dict) -> list:
    p = DATA / "forecast_log.csv"
    cols = (
        ["date", "price"]
        + ["p50_%d" % h for h in HORIZONS]
        + ["exp_%d" % h for h in HORIZONS]
        + ["industry_score"]
    )
    rows = []
    if p.exists():
        rows = [
            r
            for r in csv.DictReader(p.open(encoding="utf-8"))
            if r["date"] != row["date"]
        ]
    rows.append({c: row.get(c) for c in cols})
    rows.sort(key=lambda r: r["date"])
    with p.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return rows


def merge_auto_series(ind: dict | None, close: pd.DataFrame) -> dict | None:
    """금: 금 가격·실질금리·기대인플레·달러 실적(분기 평균)을 자동 생성해 클로드 전망 시리즈(같은 id 의 forecast 점)와 합친다."""
    if KIND not in ("gold", "btc"):
        return ind
    import importlib

    groups, auto = importlib.import_module(".model_" + KIND, __package__).auto_series(close)
    ind = ind or {"updated": None, "note": None, "groups": [], "series": []}
    have = {g.get("id") for g in ind.get("groups") or []}
    ind["groups"] = [g for g in groups if g["id"] not in have] + list(ind.get("groups") or [])
    by = {s["id"]: s for s in ind["series"]}
    merged = []
    for a in auto:
        s = by.pop(a["id"], None)
        pts = a["points"]
        if s:
            fc = [p for p in s["points"] if p["type"] == "forecast"]
            pts_x = [
                {
                    **p,
                    "x": _period_x(p["p"]),
                    "chg": None,
                    "lo": None,
                    "hi": None,
                    "src": None,
                }
                for p in pts
            ]
            for p in fc:
                if p.get("x") is None:
                    p["x"] = _period_x(str(p["p"]))
            fc = [p for p in fc if p["x"] > pts_x[-1]["x"]]
            a = {
                **s,
                "color": s.get("color") or a.get("color"),
                "default": s.get("default")
                if s.get("default") is not None
                else a.get("default", True),
                "source": s.get("source") or a.get("source"),
                "points": pts_x + fc,
                "last": pts_x[-1],
                "fc_end": fc[-1] if fc else None,
            }
        else:
            pts_x = [
                {
                    **p,
                    "x": _period_x(p["p"]),
                    "chg": None,
                    "lo": None,
                    "hi": None,
                    "src": None,
                }
                for p in pts
            ]
            a = {
                **a,
                "points": pts_x,
                "color": a.get("color"),
                "default": a.get("default", True),
                "source": a.get("source") or "Yahoo Finance",
                "last": pts_x[-1],
                "fc_end": None,
            }
        merged.append(a)
    ind["series"] = merged + list(by.values())
    return ind


def members_with_segment(fv: dict) -> list:
    mem = universe()
    for m in mem:
        f = fv.get(m["id"]) or {}
        m["segment"] = profile.segment_of(m, f)
    return mem


def _onchain() -> dict | None:
    p = DATA / "fundamentals" / "onchain.json"
    if KIND != "btc" or not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _with_onchain(view: dict) -> dict:
    """비트코인: 자동 수집 온체인·채굴·심리·레버리지 지표를 업황 지표 앞에 붙인다(pipeline/onchain.py)."""
    oc = _onchain()
    if not oc:
        return view
    from .onchain import merge_indicators

    view = dict(view)
    view["indicators"] = merge_indicators(view.get("indicators") or [], oc)
    view["onchain_as_of"] = oc.get("as_of")
    return view


def main() -> int:
    today = (dt.datetime.utcnow() + dt.timedelta(hours=9)).date().isoformat()
    close = pd.read_csv(
        DATA / "cache" / "prices_daily.csv", index_col=0, parse_dates=True
    )
    holdings = json.loads(
        (DATA / "holdings" / "latest.json").read_text(encoding="utf-8")
    )
    fund = (
        json.loads(
            (DATA / "fundamentals" / "latest.json").read_text(encoding="utf-8")
        ).get("data", {})
        if (DATA / "fundamentals" / "latest.json").exists()
        else {}
    )
    a_day, analysis = _latest("analysis", today)
    n_day, news_raw = _latest("news_raw", today)

    fv = fundamentals_view(fund)
    members = members_with_segment(fv)
    if KIND in ("gold", "btc"):
        import importlib

        res = importlib.import_module(".model_" + KIND, __package__).run(close, holdings, analysis)
        br = res.pop("_basket_monthly")
    else:
        res = model.run(
            close, holdings, analysis, members, getattr(profile, "CYCLE_THR", 0.40)
        )
        _, rets = model.usd_monthly(close.where(close > 0), members)
        br = model.basket(rets, holdings["weights"])
    for c in res["constituents"]:
        c["fund"] = fv.get(c["id"])

    news_items = (analysis or {}).get("news") or []
    raw = []
    for k, items in ((news_raw or {}).get("by_key") or {}).items():
        for it in items[:6]:
            raw.append({**it, "key": k})

    names = {c["id"]: c["name"] for c in res["constituents"]}
    out = {
        "meta": {
            "etf": ETF_TICKER,
            "etf_name": ETF_NAME,
            "kind": KIND,
            "slug": profile.SLUG,
            "ui": {**UI, "slug": profile.SLUG},
            "generated_at": dt.datetime.now().isoformat(timespec="minutes"),
            "date": today,
            "price": res["price"],
            "price_date": res["price_date"],
            "holdings_as_of": holdings.get("as_of"),
            "nav": holdings.get("nav_per_share"),
            "net_assets": holdings.get("net_assets_usd"),
            "equity_exposure_pct": holdings.get("equity_exposure_pct"),
            "leverage": holdings.get("leverage"),
            "n_members": len([m for m in members if holdings["weights"].get(m["id"])]),
            "analysis_date": a_day,
            "news_date": n_day,
            "analysis_fresh": a_day == today,
        },
        "names": names,
        "analysis": _with_onchain(
            {k: v for k, v in (analysis or {}).items() if k not in ("news", "scores")}
        ),
        "scores": (analysis or {}).get("scores", {}),
        "news": news_items,
        "news_raw": raw,
        "horizons": res["horizons"],
        "fan": res["fan"],
        "constituents": res["constituents"],
        "basket": res["basket"],
        "history_basket": res["history_basket"],
        "history_etf": res["history_etf"],
        "tracking": res["tracking"],
        "model": res["model"],
        "rates": res.get("rates"),
        "gold": res.get("gold"),
        "btc": res.get("btc"),
        "macro": macro_panel(close, br),
        "relative": relative_strength(close),
        "cycle_heat": res.get("cycle_heat") or cycle_heat(fv, holdings["weights"]),
        "product_prices": merge_auto_series(industry_series(), close),
        "research": research_view({}),
        "targets": target_board(DATA / "research", fv),
        "backtest": json.loads((DATA / "backtest.json").read_text(encoding="utf-8"))
        if (DATA / "backtest.json").exists()
        else None,
        "holdings_lines": holdings.get("lines", [])[:80],
    }
    row = {
        "date": today,
        "price": round(res["price"], 4),
        "industry_score": res["model"]["industry_score"],
    }
    for x in res["horizons"]:
        row["p50_%d" % x["h"]] = round(x["p50"], 3)
        row["exp_%d" % x["h"]] = round(x["exp_return"], 4)
    out["forecast_log"] = append_log(row)

    evaluate.save_snapshot(today, out)
    out["track_record"] = evaluate.track_record(
        close, out.get("product_prices"), members
    )

    SITE_DATA.mkdir(parents=True, exist_ok=True)
    # 순수 float NaN/inf 는 default= 를 거치지 않으므로 직접 null 로 바꾼다(브라우저 JSON.parse 는 NaN 거부)
    txt = json.dumps(_finite(out), ensure_ascii=False, separators=(",", ":"), default=_jsonable, allow_nan=False)
    (SITE_DATA / "latest.json").write_text(txt, encoding="utf-8")
    print(
        "site/data/latest.json",
        len(txt) // 1024,
        "KB | price",
        res["price"],
        "| analysis",
        a_day,
        "| 12m p50",
        round(res["horizons"][1]["p50"], 2),
    )
    return 0


def _finite(o):
    if isinstance(o, dict):
        return {k: _finite(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_finite(v) for v in o]
    if isinstance(o, (float, np.floating)):
        v = float(o)
        return v if math.isfinite(v) else None
    return o


def _jsonable(o):
    if isinstance(o, (np.floating,)):
        v = float(o)
        return None if math.isnan(v) else v
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (pd.Timestamp, dt.date)):
        return str(o)
    return str(o)


if __name__ == "__main__":
    sys.exit(main())
