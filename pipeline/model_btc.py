"""비트코인 모델 (가격 기준 야후 BTC-USD, 달러/BTC · 바이낸스 BTCUSDT 와 같은 단위).

구성
  1) 이력: 야후 BTC-USD 일봉(2014-09~) → 월말 수익.
  2) 사전값: 연 로그 기대 ≈ log(1 + 10년 기대인플레) + PRIOR_PREMIUM. 과거 연복리는 초기 채택기 값이라
     미래 기대로 쓰지 않고 주식 수준의 위험 프리미엄만 준다.
  3) 정량 앙상블: 월간 가격의 5년선 괴리·모멘텀·낙폭으로 추세회귀·kNN, 워크포워드 표본외 IC 가중(model.py).
  4) 클로드 가격 시나리오(12·36개월 뒤 달러/BTC) → 수익으로 환산해 혼합(model.SCEN_W).
  5) 월간 로그수익 블록 부트스트랩 → 분포.
반감기 위치·200주선·나스닥 상관은 상태 상자와 클로드 분석 참고용이다(모델 입력 아님).
"""
from __future__ import annotations

import io
import math

import numpy as np
import pandas as pd
import requests

from . import model
from .config import DATA, ETF_TICKER, HORIZONS
from .profile import (
    BREAKEVEN,
    CYCLE_THR,
    DAILY_JUMP_MAX,
    HALVINGS,
    PRIOR_INFL_DEFAULT,
    PRIOR_PREMIUM,
    REAL_YIELD,
    UNDERLYING,
)

_CACHE = DATA / "cache"
_FRED_UA = {"User-Agent": "dream_btc/1.0 (macro chart)"}


# ---------------------------------------------------------------- 자료
def fred_series(series_id: str) -> pd.Series:
    """FRED 일·월간 시계열(% 단위 그대로). 실패하면 캐시, 그것도 없으면 빈 시계열."""
    _CACHE.mkdir(parents=True, exist_ok=True)
    path = _CACHE / ("fred_%s.csv" % series_id.lower())
    url = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=%s" % series_id
    try:
        raw = requests.get(url, timeout=60, headers=_FRED_UA)
        raw.raise_for_status()
        if b"," not in raw.content[:200]:
            raise ValueError("FRED 응답 형식 이상")
        path.write_bytes(raw.content)
        content = raw.content
    except Exception:
        if not path.exists():
            return pd.Series(dtype=float)
        content = path.read_bytes()
    df = pd.read_csv(io.BytesIO(content))
    s = pd.to_numeric(df[df.columns[1]], errors="coerce")
    idx = pd.to_datetime(df[df.columns[0]], errors="coerce")
    out = pd.Series(s.values, index=idx).dropna().sort_index()
    out.name = series_id
    return out


def btc_daily(close: pd.DataFrame) -> pd.Series:
    px = close[ETF_TICKER].dropna()
    px = px[px > 0]
    r = px.pct_change()
    bad = r.abs() > DAILY_JUMP_MAX
    if bad.any():
        px = px[~bad]
    return px


def monthly(px: pd.Series) -> pd.Series:
    return px.resample("ME").last().pct_change().dropna()


def prior_ann(be: pd.Series, at=None) -> float:
    """연 로그 기대수익 사전값. be = 기대인플레(%) 시계열."""
    s = be if at is None else be[be.index <= at]
    infl = float(s.iloc[-1]) / 100.0 if len(s) else PRIOR_INFL_DEFAULT
    return math.log1p(infl) + PRIOR_PREMIUM


def scen_returns(sc: dict, p0: float) -> dict:
    """가격 시나리오 {p12, p36 (달러/BTC)} → 12·36개월 단순수익 r12·r36."""
    out = {}
    for h, key in ((12, "p12"), (36, "p36")):
        v = sc.get(key, sc.get("p12"))
        if v is None:
            return {}
        out["r%d" % h] = float(v) / p0 - 1.0
    return out


def halving_position(today: pd.Timestamp) -> dict:
    """직전·다음 반감기와 경과 개월."""
    days = [pd.Timestamp(d) for d in HALVINGS]
    past = [d for d in days if d <= today]
    nxt = [d for d in days if d > today]
    last = past[-1] if past else None
    out = {
        "last": str(last.date()) if last is not None else None,
        "next": str(nxt[0].date()) if nxt else None,
    }
    if last is not None:
        out["months_since"] = round((today - last).days / 30.44, 1)
    if nxt:
        out["months_to_next"] = round((nxt[0] - today).days / 30.44, 1)
    return out


