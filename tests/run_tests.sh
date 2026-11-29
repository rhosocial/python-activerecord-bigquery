#!/usr/bin/env bash
# Run the whole backend suite in one process against one BigQuery emulator.
#
# The shared suite owns its environment: each topic conftest drops and
# recreates its own tables before every test, so no sharding, no per-file
# database and no per-file emulator restart is needed. One emulator for the
# whole run is both faster and closer to how the other backends run the suite.
set -euo pipefail

COVERAGE="${COVERAGE:-0}"
PORT="${BIGQUERY_EMULATOR_PORT:-9050}"
CONTAINER="${BIGQUERY_EMULATOR_CONTAINER:-bq-emulator-local}"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if ! docker ps --format '{{.Names}}' | grep -qx "$CONTAINER"; then
  docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
  docker run -d --name "$CONTAINER" \
    -p "$PORT:9050" -p "$((PORT + 10)):9060" \
    ghcr.io/goccy/bigquery-emulator:latest \
    --project=test --dataset=test_dataset >/dev/null
fi

# Readiness: any HTTP response means the server is accepting requests.
for _ in $(seq 1 60); do
  code="$(curl -s -o /dev/null -w '%{http_code}' "http://localhost:$PORT/" || true)"
  if [ -n "$code" ] && [ "$code" != "000" ]; then
    break
  fi
  sleep 1
done

export PYTHONPATH="${PYTHONPATH:-tests}"
export BIGQUERY_SCENARIOS_CONFIG_PATH="${BIGQUERY_SCENARIOS_CONFIG_PATH:-tests/config/bigquery_scenarios.yaml}"
export BIGQUERY_ACTIVE_SCENARIOS="${BIGQUERY_ACTIVE_SCENARIOS:-bigquery_emulator}"

RULES_DIR="tests/rhosocial/activerecord_bigquery_test/feature/rules"
if [ "$COVERAGE" = "1" ]; then
  python -m pytest tests/ -q -p no:warnings -o asyncio_mode=auto \
    --ignore="$RULES_DIR" \
    --cov=rhosocial.activerecord.backend.impl.bigquery --cov-branch --cov-report=xml
else
  python -m pytest tests/ -q -p no:warnings -o asyncio_mode=auto --ignore="$RULES_DIR"
fi
