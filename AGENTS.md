# AI 에이전트 지침 (dream_btc)

- 비트코인 장기(6개월~5년) 전망 사이트. 가격 기준은 야후 BTC-USD(2014-09~), 실제 거래 상품은 바이낸스 BTCUSDT(dream-etf 의 BTC 슬리브).
- dream_gold 엔진을 복제했다. 비트코인 전용 코드는 `pipeline/profile.py`, `pipeline/model_btc.py`, `prompts/` 와 `KIND == "btc"` 분기(build·backtest·collect·site/app.js)에만 있다.
- 답변·커밋 메시지는 한국어. 커밋은 master 에 직접, 푸시는 일별 자동 실행(`scripts/daily.sh`)이 한다.
- 파이썬은 저장소 `.venv`(3.9). 시스템/conda python 으로 모델을 돌리지 않는다.
- 「오늘 분석 다시 돌려줘」 → `FORCE=1 scripts/daily.sh` (로그 `logs/daily_<날짜>.log`). 최초 구축은 `scripts/bootstrap.sh`.
- 매일 08:45 KST(launchd `com.user.dream-btc-daily`). 리서치 수집은 토·일(RESEARCH_DOW "6 7").
- 배포: Vercel 프로젝트 `dream-btc`, 공개 주소 **https://dream-btc.vercel.app**. `cd site && vercel deploy --prod --yes`. 계산은 로컬에서만 한다.
- 거래 서버(EC2 binance-lite: 바이낸스 키·hanto 원격실행 권한 보유)에 이 사이트를 올리거나 포트를 열지 않는다.
- 공통 엔진(pipeline/model.py·evaluate.py·backtest.py 공통부, site/*)을 고치면 dream_gold·dream_arty·dream_xbi·dream_tmf·dream_xle 와 맞춘다.
- 모델 변경 시 워크포워드 IC(`site/data/latest.json` → `model.ensemble`)와 백테스트를 전후 비교해 보고한다.
