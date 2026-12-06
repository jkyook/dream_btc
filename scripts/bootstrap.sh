#!/bin/bash
# 최초 1회: 업황 지표 시드 → 최근 90일 리포트·전문가 전망 → 백테스트 → 일별 실행(분석 포함)
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
DAY="$(TZ=Asia/Seoul date +%F)"
mkdir -p logs data/research
exec >>"logs/bootstrap_$DAY.log" 2>&1
echo "===== $(date '+%F %T') bootstrap"
if [[ ! -f data/industry_series.json ]]; then
  P="$(sed "s/{{DATE}}/$DAY/g" prompts/seed_industry.md)"
  perl -e 'alarm shift; exec @ARGV' 2400 claude -p "$P" \
    --allowedTools "WebSearch" "WebFetch" "Read" "Glob" "Grep" "Write(/${ROOT}/data/industry_series.json)" "Edit(/${ROOT}/data/industry_series.json)" "Bash(.venv/bin/python -c:*)" \
    --permission-mode dontAsk --output-format text || echo "seed_industry 실패"
fi
if [[ ! -f data/research/outlooks.json ]]; then
  RP="$(sed -e "s/{{DATE}}/$DAY/g" -e "s/{{MODE}}/초기 구축/g" -e "s/{{WINDOW}}/최근 90일/g" prompts/research_outlooks.md)"
  perl -e 'alarm shift; exec @ARGV' 2400 claude -p "$RP" \
    --allowedTools "WebSearch" "WebFetch" "Read" "Glob" "Grep" "Write(/${ROOT}/data/research/outlooks.json)" "Edit(/${ROOT}/data/research/outlooks.json)" "Bash(.venv/bin/python -c:*)" \
    --permission-mode dontAsk --output-format text || echo "research seed 실패"
fi
echo "--- backtest"; .venv/bin/python -m pipeline.backtest | tail -20
echo "--- daily"
FORCE=1 SKIP_RESEARCH=1 SKIP_DEPLOY="${SKIP_DEPLOY:-0}" bash scripts/daily.sh
echo "===== $(date '+%F %T') bootstrap done"