def halving_peaks(px: pd.Series) -> list:
    """각 반감기 이후 다음 반감기 전까지의 고점 시기(개월)와 상승률. 표본이 적어 참고용."""
    out = []
    days = [pd.Timestamp(d) for d in HALVINGS]
    for a, b in zip(days, days[1:]):
        seg = px[(px.index >= a) & (px.index < b)]
        # 가격 이력(2014-09~)이 반감기 시점을 덮지 못하면(2012 반감기) 건너뛴다.
        if len(seg) < 30 or (seg.index[0] - a).days > 30:
            continue
        top_t = seg.idxmax()
        out.append(
            {
                "halving": str(a.date()),
                "peak": str(top_t.date()),
                "months_to_peak": round((top_t - a).days / 30.44, 1),
                "gain_to_peak": float(seg.max() / seg.iloc[0] - 1.0),
                "complete": bool(px.index[-1] >= b),
            }
        )
    return out


# ---------------------------------------------------------------- 실행
def run(close: pd.DataFrame, holdings: dict, analysis: dict | None) -> dict:
    close = close.where(close > 0)
    px = btc_daily(close)
    gm = monthly(px)
    lp = np.log((1 + gm).cumprod())
    ens = model.fit_ensemble({UNDERLYING: lp})
    be = fred_series(BREAKEVEN)
    ry = fred_series(REAL_YIELD)
    p_ann = prior_ann(be)
    p0 = float(px.iloc[-1])

    scores = (analysis or {}).get("scores", {}) or {}
    sc = scores.get(UNDERLYING) or {}
    ind = float((analysis or {}).get("industry_score", 0) or 0)
    news_s = float(sc.get("news", 0) or 0)
    scen = sc.get("scenarios")
    if scen:
        scen = {
            k: {**v, **scen_returns(v, p0)}
            for k, v in scen.items()
            if isinstance(v, dict)
        }
        if not all("r12" in v for v in scen.values()):
            scen = None
    f = model.features(lp)
    fd = {k: float(f[k].iloc[-1]) for k in model.FEATS}
    mu_b, parts, er = {}, {}, {}
    for h in HORIZONS:
        pr = model.ens_predict(ens, h, fd)
        info = ens[h]["info"]
        dev = 0.0
        if pr["reg"] is not None:
            dev = info["w_reg"] * (pr["reg"] - ens[h]["model"].mean_y) + info[
                "w_knn"
            ] * (pr["knn"] - ens[h]["model"].mean_y)
        quant = p_ann * h / 12 + dev
        sl, _ = model.scenario_logret(scen, h, p_ann)
        mu = (
            quant
            if sl is None
            else (1 - model.SCEN_W[h]) * quant + model.SCEN_W[h] * sl
        )
        # 변동성이 금의 4배쯤이라 뉴스 보정 폭도 키운다(1점 = 12개월 ±6%).
        t_news = model.tilt(news_s + ind * 0.5, min(h, 12), 0.06)
        mu += t_news
        mu_b[h] = mu
        er[h] = math.expm1(mu)
        parts[h] = {
            "total": math.expm1(quant),
            "prior": math.expm1(p_ann * h / 12),
            "reg": None
            if pr["reg"] is None
            else math.expm1(
                p_ann * h / 12 + info["w_reg"] * (pr["reg"] - ens[h]["model"].mean_y)
            ),
            "knn": None
            if pr["knn"] is None
            else math.expm1(
                p_ann * h / 12 + info["w_knn"] * (pr["knn"] - ens[h]["model"].mean_y)
            ),
            "scenario": None if sl is None else math.expm1(sl),
            "w_scenario": 0.0 if sl is None else model.SCEN_W[h],
            "tilt": t_news,
            "signal": None,
        }
    out = model.distribution(gm, mu_b, px, {h: {UNDERLYING: er[h]} for h in HORIZONS})

    def cg(s, n):
        return (
            float(math.expm1((s.iloc[-1] - s.iloc[-1 - 12 * n]) / n))
            if len(s) > 12 * n
            else None
        )

    cyc = model.cycle_state(lp, CYCLE_THR)
    cons = [
        {
            "id": UNDERLYING,
            "name": "비트코인",
            "name_en": "Bitcoin (BTC-USD, USD per BTC)",
            "segment": "가상자산",
            "ccy": "USD",
            "yahoo": ETF_TICKER,
            "weight": 1.0,
            "exposure_pct": 100.0,
            "proxy": "야후 BTC-USD 연속 가격(2014-09~). 바이낸스 BTCUSDT 는 여러 현물 거래소 지수를 따라가며 단위(달러/BTC)가 같습니다.",
            "history_years": round(len(gm) / 12, 1),
            "ret_1y": cg(lp, 1),
            "cagr_3y": cg(lp, 3),
            "cagr_5y": cg(lp, 5),
            "cagr_10y": cg(lp, 10),
            "cagr_20y": cg(lp, 20),
            "vol_ann": float(gm.std() * math.sqrt(12)),
            "max_dd": float((np.exp(lp - lp.cummax()) - 1).min()),
            "f1": None,
            "f2": None,
            "f1_pct": None,
            "cycle": {k: v for k, v in cyc.items() if k not in ("ups", "downs")},
            "exp_return": {h: er[h] for h in HORIZONS},
            "exp_parts": parts,
            "score_news": news_s,
            "scenarios": scen,
            "comment": sc.get("comment"),
            "scored": bool(scen),
        }
    ]
    bv = model.basket_view(lp, gm, CYCLE_THR)
    state = btc_state(close, px, lp, ry, p_ann)
    out.update(
        {
            "constituents": cons,
            "basket": bv,
            "tracking": {
                "weeks": None,
                "corr": None,
                "etf_return": None,
                "basket_return": None,
            },
            "cycle_heat": {"flags": state.pop("flags")},
            "btc": state,
            "model": {
                "ensemble": {h: v["info"] for h, v in ens.items()},
                "pool_ids": [UNDERLYING],
                "k_nn": model.K_NN,
                "prior_annual": float(math.expm1(p_ann)),
                "shrink": model.SHRINK,
                "n_sim": model.N_SIM,
                "block": model.BLOCK,
                "fee": 0.0,
                "industry_score": ind,
                "btc_model": True,
            },
            "_basket_monthly": gm,
        }
    )
    return out


