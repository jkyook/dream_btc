"""장기(6개월~5년) 예측 모델.

구성
  1) USD 환산 월간 시세(1985~) → 현재 ETF 비중으로 재구성한 바스켓 지수
  2) 추세·평균회귀 회귀: 미래 h개월 로그수익 ~ 5년 이동평균 괴리(f1) + 12개월 모멘텀(f2)
     (비중 상위 장기 이력 종목 풀링) — 기울기 50% 축소(shrink)
  3) 워크포워드 표본외 검증(IC·적중률)
  4) 업종 사이클(지그재그 고점·저점) 위치 → 성숙도
  5) 역사적 유사국면(f1 백분위 근접 시점들의 이후 수익)
  6) 뉴스·업황 점수(일별 클로드 분석, -2~+2) → 단기 가중 보정
  7) 블록 부트스트랩(12개월 블록) 몬테카를로 → 분위수 팬차트
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .config import ETF_FEE, ETF_TICKER, HORIZONS
from .profile import POOL_MIN_YEARS, POOL_N

SHRINK = 0.5
KNN_TRAIN_MAX = 30000  # kNN 학습 표본 상한(메모리)
N_SIM = 4000
BLOCK = 12
RNG = np.random.default_rng(20261129)


# ---------------------------------------------------------------- data prep
def usd_daily(close: pd.DataFrame, members: list) -> dict:
    out = {}
    for u in members:
        if not u.get("yahoo") or u["yahoo"] not in close:
            continue
        s = close[u["yahoo"]]
        if s.dropna().empty:
            continue
        if u.get("fx"):
            if u["fx"] not in close:
                continue
            s = s / close[u["fx"]].ffill().bfill()
        if u["yahoo"].endswith(".L"):
            s = s / 100.0  # 펜스 → 파운드
        out[u["id"]] = s
    return out


def long_ids(usd: pd.DataFrame, members: list) -> list:
    """정량 앙상블 학습용: 비중 상위 중 이력 POOL_MIN_YEARS 년 이상."""
    ids = []
    for u in members:
        k = u["id"]
        if k in usd and usd[k].notna().sum() >= 12 * POOL_MIN_YEARS:
            ids.append(k)
        if len(ids) >= POOL_N:
            break
    if len(ids) < 3:  # 이력 짧은 ETF: 7년 이상으로 완화
        ids = [u["id"] for u in members if u["id"] in usd and usd[u["id"]].notna().sum() >= 84][:POOL_N]
    return ids


def usd_monthly(close: pd.DataFrame, members: list) -> pd.DataFrame:
    """종목별 USD 월말 종가. proxy 가 있으면 상장 전 구간을 대체 수익률로 잇는다."""
    out = usd_daily(close, members)
    d = pd.DataFrame(out).resample("ME").last()
    # 상장 전 구간은 NaN 유지, 상장 후 결측만 ffill
    for c in d:
        first = d[c].first_valid_index()
        if first is not None:
            d.loc[first:, c] = d.loc[first:, c].ffill()
    rets = d.pct_change(fill_method=None)
    for u in members:
        if u.get("proxy"):
            r = sum(rets[k] * w for k, w in u["proxy"].items())
            if u["id"] in rets:  # 상장 후 실제 수익률 우선, 상장 전은 대체
                r = rets[u["id"]].where(rets[u["id"]].notna(), r)
            rets[u["id"]] = r
            d[u["id"]] = (1 + r.fillna(0)).cumprod().where(r.notna().cumsum() > 0)
    return d, rets


def basket(rets: pd.DataFrame, weights: dict) -> pd.Series:
    w = pd.Series(weights).reindex(rets.columns).fillna(0)
    avail = rets.notna()
    wm = avail.mul(w, axis=1)
    norm = wm.sum(axis=1)
    r = (rets.fillna(0) * wm).sum(axis=1) / norm.replace(0, np.nan)
    r = r[norm > 0.15]  # 비중 15% 이상 확보된 시점부터
    return r


def features(logp: pd.Series) -> pd.DataFrame:
    ma60 = logp.rolling(60, min_periods=48).mean()
    return pd.DataFrame(
        {
            "f1": logp - ma60,  # 5년 평균 대비 괴리(로그)
            "f2": logp - logp.shift(12),  # 12개월 모멘텀
            "dd36": logp - logp.rolling(36, min_periods=24).max(),
        }
    )


def fwd(logp: pd.Series, h: int) -> pd.Series:
    return logp.shift(-h) - logp


# ---------------------------------------------------------------- ensemble
FEATS = ["f1", "f2", "dd36"]
PRIOR_ANNUAL = math.log(1.08)  # 장기 주식 위험프리미엄 수준의 사전 기대(연 8%)
K_NN = 80
MAX_W = 0.35  # 신호(회귀·kNN) 하나의 최대 가중
IC_FULL = 0.15  # 이 IC 이상이면 최대 가중


def pooled_panel(logps: dict, h: int) -> pd.DataFrame:
    rows = []
    for k, lp in logps.items():
        f = features(lp)
        f["y"] = fwd(lp, h)
        f["id"] = k
        rows.append(f)
    p = pd.concat(rows).replace([np.inf, -np.inf], np.nan)
    return p.dropna(subset=FEATS)


class Ens:
    """사전값(장기 평균) + 추세회귀 + 유사국면 kNN. 회귀·kNN 은 50% 축소."""

    def __init__(self, train: pd.DataFrame, h: int):
        tr = train.dropna(subset=["y"])
        self.h = h
        self.n = len(tr)
        self.mean_y = float(tr["y"].mean())
        self.prior = 0.5 * self.mean_y + 0.5 * PRIOR_ANNUAL * h / 12
        X = tr[["f1", "f2"]].values
        X1 = np.column_stack([np.ones(len(X)), X])
        with np.errstate(all="ignore"):
            self.beta = np.linalg.lstsq(X1, tr["y"].values, rcond=None)[0]
            res = tr["y"].values - X1 @ self.beta
        self.r2 = float(1 - res.var() / tr["y"].var())
        Z = tr[FEATS].values
        yv = tr["y"].values
        if len(Z) > KNN_TRAIN_MAX:
            idx = np.random.default_rng(h).choice(len(Z), KNN_TRAIN_MAX, replace=False)
            Z, yv = Z[idx], yv[idx]
        self.mu, self.sd = Z.mean(0), Z.std(0) + 1e-9
        self.Z = (Z - self.mu) / self.sd
        self.y = yv

    def reg(self, F: np.ndarray) -> np.ndarray:
        with np.errstate(all="ignore"):
            raw = self.beta[0] + F[:, :2] @ self.beta[1:]
        return self.mean_y + SHRINK * (raw - self.mean_y)

    def knn(self, F: np.ndarray) -> np.ndarray:
        Zq = (F - self.mu) / self.sd
        k = min(K_NN, len(self.y))
        raw = np.empty(len(Zq))
        for a in range(0, len(Zq), 128):  # 메모리 절약: 128행씩
            d = ((Zq[a:a + 128, None, :] - self.Z[None, :, :]) ** 2).sum(-1)
            idx = np.argpartition(d, k - 1, axis=1)[:, :k]
            raw[a:a + 128] = self.y[idx].mean(1)
        return self.mean_y + SHRINK * (raw - self.mean_y)


def _ic(a, b) -> float:
    return float(np.corrcoef(a, b)[0, 1]) if len(a) > 10 else 0.0


def walk_forward(panel: pd.DataFrame, h: int, start_year: int = 2005) -> pd.DataFrame:
    """연 1회 재학습. 학습 표본은 (시점+h개월) 이 예측 연도 시작 이전인 것만 — 미래정보 차단."""
    out = []
    for yr in range(start_year, pd.Timestamp.today().year + 1):
        t0 = pd.Timestamp(yr, 1, 1)
        train = panel[panel.index + pd.DateOffset(months=h) < t0]
        test = panel[(panel.index >= t0) & (panel.index < pd.Timestamp(yr + 1, 1, 1))].dropna(subset=["y"])
        if train["y"].notna().sum() < 200 or test.empty:
            continue
        m = Ens(train, h)
        F = test[FEATS].values
        out.append(pd.DataFrame({"prior": m.prior, "reg": m.reg(F), "knn": m.knn(F), "y": test["y"].values,
                                 "id": test["id"].values}, index=test.index))
    return pd.concat(out) if out else pd.DataFrame()


def fit_ensemble(logps: dict) -> dict:
    res = {}
    for h in HORIZONS:
        panel = pooled_panel(logps, h)
        wf = walk_forward(panel, h)
        ic_reg = _ic(wf["reg"], wf["y"]) if len(wf) else 0.0
        ic_knn = _ic(wf["knn"], wf["y"]) if len(wf) else 0.0
        w_reg = MAX_W * float(np.clip(ic_reg / IC_FULL, 0, 1))
        w_knn = MAX_W * float(np.clip(ic_knn / IC_FULL, 0, 1))
        w_pri = 1 - w_reg - w_knn
        info = {"ic_reg": ic_reg, "ic_knn": ic_knn, "w_prior": w_pri, "w_reg": w_reg, "w_knn": w_knn,
                "n_oos": int(len(wf))}
        if len(wf):
            ens = w_pri * wf["prior"] + w_reg * wf["reg"] + w_knn * wf["knn"]
            info["ic_ens"] = _ic(ens, wf["y"]) if (w_reg + w_knn) > 0 else None
            info["hit_ens"] = float((np.sign(ens - ens.median()) == np.sign(wf["y"] - wf["y"].median())).mean()) if (w_reg + w_knn) > 0 else None
            # 예측 bias: 표본외 평균 예측 vs 실현 (연율)
            info["oos_mean_pred_ann"] = float(math.expm1(ens.mean() * 12 / h))
            info["oos_mean_real_ann"] = float(math.expm1(wf["y"].mean() * 12 / h))
            info["period"] = [str(wf.index.min().date()), str(wf.index.max().date())]
        m = Ens(panel, h)
        info.update({"b0": float(m.beta[0]), "b_f1": float(m.beta[1]), "b_f2": float(m.beta[2]), "r2": m.r2,
                     "n": m.n, "prior": m.prior, "mean_y": m.mean_y})
        res[h] = {"model": m, "info": info}
    return res


def ens_predict(ens: dict, h: int, f: dict | None) -> dict:
    m, i = ens[h]["model"], ens[h]["info"]
    if not f or any(f.get(k) is None or not np.isfinite(f.get(k)) for k in FEATS):
        return {"total": m.prior, "prior": m.prior, "reg": None, "knn": None}
    F = np.array([[f[k] for k in FEATS]])
    r, k = float(m.reg(F)[0]), float(m.knn(F)[0])
    tot = i["w_prior"] * m.prior + i["w_reg"] * r + i["w_knn"] * k
    return {"total": float(tot), "prior": m.prior, "reg": r, "knn": k}


# ---------------------------------------------------------------- cycles
def zigzag(logp: pd.Series, thr: float = 0.40) -> list:
    """로그가격 기준 thr(≈ -33%/+49%) 이상 되돌림을 사이클 전환으로 본다."""
    s = logp.dropna()
    piv = []
    if len(s) < 2:
        return piv
    hi_t = lo_t = s.index[0]
    hi = lo = s.iloc[0]
    mode = None
    for t, v in s.items():
        if mode is None:
            if v > hi:
                hi, hi_t = v, t
            if v < lo:
                lo, lo_t = v, t
            if hi - v >= thr:
                piv.append(("peak", hi_t, hi))
                mode, lo, lo_t = "down", v, t
            elif v - lo >= thr:
                piv.append(("trough", lo_t, lo))
                mode, hi, hi_t = "up", v, t
        elif mode == "up":
            if v > hi:
                hi, hi_t = v, t
            elif hi - v >= thr:
                piv.append(("peak", hi_t, hi))
                mode, lo, lo_t = "down", v, t
        else:
            if v < lo:
                lo, lo_t = v, t
            elif v - lo >= thr:
                piv.append(("trough", lo_t, lo))
                mode, hi, hi_t = "up", v, t
    return piv


def cycle_state(logp: pd.Series, thr: float = 0.40) -> dict:
    s = logp.dropna()
    piv = zigzag(s, thr)
    if not piv:
        return {"phase": "n/a"}
    ups, downs = [], []
    for a, b in zip(piv, piv[1:]):
        months = (b[1].year - a[1].year) * 12 + b[1].month - a[1].month
        chg = float(math.expm1(b[2] - a[2]))
        (ups if a[0] == "trough" else downs).append(
            {
                "from": str(a[1].date()),
                "to": str(b[1].date()),
                "months": months,
                "change": chg,
            }
        )
    last = piv[-1]
    now_t, now_v = s.index[-1], s.iloc[-1]
    months = (now_t.year - last[1].year) * 12 + now_t.month - last[1].month
    since = float(math.expm1(now_v - last[2]))
    phase = "상승 사이클" if last[0] == "trough" else "하락 사이클"
    ref = ups if last[0] == "trough" else downs
    med_m = float(np.median([x["months"] for x in ref])) if ref else None
    med_c = float(np.median([x["change"] for x in ref])) if ref else None
    maturity = None
    if ref:
        if last[0] == "trough":
            a = math.log1p(since) / max(math.log1p(med_c), 1e-6)
        else:
            a = math.log1p(since) / min(math.log1p(med_c), -1e-6)
        maturity = float(max(a, months / max(med_m, 1)))
    peak_since = float(math.expm1(now_v - s[s.index >= last[1]].max()))
    return {
        "phase": phase,
        "pivot": last[0],
        "pivot_date": str(last[1].date()),
        "months": int(months),
        "change_since_pivot": since,
        "median_months": med_m,
        "median_change": med_c,
        "maturity": maturity,
        "from_cycle_high": peak_since,
        "n_up": len(ups),
        "n_down": len(downs),
        "ups": ups,
        "downs": downs,
        "pivots": [{"type": p[0], "date": str(p[1].date())} for p in piv],
    }


# ---------------------------------------------------------------- analogs
def analogs(logp: pd.Series, horizons=(12, 24, 36, 60)) -> dict:
    f = features(logp)
    cur = f["f1"].iloc[-1]
    hist = f["f1"].dropna()
    pct = float((hist < cur).mean())
    band = hist[
        (hist >= hist.quantile(max(pct - 0.07, 0)))
        & (hist <= hist.quantile(min(pct + 0.07, 1)))
    ]
    out = {
        "current_f1": float(cur),
        "percentile": pct,
        "n_months": int(len(band)),
        "by_h": {},
    }
    for h in horizons:
        y = fwd(logp, h).reindex(band.index).dropna()
        if len(y) < 6:
            continue
        r = np.expm1(y)
        out["by_h"][h] = {
            "median": float(np.median(r)),
            "p25": float(np.quantile(r, 0.25)),
            "p75": float(np.quantile(r, 0.75)),
            "prob_up": float((r > 0).mean()),
            "n": int(len(y)),
        }
    return out


# ---------------------------------------------------------------- simulation
def block_bootstrap_paths(
    r: np.ndarray, months: int, n: int = N_SIM, block: int = BLOCK
) -> np.ndarray:
    """월간 로그수익(평균 제거) 블록 부트스트랩 누적경로 (n, months)."""
    r = r - r.mean()
    T = len(r)
    nb = int(math.ceil(months / block))
    starts = RNG.integers(0, T - block, size=(n, nb))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(n, -1)[
        :, :months
    ]
    return np.cumsum(r[idx], axis=1)


SCEN_W = {6: 0.5, 12: 0.5, 24: 0.4, 36: 0.3, 60: 0.2}  # 펀더멘털 시나리오 가중(나머지는 정량 앙상블)


def scenario_logret(sc: dict | None, h: int, prior_ann: float) -> tuple:
    """클로드 시나리오 {bull/base/bear: {p, r12, r36}} → h개월 기대 로그수익, 확률가중 단순수익.

    r12·r36 은 USD 총수익(단순). 6개월=12개월 로그의 절반, 24개월=보간, 60개월=r36 + 2년 사전값."""
    if not sc:
        return None, None
    tot_p, acc = 0.0, 0.0
    for name in ("bull", "base", "bear"):
        c = sc.get(name)
        if not c:
            continue
        p = float(c.get("p", 0) or 0)
        l12 = math.log1p(max(float(c.get("r12", 0) or 0), -0.95))
        l36 = math.log1p(max(float(c.get("r36", c.get("r12", 0)) or 0), -0.95))
        if h <= 12:
            l = l12 * h / 12
        elif h <= 36:
            l = l12 + (l36 - l12) * (h - 12) / 24
        else:
            l = l36 + prior_ann * (h - 36) / 12
        acc += p * math.expm1(l)
        tot_p += p
    if tot_p <= 0:
        return None, None
    simple = acc / tot_p
    return math.log1p(simple), simple


def tilt(score: float, h: int, per_year: float) -> float:
    """뉴스/업황 점수(-2~+2) → h개월 누적 로그수익 보정. 12개월까지 선형, 이후 감쇠."""
    if not score:
        return 0.0
    yrs = min(h, 12) / 12 + max(h - 12, 0) / 12 * 0.25
    return float(score * per_year * yrs)


def run(close: pd.DataFrame, holdings: dict, analysis: dict | None, members: list, cycle_thr: float = 0.40) -> dict:
    weights = holdings["weights"]
    close = close.where(close > 0)
    usd, rets = usd_monthly(close, members)
    lids = long_ids(usd, members)
    logps = {k: np.log(usd[k].dropna()) for k in lids}
    ens = fit_ensemble(logps)

    scores = (analysis or {}).get("scores", {}) or {}
    ind = float((analysis or {}).get("industry_score", 0) or 0)

    # --- 종목별
    cons = []
    exp_simple = {h: {} for h in HORIZONS}
    for u in members:
        k = u["id"]
        if k not in usd or usd[k].dropna().empty or weights.get(k, 0) <= 0:
            continue
        lp = np.log(usd[k].dropna())
        proxy_note = None
        if u.get("proxy"):
            proxy_note = "상장 이전 구간은 대체 수익률 → " + " + ".join("%s %.0f%%" % (p, w * 100) for p, w in u["proxy"].items())
        f = features(lp)
        use_pool = len(lp) >= 72
        f1 = float(f["f1"].iloc[-1]) if use_pool and not np.isnan(f["f1"].iloc[-1]) else None
        f2 = float(f["f2"].iloc[-1]) if len(lp) > 13 else None
        fd = {kk: float(f[kk].iloc[-1]) for kk in FEATS} if use_pool else None
        sc = scores.get(k, {}) if isinstance(scores.get(k), dict) else {"news": scores.get(k, 0)}
        news_s = float(sc.get("news", 0) or 0)
        scen = sc.get("scenarios")
        er, parts = {}, {}
        for h in HORIZONS:
            pr = ens_predict(ens, h, fd)
            quant = pr["total"]
            sl, _ = scenario_logret(scen, h, PRIOR_ANNUAL)
            mu = quant if sl is None else (1 - SCEN_W[h]) * quant + SCEN_W[h] * sl
            t_news = tilt(news_s + ind * 0.5, min(h, 12), 0.03)
            parts[h] = {kk: (None if v is None else float(math.expm1(v))) for kk, v in pr.items()}
            parts[h]["scenario"] = None if sl is None else float(math.expm1(sl))
            parts[h]["w_scenario"] = 0.0 if sl is None else SCEN_W[h]
            parts[h]["tilt"] = float(t_news)
            parts[h]["signal"] = None
            mu += t_news
            er[h] = mu
            exp_simple[h][k] = math.expm1(mu)
        r_m = lp.diff().dropna()
        yrs = len(lp) / 12

        def cagr(n):
            return float(math.expm1((lp.iloc[-1] - lp.iloc[-1 - 12 * n]) / n)) if len(lp) > 12 * n else None

        mdd = float((np.exp(lp - lp.cummax()) - 1).min())
        cons.append({
            "id": k, "name": sc.get("name_ko") or u.get("name_ko") or u["name"], "name_en": u["name"],
            "segment": u.get("segment") or "", "ccy": u.get("ccy"), "yahoo": u.get("yahoo"),
            "weight": weights.get(k, 0), "exposure_pct": holdings["exposure_pct"].get(k, 0), "proxy": proxy_note,
            "history_years": round(yrs, 1), "ret_1y": cagr(1), "cagr_3y": cagr(3), "cagr_5y": cagr(5),
            "cagr_10y": cagr(10), "cagr_20y": cagr(20), "vol_ann": (float(r_m.std() * math.sqrt(12)) if len(r_m) >= 2 else None), "max_dd": mdd,
            "f1": f1, "f2": f2, "f1_pct": float((f["f1"].dropna() < f1).mean()) if f1 is not None else None,
            "cycle": {kk: vv for kk, vv in cycle_state(lp, cycle_thr).items() if kk not in ("ups", "downs")} if yrs >= 8 else None,
            "exp_return": {h: float(math.expm1(er[h])) for h in HORIZONS}, "exp_parts": parts,
            "score_news": news_s, "scenarios": scen, "comment": sc.get("comment"), "scored": bool(scen),
        })

    # --- 바스켓(ETF)
    br = basket(rets, weights)
    blp = np.log((1 + br).cumprod())
    mu_b = {}
    for h in HORIZONS:
        tot = sum(weights.get(k, 0) * exp_simple[h].get(k, 0) for k in exp_simple[h])
        wsum = sum(weights.get(k, 0) for k in exp_simple[h])
        mu_b[h] = math.log1p(tot / wsum) - ETF_FEE * h / 12
    etf = close[ETF_TICKER].dropna()
    contrib = {h: {k: weights.get(k, 0) * exp_simple[h].get(k, 0) for k in exp_simple[h]} for h in HORIZONS}
    out = distribution(br, mu_b, etf, contrib)
    # 추적 검증: 주간 수익률 상관 (재구성 바스켓 vs 실제 ETF)
    dd = pd.DataFrame(usd_daily(close, members)).ffill().resample("W-FRI").last().pct_change(fill_method=None)
    bw = basket(dd, weights)
    ew = etf.resample("W-FRI").last().pct_change(fill_method=None)
    out["tracking"] = tracking(bw, ew)
    out["constituents"] = cons
    out["basket"] = basket_view(blp, br, cycle_thr)
    out["model"] = {
        "ensemble": {h: v["info"] for h, v in ens.items()}, "pool_ids": lids, "k_nn": K_NN,
        "prior_annual": float(math.expm1(PRIOR_ANNUAL)), "shrink": SHRINK, "n_sim": N_SIM, "block": BLOCK,
        "fee": ETF_FEE, "industry_score": ind,
    }
    return out


def tracking(bw: pd.Series, ew: pd.Series) -> dict:
    j = pd.concat([bw, ew], axis=1).dropna()
    return {
        "weeks": int(len(j)),
        "corr": float(j.corr().iloc[0, 1]) if len(j) > 5 else None,
        "etf_return": float((1 + j.iloc[:, 1]).prod() - 1) if len(j) else None,
        "basket_return": float((1 + j.iloc[:, 0]).prod() - 1) if len(j) else None,
    }


def basket_view(blp: pd.Series, br: pd.Series, cycle_thr: float = 0.40) -> dict:
    bfeat = features(blp)

    def cg(n):
        return float(math.expm1((blp.iloc[-1] - blp.iloc[-1 - 12 * n]) / n)) if len(blp) > 12 * n else None

    return {
        "start": str(br.index[0].date()),
        "f1": float(bfeat["f1"].iloc[-1]),
        "f2": float(bfeat["f2"].iloc[-1]),
        "f1_pct": float((bfeat["f1"].dropna() < bfeat["f1"].iloc[-1]).mean()),
        "cagr_10y": cg(10),
        "cagr_20y": cg(20),
        "vol_ann": float(br.std() * math.sqrt(12)),
        "max_dd": float((np.exp(blp - blp.cummax()) - 1).min()),
        "cycle": cycle_state(blp, cycle_thr),
        "analogs": analogs(blp),
    }


QS = [0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95]


def distribution(br: pd.Series, mu_b: dict, etf: pd.Series, contrib: dict | None = None) -> dict:
    """바스켓 월수익 블록 부트스트랩 + 구간별 기대 로그수익 드리프트 → 팬차트·구간표·이력."""
    r = np.log1p(br.values)
    r = r[-min(len(r), 12 * 30):]  # 최근 30년 변동성 구조
    paths = block_bootstrap_paths(r, max(HORIZONS))
    hs = np.array([0] + HORIZONS)
    ms = np.array([0] + [mu_b[h] for h in HORIZONS])
    drift = np.interp(np.arange(1, max(HORIZONS) + 1), hs, ms)
    sims = paths + drift[None, :]
    px0 = float(etf.iloc[-1])
    fan = []
    for m in range(1, max(HORIZONS) + 1):
        v = px0 * np.exp(np.quantile(sims[:, m - 1], QS))
        fan.append({"m": m, **{"p%02d" % int(q * 100): float(x) for q, x in zip(QS, v)}})
    horizon = []
    for h in HORIZONS:
        col = sims[:, h - 1]
        mins = sims[:, :h].min(axis=1)
        horizon.append({
            "h": h, "exp_return": float(math.expm1(mu_b[h])), "cagr": float(math.expm1(mu_b[h] * 12 / h)),
            "median_price": float(px0 * math.exp(np.median(col))),
            **{"p%02d" % int(q * 100): float(px0 * math.exp(np.quantile(col, q))) for q in QS},
            "prob_up": float((col > 0).mean()), "prob_loss_30": float((col < math.log(0.7)).mean()),
            "prob_dd_50": float((mins < math.log(0.5)).mean()), "contrib": (contrib or {}).get(h, {}),
        })
    bidx = (1 + br).cumprod()
    scale = px0 / float(bidx.iloc[-1])
    etf_w = etf.resample("W-FRI").last().dropna()
    return {
        "price": px0, "price_date": str(etf.index[-1].date()), "horizons": horizon, "fan": fan,
        "history_basket": [{"d": str(t.date()), "v": float(v * scale)} for t, v in bidx.items()],
        "history_etf": [{"d": str(t.date()), "v": float(v)} for t, v in etf_w.items()],
    }
