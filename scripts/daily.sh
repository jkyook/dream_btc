#!/bin/bash
# dream_* 일별 갱신 (launchd, KST). ETF 별 차이는 pipeline/profile.py·prompts/ 에만 있다.
#   1) 자료 수집(보유종목·시세·펀더멘털·RSS)  2) 클로드 업황 분석(웹검색)  3) 모델·사이트 데이터 생성
#   4) GitHub 커밋·푸시  5) Vercel 정적 사이트 배포(site/)
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
DAY="$(TZ=Asia/Seoul date +%F)"
LOG_DIR="$ROOT/logs"; mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/daily_$DAY.log"
exec >>"$LOG" 2>&1
SLUG="$(basename "$ROOT")"
echo "===== $(date '+%F %T') $SLUG daily start ($DAY)"

# 같은 날 두 번 돌지 않게 (launchd 재시도·수동 실행 겹침 방지). FORCE=1 이면 무시.
LOCK="$LOG_DIR/.done_$DAY"
if [[ -f "$LOCK" && "${FORCE:-0}" != "1" ]]; then echo "already done today"; exit 0; fi

PY="$ROOT/.venv/bin/python"

step() { echo "--- $(date '+%T') $*"; }

# ① 증권사 리서치 수집(웹검색이 가장 많은 단계)은 주 2회만. 1=월 … 7=일. 사이트마다 요일을 엇갈려 둔다.
#    RESEARCH_DOW 로 덮어쓰기, FORCE_RESEARCH=1 이면 요일 무시.
RESEARCH_DOW="${RESEARCH_DOW:-6 7}"
# ③ 클로드 사용 한도로 분석이 빠지면 한도가 풀린 뒤 분석만 다시 해 재배포. 사이트끼리 겹치지 않게 몇 분씩 늦춘다.
RETRY_OFFSET_MIN="${RETRY_OFFSET_MIN:-65}"

research_today() {
  [[ "${SKIP_RESEARCH:-0}" == "1" ]] && return 1
  [[ "${FORCE_RESEARCH:-0}" == "1" ]] && return 0
  local dow; dow="$(TZ=Asia/Seoul date +%u)"
  [[ " $RESEARCH_DOW " == *" $dow "* ]]
}

# 0 = 분석 성공, 2 = 사용 한도에 막힘, 1 = 그 밖의 실패
run_analysis() {
  step "claude analysis"
  local out="$LOG_DIR/.claude_analysis_$DAY.out"
  PROMPT="$(sed "s/{{DATE}}/$DAY/g" prompts/daily_analysis.md)"
  perl -e 'alarm shift; exec @ARGV' 1800 claude -p "$PROMPT" \
    --allowedTools "WebSearch" "WebFetch" "Read" "Glob" "Grep" "Edit(/${ROOT}/data/analysis/**)" "Edit(/${ROOT}/data/industry_series.json)" "Bash(.venv/bin/python -c:*)" \
    --permission-mode dontAsk \
    --output-format text 2>&1 | tee "$out" || echo "claude 분석 실패/시간초과 — 직전 분석으로 계속"
  if "$PY" -c "import json,sys;json.load(open('data/analysis/$DAY.json'))" 2>/dev/null; then
    echo "analysis ok"
    return 0
  fi
  echo "오늘 분석 파일 없음/손상 — 이전 분석 사용"
  [[ -f "data/analysis/$DAY.json" ]] && mv "data/analysis/$DAY.json" "$LOG_DIR/bad_analysis_$DAY.json"
  grep -qiE "hit your .*limit|usage limit|limit reached|resets [0-9]" "$out" && return 2
  return 1
}

# 한도 메시지의 "resets 11am" 을 읽어 기다릴 초를 낸다(KST). 못 읽으면 1시간.
retry_wait() {
  "$PY" - "$LOG_DIR/.claude_analysis_$DAY.out" "$RETRY_OFFSET_MIN" <<'PYEOF'
import datetime as dt, re, sys
text = open(sys.argv[1], encoding="utf-8", errors="ignore").read()
off = int(sys.argv[2])
now = dt.datetime.utcnow() + dt.timedelta(hours=9)
m = re.search(r"resets\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)", text, re.I)
if m:
    hour = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "pm" else 0)
    at = now.replace(hour=hour, minute=int(m.group(2) or 0), second=0, microsecond=0)
    if at <= now:
        at += dt.timedelta(days=1)
    wait = (at - now).total_seconds() + 60 * off
