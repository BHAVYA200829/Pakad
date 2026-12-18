#!/usr/bin/env bash
# Measures how fast a quality regression is caught. Run after `make up`.
set -euo pipefail
BASE=${BASE:-http://localhost:8000}
GRAFANA=${GRAFANA:-http://localhost:3000}

echo "1/4  baseline: 200 questions from the fixed seed set"
python3 loadgen/load.py --n 200 --concurrency 4 --injections 0

echo "2/4  baseline groundedness"
curl -s "$BASE/metrics" | grep -E '^llm_groundedness_score_(sum|count)' | head -2

echo "3/4  rolling a deliberately weaker version"
START=$(date +%s)
curl -s -X POST "$BASE/admin/model-version" \
  -H 'content-type: application/json' -d '{"version":"2.0.0-weak"}'
echo
python3 loadgen/load.py --n 40 --concurrency 3 --injections 0

echo "4/4  waiting for the regression alert, up to 15 minutes"
for _ in $(seq 1 90); do
  FIRED=$(curl -s "$GRAFANA/api/alertmanager/grafana/api/v2/alerts" \
    | python3 -c "import sys,json;print(sum(1 for a in json.load(sys.stdin) if 'regression' in a.get('labels',{}).get('alertname','').lower()))" 2>/dev/null || echo 0)
  if [ "$FIRED" != "0" ]; then
    echo "regression alert fired after $(( $(date +%s) - START )) seconds"
    exit 0
  fi
  sleep 10
done
echo "no alert within 15 minutes, check the Quality dashboard"
