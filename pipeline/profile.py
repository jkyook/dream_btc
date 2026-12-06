"""ETF 프로필 — 이 파일만 ETF 마다 다르다 (dream_btc: 비트코인 가격 · 바이낸스 BTCUSDT 무기한 기준)."""
from __future__ import annotations

SLUG = "dream_btc"
# 가격 기준은 야후 BTC-USD(2014-09~, 거래소 합성 현물). 바이낸스 BTCUSDT 무기한과 단위(달러/BTC)가 같다.
ETF_TICKER = "BTC-USD"
ETF_NAME = "비트코인 (BTC-USD · 달러/BTC)"
KIND = "btc"  # equity | lev_bond | gold | btc
ETF_FEE = 0.0  # 비트코인 자체 전망이다. 선물 펀딩비는 dream-etf 장부가 따로 뺀다.
HOLDINGS = {"kind": "single", "url": None}
HISTORY_START = "2014-09-01"  # 야후 BTC-USD 는 2014-09-17 부터
# 이력이 짧아(약 12년) 백테스트는 5년(60개월) 이력이 쌓인 2019년부터 한다.
BACKTEST_START = "2019-12-31"
BACKTEST_MIN_HIST = 60
BACKTEST_NOTE = "사전값(10년 기대인플레 + 위험 프리미엄 7%) + 가격 추세·유사국면(표본외 IC 가중). 클로드 가격 시나리오 제외. 이력이 짧아 2020년부터만 채점합니다. 기준선(naive)은 같은 분포 폭에 과거 평균수익만 연장."

UNDERLYING = "BTC"
BREAKEVEN = "T10YIE"  # FRED 10년 기대인플레
REAL_YIELD = "DFII10"  # FRED 10년 실질금리
PRIOR_INFL_DEFAULT = 0.025
# 장기 사전 기대 = 기대인플레 + 위험 프리미엄. 과거 연복리(2014~ 약 50%)는 초기 채택기의 값이라 쓰지 않고,
# 변동성(연 60~80%)이 주식의 3~4배인 위험자산에 주식 수준의 프리미엄만 준다.
PRIOR_PREMIUM = 0.07
# 반감기(블록 보상 절반). 사이클 위치 표시와 클로드 분석 참고용(모델 입력은 아님).
HALVINGS = ["2012-11-28", "2016-07-09", "2020-05-11", "2024-04-20", "2028-04-15"]

SCORED_N = 1
NEWS_N = 1
FUND_N = 0
ANALYST_N = 0
POOL_N = 1
POOL_MIN_YEARS = 8
DAILY_JUMP_MAX = 0.60  # 일간 ±60% 넘게 튀는 값만 오류로 버린다(2020-03-12 −37% 는 실제).

YAHOO_OVERRIDE = {}
NAME_KO = {"BTC": "비트코인"}

MACRO = [
    {"id": "US10Y", "yahoo": "^TNX", "name": "미국 10년물 금리(%)", "sign": -1, "unit": "%"},
    {"id": "DXY", "yahoo": "DX-Y.NYB", "name": "달러인덱스", "sign": -1},
    {"id": "NDX", "yahoo": "^NDX", "name": "나스닥 100(위험선호)", "sign": +1},
    {"id": "VIX", "yahoo": "^VIX", "name": "VIX 변동성", "sign": -1},
    {"id": "GOLD", "yahoo": "GC=F", "name": "금 가격($/oz)", "sign": +1},
    {"id": "ETH", "yahoo": "ETH-USD", "name": "이더리움(코인 시장 폭)", "sign": +1},
    {"id": "COIN", "yahoo": "COIN", "name": "코인베이스 주가", "sign": +1},
    {"id": "IBIT", "yahoo": "IBIT", "name": "현물 ETF(IBIT)", "sign": +1},
]
EXTRA_TICKERS = ["GC=F", "ETH-USD", "^NDX", "COIN", "MSTR", "IBIT"]
RELATIVE = [
    {"a": "BTC-USD", "b": "^NDX", "name": "비트코인 / 나스닥100"},
    {"a": "BTC-USD", "b": "GC=F", "name": "비트코인 / 금"},
    {"a": "ETH-USD", "b": "BTC-USD", "name": "이더리움 / 비트코인"},
]

