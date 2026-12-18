#!/usr/bin/env bash
# Three minute demo script. Run after `make up`.
set -euo pipefail
BASE=${BASE:-http://localhost:8000}

echo "1. warm up"
python3 loadgen/load.py --n 25 --concurrency 4 --injections 2

echo "2. ask one question and look at the verdict"
curl -s -X POST "$BASE/chat" -H 'content-type: application/json' \
  -d '{"question":"How many days does a refund take after I cancel?","tenant":"web","route":"policy"}' \
  | python3 -m json.tool

echo "3. simulate a provider outage"
curl -s -X POST "$BASE/admin/failure" -H 'content-type: application/json' -d '{"mode":"timeout"}'
python3 loadgen/load.py --n 8 --concurrency 2 --injections 0
curl -s -X POST "$BASE/admin/failure" -H 'content-type: application/json' -d '{"mode":"none"}'

echo "4. roll a weaker model version and watch groundedness drop"
curl -s -X POST "$BASE/admin/model-version" -H 'content-type: application/json' -d '{"version":"2.0.0-weak"}'
python3 loadgen/load.py --n 20 --concurrency 3 --injections 0

echo "open http://localhost:3000 -> PAKAD folder -> Quality and drift"
