# dream_btc — 비트코인 장기 가격 전망

비트코인(야후 BTC-USD, 달러/BTC)의 2014년 이후 시계열과 실질금리·기대인플레(FRED), 매일의 가상자산 뉴스(클로드 웹 분석)로 **6개월~5년** 가격 분포를 보여주는 정적 대시보드.
공개 주소 https://dream-btc.vercel.app (Vercel 프로젝트 dream-btc). 실제 거래는 dream-etf 의 BTC 슬리브(바이낸스 BTCUSDT)가 이 사이트 전망을 읽어 한다. dream_gold 엔진을 복제했고 비트코인 전용 부분은 `pipeline/profile.py`, `pipeline/model_btc.py`, `prompts/` 에 있다.

```
로컬 맥 (매일 08:45 KST, launchd)                    Vercel (정적 호스팅)
 collect(시세·RSS) → claude(리서치·분석) → build → git push → vercel deploy --prod (site/)
```

| 경로 | 내용 |
|---|---|
| `pipeline/profile.py` | 프로필: 가격 티커, 사전값(기대인플레 + 위험 프리미엄 7%), 반감기 날짜, 매크로·상대강도, 화면 문구 |
| `pipeline/collect.py` | 단일 자산(`single`), 야후 시세, Google News RSS |
| `pipeline/model.py` | 정량 앙상블(사전값·추세회귀·kNN, 워크포워드 IC 가중), 사이클, 시나리오 혼합, 블록 부트스트랩 |
| `pipeline/model_btc.py` | 비트코인 가격 이력, 사전값, 가격 시나리오(달러/BTC) → 수익 환산, 상태(200주선·반감기·나스닥 상관), 업황 차트 실적 |
| `pipeline/evaluate.py`, `backtest.py` | 일별 예측 스냅샷 채점, 과거 워크포워드 모의 성적(이력이 짧아 2020년~) |
| `prompts/` | 일별 분석, 리서치 수집, 업황 지표 시드 |
| `scripts/daily.sh`, `bootstrap.sh` | 일별 전체 실행 / 최초 구축 |

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pipeline.collect && .venv/bin/python -m pipeline.build
scripts/bootstrap.sh                       # 최초 1회(클로드 시드 + 백테스트 + 일별)
cp deploy/com.user.dream-btc-daily.plist ~/Library/LaunchAgents/ && launchctl load ~/Library/LaunchAgents/com.user.dream-btc-daily.plist
```