INDUSTRY_NEWS = [
    "bitcoin price outlook",
    "bitcoin ETF flows",
    "bitcoin halving miners",
    "crypto regulation SEC stablecoin",
    "bitcoin treasury companies MicroStrategy",
    "Federal Reserve liquidity dollar",
    "비트코인 전망",
]

CYCLE_THR = 0.50  # 비트코인은 ±50%(로그) 되돌림부터 사이클 전환으로 본다


def segment_of(member: dict, info: dict) -> str:
    return "가상자산"


def heat_flags(r: dict) -> list:
    return []


UI = {
    "title": "dream_btc · 비트코인 장기 전망",
    "brand_sub": "비트코인 장기 전망",
    "desc": "비트코인(달러/BTC) 반감기 사이클·유동성·현물 ETF 수요 기반 6개월~5년 가격 전망 · 바이낸스 BTCUSDT 기준",
    "logo": "₿",
    "main_note": "회색 선 = 비트코인 월말 가격(야후 BTC-USD, 2014-09~) · 굵은 선 = 주간 가격 · 음영 = 전망 분포(진한 25~75%, 연한 10~90%) · 로그 축",
    "industry_title": "오늘의 업황 판단 · 가격과 장기 추세선",
    "industry_note": "비트코인 가격(분기 평균, 실선)과 200주 이동평균(장기 바닥선 역할), 기관 컨센서스 전망(점선), 미국 10년 실질금리, 나스닥 대비 상대강도. 범례에서 켜고 끌 수 있습니다. 비트코인은 달러 유동성이 늘고 실질금리가 내릴 때 강했고, 반감기 뒤 12~18개월에 고점을 낸 경우가 많았습니다(표본 3번).",
    "cycle_title": "비트코인 사이클 위치",
    "cycle_note": "비트코인 가격 2014년 이후. ±50%(로그) 이상 되돌림을 사이클 전환으로 판정(2017·2021 고점, 2018·2022 저점 등). 막대 = 각 사이클 등락률.",
    "cons_title": "구성 노출 분석",
    "cons_note": "비트코인 하나를 다룹니다. 바이낸스 BTCUSDT 무기한 선물은 현물 비트코인 지수를 따라가고, 보유비용은 펀딩비로 냅니다(dream-etf 장부에서 차감). 행을 누르면 가격 시나리오와 수익 환산이 열립니다.",
    "macro_note": "신호 = 12개월 변화의 10년 z점수 × 비트코인에 대한 통상적 방향(+우호/−비우호: 금리·달러·변동성 상승은 비우호, 나스닥·이더리움·관련주 강세는 우호). 선행상관 = 지표 12개월 변화와 비트코인 이후 12개월 수익의 2014년 이후 상관.",
    "research_note": "목록은 클로드가 IB·자산운용사 디지털자산 리서치, 온체인 분석가, 현물 ETF 운용사 발표를 검색해 추가합니다. 핵심 논리는 해당 기관의 주장 요약이며 이 사이트의 의견이 아닙니다.",
    "an_title": "비트코인 가격 전망 요약",
    "method_extra": "<li><b>비트코인 모델</b> — 사전값은 10년 기대인플레(FRED T10YIE) + 위험 프리미엄 7%입니다. 2014년 이후 연복리(약 50%)는 초기 채택기 값이라 미래 기대로 쓰지 않습니다. 그 위에 가격 추세회귀·유사국면을 표본외 IC 만큼 더하고, 클로드 가격 시나리오(12·36개월 뒤 달러/BTC)를 수익으로 환산해 혼합합니다. 반감기 위치·200주선·현물 ETF 흐름은 업황 판단 근거로만 씁니다.</li>",
    "fan_note": "비트코인 자체 가격 전망입니다. 선물 펀딩비는 포함하지 않습니다.",
    "warn": "투자 권유가 아닙니다. 비트코인은 2018·2022년처럼 고점에서 −75% 넘게 하락한 적이 있고, 연 변동성이 주식의 3~4배입니다. 이력이 12년뿐이라 통계 추정의 오차가 큽니다. 전망은 범위로 읽어 주세요.",
    "foot": "dream_btc · 매일 자동 갱신 · 데이터: Yahoo Finance(BTC-USD), FRED, Google News · 투자 판단의 책임은 본인에게 있습니다",
    "signal_label": None,
    "holdings_src": "—",
}