def _corr_12m(px: pd.Series, other: pd.Series) -> float | None:
    """주간 수익 52주 상관."""
    if other is None or not len(other):
        return None
    a = px.resample("W-FRI").last().pct_change()
    b = other.dropna().resample("W-FRI").last().pct_change()
    j = pd.concat([a, b], axis=1).dropna().iloc[-52:]
    if len(j) < 30:
        return None
    return float(j.iloc[:, 0].corr(j.iloc[:, 1]))


def btc_state(close, px, lp, ry, p_ann) -> dict:
    """비트코인 상태 상자·과열 점검용 숫자."""
    p0 = float(px.iloc[-1])
    weekly = px.resample("W-FRI").last()
    ma200w = float(weekly.iloc[-200:].mean()) if len(weekly) >= 200 else None
    ma200d = float(px.iloc[-200:].mean()) if len(px) >= 200 else None
    ath = float(px.max())
    dd = p0 / ath - 1.0
    lm = lp.iloc[-1]
    dev4 = float(math.expm1(lm - lp.iloc[-48:].mean())) if len(lp) > 48 else None
    vol_3m = (
        float(np.log(px).diff().iloc[-90:].std() * math.sqrt(365))
        if len(px) > 90
        else None
    )
    ndx = close["^NDX"] if "^NDX" in close else None
    gold = close["GC=F"] if "GC=F" in close else None
    c_ndx = _corr_12m(px, ndx)
    c_gold = _corr_12m(px, gold)
    ry_now = float(ry.iloc[-1]) / 100.0 if len(ry) else None
    hv = halving_position(px.index[-1])
    peaks = halving_peaks(px)
    flags = []
    if ma200w and p0 / ma200w > 3.0:
        flags.append(
            "200주 이동평균의 %.1f배 — 2017·2021년 고점 부근(4~5배)에 가까워질수록 이후 하락 폭이 컸습니다"
            % (p0 / ma200w)
        )
    if ma200w and p0 < ma200w:
        flags.append(
            "200주 이동평균(%s) 아래 — 과거 2015·2018·2022년 바닥 구간에서만 나타난 저평가 영역"
            % ("$%.0f" % ma200w)
        )
    if dd < -0.5:
        flags.append("사상 최고가 대비 %.0f%% — 과거 약세장 바닥은 −75~−85%%였습니다" % (dd * 100))
    if hv.get("months_since") is not None and 12 <= hv["months_since"] <= 20:
        flags.append(
            "반감기 뒤 %.0f개월 — 2013·2017·2021년 고점이 반감기 뒤 12~18개월에 나왔습니다(표본 3번, 현물 ETF 이후 달라졌을 수 있음)"
            % hv["months_since"]
        )
    if c_ndx is not None and c_ndx > 0.5:
        flags.append("나스닥과 1년 주간 상관 %.2f — 주식 하락장에서 분산 효과가 약합니다" % c_ndx)
    return {
        "price": p0,
        "ath": ath,
        "drawdown": dd,
        "ma200w": ma200w,
        "ma200d": ma200d,
        "mult_200w": (p0 / ma200w) if ma200w else None,
        "dev_4y": dev4,
        "vol_3m": vol_3m,
        "corr_ndx_1y": c_ndx,
        "corr_gold_1y": c_gold,
        "real_yield": ry_now,
        "halving": hv,
        "halving_peaks": peaks,
        "prior_log_ann": p_ann,
        "flags": flags,
    }