else:
    wait = 3600 + 60 * off
print(int(min(max(wait, 300), 6 * 3600)))
PYEOF
}

finish() {
  # 과거 모의 성적표(백테스트): 월 1회(28일 경과 시) 재계산
  if [[ ! -f data/backtest.json || -n "$(find data/backtest.json -mtime +28 2>/dev/null)" ]]; then
    step backtest
    "$PY" -m pipeline.backtest || echo "backtest 실패(이전 결과 유지)"
  fi

  step build
  "$PY" -m pipeline.build || { echo "build 실패"; return 1; }

  step "git push"
  git add -A data/analysis data/snapshots data/research data/backtest.json data/industry_series.json data/holdings data/fundamentals data/news_raw data/forecast_log.csv site/data 2>/dev/null
  if ! git diff --cached --quiet; then
    git commit -q -m "data: $DAY 일별 갱신$1" && git push -q origin HEAD || echo "git push 실패"
  fi

  step "deploy Vercel"
  if [[ -f "$ROOT/site/.vercel/project.json" ]]; then
    (cd "$ROOT/site" && vercel deploy --prod --yes) && echo "deployed" || echo "vercel 배포 실패"
  else
    echo "Vercel 프로젝트 미연결 — site/ 에서 vercel link 필요"
  fi
}

# 맥이 막 깨어난 직후엔 DNS가 안 잡혀 수집이 1초 만에 실패한다(2026-11-30). 최대 15분 기다린다.
for i in $(seq 1 90); do
  if /usr/bin/curl -s -o /dev/null -m 8 https://query1.finance.yahoo.com/ ; then break; fi
  [[ $i == 1 ]] && echo "네트워크 대기 중…"
  sleep 10
done

step collect
"$PY" -m pipeline.collect || { echo "collect 실패"; exit 1; }

step "build (pre-analysis, 정량 상태를 클로드에게 제공)"
"$PY" -m pipeline.build || echo "pre-build 실패(계속)"

if [[ "${SKIP_CLAUDE:-0}" != "1" ]]; then
  if research_today; then
  step "claude research (증권사·전문가 전망)"
  RP="$(sed -e "s/{{DATE}}/$DAY/g" -e "s/{{MODE}}/일일 갱신/g" -e "s/{{WINDOW}}/최근 5일/g" prompts/research_outlooks.md)"
  perl -e 'alarm shift; exec @ARGV' 1200 claude -p "$RP" \
    --allowedTools "WebSearch" "WebFetch" "Read" "Glob" "Grep" "Edit(/${ROOT}/data/research/outlooks.json)" "Bash(.venv/bin/python -c:*)" \
    --permission-mode dontAsk --output-format text || echo "research 실패 — 기존 목록 유지"
  else
    echo "--- research: 오늘은 쉬는 요일(수집 요일 $RESEARCH_DOW) — 기존 목록 유지"
  fi
  run_analysis; STATUS=$?
else
  STATUS=0
fi

finish "" || exit 1

touch "$LOCK"
find "$LOG_DIR" -name '.done_*' -mtime +7 -delete 2>/dev/null
find "$LOG_DIR" -name '.claude_analysis_*.out' -mtime +7 -delete 2>/dev/null

# ③ 사용 한도로 분석만 빠졌으면: 가격·모델은 위에서 이미 배포했고, 한도가 풀린 뒤 분석만 다시 해 재배포(최대 2회).
TRIES=0
while [[ $STATUS -eq 2 && $TRIES -lt 2 && "${NO_RETRY:-0}" != "1" ]]; do
  TRIES=$((TRIES + 1))
  WAIT="$(retry_wait)"
  echo "--- $(date '+%T') 클로드 사용 한도 — ${WAIT}초 뒤 분석 재시도 ($TRIES/2)"
  sleep "$WAIT"
  if [[ "$(TZ=Asia/Seoul date +%F)" != "$DAY" ]]; then echo "날짜가 바뀌어 재시도 중단"; break; fi
  run_analysis; STATUS=$?
  if [[ $STATUS -eq 0 ]]; then finish " (한도 후 재시도)"; fi
done
echo "===== $(date '+%F %T') done"
