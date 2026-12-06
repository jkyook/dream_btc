# 비트코인 전망 시드 (1회) — dream_btc

`data/industry_series.json` 을 새로 만든다. 실적(과거 비트코인 가격·200주선·실질금리·나스닥 대비)은 코드가 야후·FRED 에서 자동으로 채우므로 **전망(forecast) 점만** 넣는다. 오늘은 {{DATE}}.
WebSearch/WebFetch 로 최근 1~2개월 내 발표된 IB·자산운용사 비트코인 가격 전망(스탠다드차타드·번스타인·JP모간·씨티·반에크·비트와이즈·갤럭시 등)을 확인한다.

## 시리즈 (freq "Q", p 는 "2027Q2")
1. `btc` 비트코인 가격(달러/BTC, mode level, unit "$", group "price") — 확인된 전망 시점(분기)만, 중앙값 v, range=[최저 기관, 최고 기관]

## 형식
```json
{
  "updated": "{{DATE}}",
  "note": "실적: 비트코인 가격·200주선은 야후 BTC-USD, 실질금리는 FRED(분기 평균) 자동. 전망은 IB·자산운용사 공개 전망(src 표기)",
  "groups": [{"id": "price", "name": "비트코인 가격", "unit": "$", "log": true}],
  "series": [
    {"id": "btc", "name": "비트코인 가격(달러)", "group": "price", "freq": "Q", "mode": "level", "unit": "$", "default": true, "color": "#f7931a",
     "source": "IB·운용사 공개 전망", "points": [{"p": "2027Q4", "v": 60000, "range": [40000, 120000], "type": "forecast", "src": "..."}]}
  ]
}
```
- 숫자는 예시일 뿐이니 확인한 출처로 정한다. 확인 못 한 분기는 빼라. 추측 금지.
저장 후 `.venv/bin/python -c "import json;d=json.load(open('data/industry_series.json'));print([(s['id'],len(s['points'])) for s in d['series']])"` 로 검증하고 결과만 출력한다. 이 파일 외에는 수정하지 않는다.