# ---------------------------------------------------------------- 업황 차트 시리즈
def _quarter_points(series: pd.Series, start: str = "2014-10-01", nd: int = 3) -> list:
    q = series.dropna().resample("QE").mean()
    q = q[q.index >= start]
    pts = [
        {
            "p": "%dQ%d" % (t.year, (t.month - 1) // 3 + 1),
            "v": round(float(v), nd),
            "type": "actual",
        }
        for t, v in q.items()
    ]
    if pts:
        pts[-1]["type"] = "estimate"  # 진행 중 분기
    return pts


def auto_series(close: pd.DataFrame) -> tuple:
    """업황 차트용 실적 시계열(분기 평균): 비트코인 가격·200주선 · 실질금리 · 나스닥 대비."""
    groups = [
        {"id": "price", "name": "비트코인 가격", "unit": "$", "log": True},
        {"id": "rates", "name": "실질금리", "unit": "%", "log": False},
        {"id": "rel", "name": "나스닥 대비", "unit": "배", "log": True},
    ]
    out = []
    px = btc_daily(close)
    pts = _quarter_points(px, nd=0)
    if pts:
        out.append(
            {
                "id": "btc",
                "name": "비트코인 가격(달러)",
                "group": "price",
                "freq": "Q",
                "mode": "level",
                "unit": "$",
                "default": True,
                "color": "#f7931a",
                "source": "Yahoo BTC-USD",
                "points": pts,
            }
        )
    ma = px.resample("W-FRI").last().rolling(200).mean().dropna()
    p = _quarter_points(ma, nd=0)
    if p:
        out.append(
            {
                "id": "ma200w",
                "name": "200주 이동평균",
                "group": "price",
                "freq": "Q",
                "mode": "level",
                "unit": "$",
                "default": True,
                "color": "#64748b",
                "source": "BTC-USD 주간 종가 200주 평균",
                "points": p,
            }
        )
    s = fred_series(REAL_YIELD)
    p = _quarter_points(s, nd=2) if len(s) else []
    if p:
        out.append(
            {
                "id": "real10",
                "name": "미국 10년 실질금리",
                "group": "rates",
                "freq": "Q",
                "mode": "level",
                "unit": "%",
                "default": True,
                "color": "#7c3aed",
                "source": "FRED %s" % REAL_YIELD,
                "points": p,
            }
        )
    if "^NDX" in close:
        rel = (px / close["^NDX"].reindex(px.index).ffill()).dropna()
        p = _quarter_points(rel, nd=3)
        if p:
            out.append(
                {
                    "id": "btc_ndx",
                    "name": "비트코인 / 나스닥100",
                    "group": "rel",
                    "freq": "Q",
                    "mode": "level",
                    "unit": "배",
                    "default": True,
                    "color": "#0ea5e9",
                    "source": "Yahoo BTC-USD ÷ ^NDX",
                    "points": p,
                }
            )
    _onchain_series(groups, out)
    return groups, out


def _onchain_series(groups: list, out: list) -> None:
    """온체인·채굴·심리·유동성 지표(pipeline/onchain.py 자동 수집)를 업황 차트 그룹으로 더한다. 실패하면 건너뛴다."""
    try:
        from .onchain import history_daily

        H = history_daily()
    except Exception as exc:  # 자료원 장애: 차트만 빠진다
        print("onchain 차트 이력 실패:", repr(exc)[:160])
        return

    def ser(name: str) -> pd.Series:
        d = H.get(name) or {}
        if not d:
            return pd.Series(dtype=float)
        s = pd.Series(d, dtype=float)
        s.index = pd.to_datetime(s.index)
        return s.sort_index()

    def add(sid, name, group, unit, color, source, series, nd=2, default=True):
        p = _quarter_points(series, nd=nd) if len(series) else []
        if p:
            out.append({"id": sid, "name": name, "group": group, "freq": "Q", "mode": "level", "unit": unit,
                        "default": default, "color": color, "source": source, "points": p})

    mv, px = ser("mvrv"), ser("price")
    if len(mv) and len(px):
        add("realized", "실현가(평균 매입가)", "price", "$", "#16a34a", "CoinMetrics 가격 ÷ MVRV", (px / mv).dropna(), nd=0)
    rev = ser("miner_rev")
    puell = (rev / rev.rolling(365, min_periods=330).mean()).dropna() if len(rev) else rev
    if len(mv) or len(puell):
        groups.append({"id": "onchain", "name": "MVRV·Puell", "unit": "배", "log": False})
        add("mvrv", "MVRV(시장가÷실현가)", "onchain", "배", "#f7931a", "CoinMetrics CapMVRVCur", mv)
        add("puell", "Puell 배수(채굴수입÷1년평균)", "onchain", "배", "#0ea5e9", "blockchain.com 채굴자 수입", puell)
    hr = ser("hashrate")
    if len(hr):
        groups.append({"id": "hash", "name": "해시레이트", "unit": "EH/s", "log": True})
        add("hashrate", "해시레이트(EH/s)", "hash", "EH/s", "#7c3aed", "CoinMetrics HashRate", hr / 1e6, nd=1)
    fg = ser("fng")
    if len(fg):
        groups.append({"id": "fng", "name": "공포·탐욕", "unit": "점", "log": False})
        add("fng", "공포·탐욕 지수(0~100)", "fng", "점", "#dc2626", "alternative.me", fg, nd=0)
    st = ser("stable")
    st = st[st > 0] if len(st) else st
    if len(st):
        groups.append({"id": "stable", "name": "스테이블코인", "unit": "$십억", "log": True})
        add("stablecap", "스테이블코인 시가총액($십억)", "stable", "$십억", "#0f9d6b", "DefiLlama", st / 1e9, nd=1)


# ---------------------------------------------------------------- 백테스트 훅
def backtest_setup(close: pd.DataFrame):
    px = btc_daily(close.where(close > 0))
    gm = monthly(px)
    lp = np.log((1 + gm).cumprod())
    panels = {h: model.pooled_panel({UNDERLYING: lp}, h) for h in HORIZONS}
    feats = model.features(lp)
    be = fred_series(BREAKEVEN)
    cache = {}
    from .backtest import _weights_for

    def mu_at(t):
        Y = t.year
        if Y not in cache:
            cache[Y] = {}
            t0 = pd.Timestamp(Y, 1, 1)
            for h in HORIZONS:
                tr = panels[h][panels[h].index + pd.DateOffset(months=h) < t0]
                cache[Y][h] = (
                    None
                    if tr["y"].notna().sum() < 36
                    else (model.Ens(tr, h), _weights_for(tr, h))
                )
        pa = prior_ann(be, t)
        fr = feats.loc[t, model.FEATS] if t in feats.index else None
        mu = {}
        for h in HORIZONS:
            dev = 0.0
            if cache[Y][h] is not None and fr is not None and fr.notna().all():
                ens, w = cache[Y][h]
                F = fr.values.astype(float)[None, :]
                dev = w["w_reg"] * (float(ens.reg(F)[0]) - ens.mean_y) + w["w_knn"] * (
                    float(ens.knn(F)[0]) - ens.mean_y
                )
            mu[h] = pa * h / 12 + dev
        return mu

    return gm, mu_at
