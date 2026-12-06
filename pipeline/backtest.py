"""과거 모의 성적표(워크포워드 백테스트) — 정량 모델만.

BACKTEST_START 부터 매월 말 t 에, t 시점까지 알 수 있던 정보만으로
  · 앙상블(사전값·추세회귀·kNN)을 그 해 1월 1일 이전 데이터로 재학습(가중치도 그 이전 표본외 IC 로 결정)
  · 재구성 바스켓(현재 비중, t 에 상장돼 있던 종목만 재정규화)의 기대수익
  · t 까지의 바스켓 월수익 블록 부트스트랩 분포
를 만들어 1·3·6·12·24·36·60개월 뒤 실제 바스켓 수준과 비교한다.
비교 기준(naive): 같은 분포 폭 + t 까지 바스켓 평균수익을 그대로 연장.
금(KIND=gold)은 model_gold.backtest_setup 이 기대수익(기대인플레 사전값 + 추세)을 준다.

주의: 클로드 뉴스·시나리오는 과거에 없으므로 포함하지 않는다. 바스켓 비중은 현재 비중(사후 구성) 이라 생존편향이 있다.
실행: .venv/bin/python -m pipeline.backtest   → data/backtest.json
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sys
import warnings

import numpy as np
import pandas as pd

from . import model, profile
from .config import DATA, HORIZONS, KIND, universe
from .evaluate import CHECKS, QK, QS, _pit

warnings.filterwarnings("ignore", category=RuntimeWarning)
N_SIM = 1500
START = getattr(profile, "BACKTEST_START", "2005-01-31")


def _weights_for(train_panel: pd.DataFrame, h: int) -> dict:
    wf = model.walk_forward(train_panel, h, start_year=1995)
    if len(wf) < 100:
        return {"w_prior": 1.0, "w_reg": 0.0, "w_knn": 0.0}
    ic_r, ic_k = model._ic(wf["reg"], wf["y"]), model._ic(wf["knn"], wf["y"])
    wr = model.MAX_W * float(np.clip(ic_r / model.IC_FULL, 0, 1))
    wk = model.MAX_W * float(np.clip(ic_k / model.IC_FULL, 0, 1))
    return {"w_prior": 1 - wr - wk, "w_reg": wr, "w_knn": wk}


def _score(rows: list) -> dict:
    if not rows:
        return {"n": 0}
    dh = [r["dir_hit"] for r in rows if r["dir_hit"] is not None]
    return {
        "n": len(rows),
        "cover50": float(np.mean([r["in50"] for r in rows])),
        "cover80": float(np.mean([r["in80"] for r in rows])),
        "dir_hit": float(np.mean(dh)) if dh else None,
        "mae_med": float(np.mean([abs(r["med_err"]) for r in rows])),
        "bias": float(np.median([r["med_err"] for r in rows])),
        "mean_pit": float(np.mean([r["pit"] for r in rows])),
        "ic": float(
            np.corrcoef([r["pred_ret"] for r in rows], [r["ret"] for r in rows])[0, 1]
        )
        if len(rows) > 10
        else None,
    }


def _equity_setup(close: pd.DataFrame):
    holdings = json.loads(
        (DATA / "holdings" / "latest.json").read_text(encoding="utf-8")
    )
    weights = holdings["weights"]
    members = universe()
    usd, rets = model.usd_monthly(close, members)
    lids = model.long_ids(usd, members)
    logps = {k: np.log(usd[k].dropna()) for k in lids}
    feats = {
        k: model.features(np.log(usd[k].dropna()))
        for k in weights
        if k in usd and usd[k].notna().sum() > 0
    }
    br = model.basket(rets, weights)
    panels = {h: model.pooled_panel(logps, h) for h in HORIZONS}
    cache = {}
    ids = [k for k in weights if k in feats]

    def mu_at(t):
        Y = t.year
        if Y not in cache:
            cache[Y] = {}
            t0 = pd.Timestamp(Y, 1, 1)
            for h in HORIZONS:
                tr = panels[h][panels[h].index + pd.DateOffset(months=h) < t0]
                cache[Y][h] = (
                    None
                    if tr["y"].notna().sum() < 150
                    else (model.Ens(tr, h), _weights_for(tr, h))
                )
        # t 에 상장·수익 있는 종목만
        live = [
            k
            for k in ids
            if t in feats[k].index and k in rets and pd.notna(rets.loc[t, k])
        ]
        if not live:
            return None
        full = [k for k in live if feats[k].loc[t, model.FEATS].notna().all()]
        F = (
            np.array([feats[k].loc[t, model.FEATS].values.astype(float) for k in full])
            if full
            else None
        )
        mu = {}
        for h in HORIZONS:
            if cache[Y][h] is None:
                return None
            ens, w = cache[Y][h]
            m_full = {}
            if F is not None and len(F):
                m_full = dict(
                    zip(
                        full,
                        w["w_prior"] * ens.prior
                        + w["w_reg"] * ens.reg(F)
                        + w["w_knn"] * ens.knn(F),
                    )
                )
            tot = sum(weights[k] * math.expm1(m_full.get(k, ens.prior)) for k in live)
            wsum = sum(weights[k] for k in live)
            mu[h] = math.log1p(tot / wsum)
        return mu

    return br, mu_at


def run() -> dict:
    close = pd.read_csv(
        DATA / "cache" / "prices_daily.csv", index_col=0, parse_dates=True
    )
    close = close.where(close > 0)
    if KIND in ("gold", "btc"):
        import importlib

        br, mu_at = importlib.import_module(".model_" + KIND, __package__).backtest_setup(close)
    else:
        br, mu_at = _equity_setup(close)
    blp = np.log((1 + br).cumprod())
    blr = np.log1p(br)

    rows_m, rows_n = [], []
    for t in blp.index[blp.index >= START]:
        mu = mu_at(t)
        if mu is None or any(v is None for v in mu.values()):
            continue
        hist = blr[blr.index <= t].values[-360:]
        if len(hist) < getattr(profile, "BACKTEST_MIN_HIST", 120):
            continue
        paths = model.block_bootstrap_paths(hist, max(CHECKS), n=N_SIM)
        hs = np.array([0] + HORIZONS)
        drift_m = np.interp(
            np.arange(1, max(CHECKS) + 1), hs, np.array([0] + [mu[h] for h in HORIZONS])
        )
        drift_n = np.arange(1, max(CHECKS) + 1) * hist.mean()
        p0 = float(np.exp(blp.loc[t]))
        for m in CHECKS:
            tt = t + pd.offsets.MonthEnd(m)
            if tt not in blp.index:
                continue
            r = float(np.exp(blp.loc[tt]))
            for drift, bucket in ((drift_m, rows_m), (drift_n, rows_n)):
                qv = list(p0 * np.exp(np.quantile(paths[:, m - 1] + drift[m - 1], QS)))
                q = dict(zip(QK, qv))
                bucket.append(
                    {
                        "t": str(t.date()),
                        "m": m,
                        "target": str(tt.date()),
                        "p0": p0,
                        **q,
                        "realized": r,
                        "pit": _pit(r, qv),
                        "in50": q["p25"] <= r <= q["p75"],
                        "in80": q["p10"] <= r <= q["p90"],
                        "dir_hit": bool(np.sign(q["p50"] - p0) == np.sign(r - p0))
                        if q["p50"] != p0
                        else None,
                        "med_err": r / q["p50"] - 1,
                        "ret": r / p0 - 1,
                        "pred_ret": q["p50"] / p0 - 1,
                    }
                )
    by = []
    for m in CHECKS:
        a = [r for r in rows_m if r["m"] == m]
        b = [r for r in rows_n if r["m"] == m]
        by.append({"m": m, "model": _score(a), "naive": _score(b)})
    pit_hist = {
        m: np.histogram(
            [r["pit"] for r in rows_m if r["m"] == m], bins=10, range=(0, 1)
        )[0].tolist()
        for m in (12, 36)
    }
    chart = {
        m: [
            {
                "target": r["target"],
                "from": r["t"],
                **{
                    k: round(r[k], 4)
                    for k in ("p10", "p25", "p50", "p75", "p90", "realized")
                },
            }
            for r in rows_m
            if r["m"] == m
        ]
        for m in (3, 6, 12, 36, 60)
    }
    origin = {
        m: [
            {"t": r["t"], "pred": round(r["pred_ret"], 4), "real": round(r["ret"], 4)}
            for r in rows_m
            if r["m"] == m
        ]
        for m in (3, 6, 12, 36, 60)
    }
    out = {
        "generated": dt.date.today().isoformat(),
        "start": START,
        "n_origins": len({r["t"] for r in rows_m}),
        "by_horizon": by,
        "origin": origin,
        "signal": None,
        "pit_hist": pit_hist,
        "chart": chart,
        "basket": [
            {"d": str(t.date()), "v": round(float(np.exp(v)), 4)}
            for t, v in blp[blp.index >= str(int(START[:4]) - 1)].items()
        ],
        "note": getattr(
            profile,
            "BACKTEST_NOTE",
            "정량 모델만(클로드 시나리오 제외), 현재 비중으로 재구성한 바스켓 기준 — 생존편향 있음. 기준선(naive)은 같은 분포 폭에 과거 평균수익만 연장.",
        ),
    }
    (DATA / "backtest.json").write_text(
        json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    return out


def main() -> int:
    out = run()
    print("origins", out["n_origins"])
    for b in out["by_horizon"]:

        def f(d):
            if not d["n"]:
                return "n=0"
            return (
                "n=%d 80%%=%.0f%% 50%%=%.0f%% dir=%s mae=%.0f%% bias=%+.0f%% ic=%s"
                % (
                    d["n"],
                    d["cover80"] * 100,
                    d["cover50"] * 100,
                    "%.0f%%" % (d["dir_hit"] * 100)
                    if d["dir_hit"] is not None
                    else "-",
                    d["mae_med"] * 100,
                    d["bias"] * 100,
                    "%.2f" % d["ic"] if d.get("ic") is not None else "-",
                )
            )

        print("%2dm  model %s\n     naive %s" % (b["m"], f(b["model"]), f(b["naive"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
