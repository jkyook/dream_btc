"""예측 기록·채점.

- save_snapshot(): 매일 전망 전체를 data/snapshots/<날짜>.json 에 저장(과거 날짜는 덮어쓰지 않음, 같은 날 재실행만 갱신).
- track_record(): 저장된 모든 스냅샷을 실제 가격으로 채점.
    · ETF: 체크포인트(1·3·6·12·24·36·60개월)별 실제가가 예측 분포의 몇 분위였는지(PIT),
      50%/80% 구간 적중, 방향 적중, 중앙값 오차
    · 종목: 예측 기대수익 순위 vs 실현 USD 수익 순위 (스피어만 상관)
    · 제품 계약가: 예측 QoQ vs 이후 확정된 QoQ
"""
from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd

from .config import DATA, ETF_TICKER

SNAP_DIR = DATA / "snapshots"
CHECKS = [1, 3, 6, 12, 24, 36, 60]
QS = [0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95]
QK = ["p05", "p10", "p25", "p50", "p75", "p90", "p95"]


def save_snapshot(day: str, out: dict) -> dict:
    snap = {
        "date": day,
        "price_date": out["meta"]["price_date"],
        "price": out["meta"]["price"],
        "analysis_date": out["meta"].get("analysis_date"),
        "industry_score": out["model"].get("industry_score"),
        "regime": (out.get("analysis") or {}).get("regime"),
        "headline": (out.get("analysis") or {}).get("headline"),
        "horizons": [
            {k: v for k, v in h.items() if k != "contrib"} for h in out["horizons"]
        ],
        "fan": out["fan"],
        "constituents": [
            {
                "id": c["id"],
                "weight": c["weight"],
                "exp_return": c["exp_return"],
                "price_local": (c.get("fund") or {}).get("price"),
            }
            for c in out["constituents"]
        ],
        "product_forecasts": [
            {
                "id": s["id"],
                "points": [
                    {"p": p["p"], "qoq": p.get("qoq"), "v": p.get("v") if s.get("mode") == "level" else None, "type": p["type"]}
                    for p in s["points"]
                    if p["type"] in ("forecast", "estimate")
                ],
            }
            for s in ((out.get("product_prices") or {}).get("series") or [])
        ],
        "ensemble_w": {
            h: {k: v.get(k) for k in ("w_prior", "w_reg", "w_knn")}
            for h, v in out["model"]["ensemble"].items()
        },
    }
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    (SNAP_DIR / ("%s.json" % day)).write_text(
        json.dumps(snap, ensure_ascii=False, separators=(",", ":"), default=str),
        encoding="utf-8",
    )
    return snap


def _load_snaps() -> list:
    out = []
    for p in sorted(SNAP_DIR.glob("*.json")):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            continue
    return out


def _pit(r: float, qv: list) -> float:
    """실제값 r 이 예측 분위수(QS, 값 qv) 중 어디인지 (로그 보간)."""
    lr, lq = math.log(r), [math.log(v) for v in qv]
    if lr <= lq[0]:
        return 0.025
    if lr >= lq[-1]:
        return 0.975
    for i in range(len(QS) - 1):
        if lq[i] <= lr <= lq[i + 1]:
            w = (lr - lq[i]) / (lq[i + 1] - lq[i] or 1e-12)
            return QS[i] + w * (QS[i + 1] - QS[i])
    return 0.5


def _price_on(s: pd.Series, t: pd.Timestamp):
    x = s[s.index <= t]
    return (float(x.iloc[-1]), str(x.index[-1].date())) if len(x) else (None, None)


def track_record(close: pd.DataFrame, product_now: dict | None, members: list | None = None) -> dict:
    snaps = _load_snaps()
    etf = close[ETF_TICKER].dropna()
    last_t = etf.index[-1]
    rows = []  # 모든 (스냅샷, 체크포인트)
    for sn in snaps:
        t0 = pd.Timestamp(sn["price_date"])
        p0 = float(sn["price"])
        fan = {f["m"]: f for f in sn["fan"]}
        for m in CHECKS:
            f = fan.get(m)
            if not f:
                continue
            tt = t0 + pd.DateOffset(months=m)
            row = {
                "date": sn["date"],
                "m": m,
                "target": str(tt.date()),
                "p0": p0,
                **{k: f[k] for k in QK},
            }
            if tt <= last_t:
                r, rd = _price_on(etf, tt)
                qv = [f[k] for k in QK]
                row.update(
                    {
                        "realized": r,
                        "realized_date": rd,
                        "pit": _pit(r, qv),
                        "in50": f["p25"] <= r <= f["p75"],
                        "in80": f["p10"] <= r <= f["p90"],
                        "dir_hit": (np.sign(f["p50"] - p0) == np.sign(r - p0))
                        if f["p50"] != p0
                        else None,
                        "med_err": r / f["p50"] - 1,
                        "ret": r / p0 - 1,
                        "pred_ret": f["p50"] / p0 - 1,
                    }
                )
            rows.append(row)

    done = [r for r in rows if "realized" in r]
    by_m = []
    for m in CHECKS:
        d = [r for r in done if r["m"] == m]
        pend = [r for r in rows if r["m"] == m and "realized" not in r]
        item = {
            "m": m,
            "n": len(d),
            "pending": len(pend),
            "next_due": min((r["target"] for r in pend), default=None),
        }
        if d:
            dh = [r["dir_hit"] for r in d if r["dir_hit"] is not None]
            item.update(
                {
                    "cover50": float(np.mean([r["in50"] for r in d])),
                    "cover80": float(np.mean([r["in80"] for r in d])),
                    "dir_hit": float(np.mean(dh)) if dh else None,
                    "mae_med": float(np.mean([abs(r["med_err"]) for r in d])),
                    "bias": float(np.median([r["med_err"] for r in d])),
                    "mean_pit": float(np.mean([r["pit"] for r in d])),
                }
            )
        by_m.append(item)

    # PIT 히스토그램(10칸) — 잘 보정됐으면 평평
    pit_hist = (
        np.histogram([r["pit"] for r in done], bins=10, range=(0, 1))[0].tolist()
        if done
        else []
    )

    # 종목 순위 적중(스피어만): 6·12개월
    yahoo = {u["id"]: (u["yahoo"], u.get("fx")) for u in (members or []) if u.get("yahoo")}
    fx = close[[c for c in close.columns if str(c).endswith("=X")]].ffill()

    def usd(i, t):
        tk, f = yahoo.get(i, (None, None))
        if not tk or tk not in close:
            return None
        s = close[tk].dropna()
        p, _ = _price_on(s, t)
        if p is None:
            return None
        if f:
            if f not in fx:
                return None
            fv, _ = _price_on(fx[f].dropna(), t)
            p = p / fv if fv else None
        return p

    xs_rank = []
    for sn in snaps:
        t0 = pd.Timestamp(sn["price_date"])
        for m in (6, 12):
            tt = t0 + pd.DateOffset(months=m)
            if tt > last_t:
                continue
            pr, rl = [], []
            for c in sn["constituents"]:
                a, b = usd(c["id"], t0), usd(c["id"], tt)
                e = (c.get("exp_return") or {}).get(
                    str(m), (c.get("exp_return") or {}).get(m)
                )
                if a and b and e is not None:
                    pr.append(e)
                    rl.append(b / a - 1)
            if len(pr) >= 5:
                rho = pd.Series(pr).rank().corr(pd.Series(rl).rank())
                xs_rank.append(
                    {"date": sn["date"], "m": m, "rho": float(rho), "n": len(pr)}
                )

    # 제품 계약가: 예측 QoQ vs 이후 확정(actual) QoQ
    actual = {}
    for s in (product_now or {}).get("series") or []:
        for p in s["points"]:
            if p["type"] == "actual":
                actual[(s["id"], p["p"])] = p["v"] if s.get("mode") == "level" else p.get("qoq")
    prod = {}
    for sn in snaps:
        for s in sn.get("product_forecasts") or []:
            for p in s["points"]:
                a = actual.get((s["id"], p["p"]))
                if a is None or p["type"] != "forecast":
                    continue
                k = (s["id"], p["p"])
                pv = p.get("v") if p.get("v") is not None else p.get("qoq")
                if pv is None:
                    continue
                prod.setdefault(k, []).append({"date": sn["date"], "pred": pv, "actual": a, "level": p.get("v") is not None})
    prod_rows = [
        {
            "id": k[0],
            "p": k[1],
            "n_forecasts": len(v),
            "first_pred": v[0]["pred"],
            "last_pred": v[-1]["pred"],
            "actual": v[-1]["actual"],
            "err_last": (v[-1]["actual"] / v[-1]["pred"] - 1) if v[-1]["level"] and v[-1]["pred"] else v[-1]["actual"] - v[-1]["pred"],
            "level": v[-1]["level"],
        }
        for k, v in sorted(prod.items())
    ]

    # 차트용: 체크포인트별 (목표일, 예측 분위, 실제) — 같은 날짜 다수면 그대로
    chart = {}
    for m in (1, 3, 6, 12):
        pts = [r for r in rows if r["m"] == m]
        chart[m] = [
            {
                "target": r["target"],
                "from": r["date"],
                "p10": r["p10"],
                "p25": r["p25"],
                "p50": r["p50"],
                "p75": r["p75"],
                "p90": r["p90"],
                "realized": r.get("realized"),
            }
            for r in pts
        ]
    first = snaps[0]["date"] if snaps else None
    return {
        "n_snapshots": len(snaps),
        "first_snapshot": first,
        "n_evaluated": len(done),
        "by_horizon": by_m,
        "pit_hist": pit_hist,
        "cross_section": xs_rank[-120:],
        "cross_section_mean": {
            m: (
                float(np.mean([x["rho"] for x in xs_rank if x["m"] == m]))
                if any(x["m"] == m for x in xs_rank)
                else None
            )
            for m in (6, 12)
        },
        "products": prod_rows[-40:],
        "recent": sorted(done, key=lambda r: (r["target"], r["m"]))[-30:],
        "chart": chart,
        "actual_series": [
            {"d": str(t.date()), "v": float(v)}
            for t, v in etf[
                etf.index
                >= (
                    pd.Timestamp(first) - pd.DateOffset(days=40)
                    if first
                    else etf.index[0]
                )
            ].items()
        ],
    }
