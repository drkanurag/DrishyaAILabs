#!/usr/bin/env bash
# Run every local quality gate in one command.
#
# Usage: scripts/verify_all.sh
# Set DRISHYA_TEST_POSTGRES_URL to include the PostgreSQL test modules.
# Set SKIP_FRONTEND=1 to run only the Python gates.
set -u

cd "$(dirname "$0")/.." || exit 2
failed=0

run() {
  label="$1"
  shift
  echo
  echo "== $label"
  if "$@"; then
    echo "-- ok: $label"
  else
    echo "-- FAILED: $label"
    failed=1
  fi
}

run "ruff format" ruff format --check backend database
run "ruff check" ruff check backend database
run "tooling lint" ruff check scripts tests/unit/test_agent_skills.py
run "secret scan" bash -c 'detect-secrets scan \
  --exclude-files "[.]git/|node_modules|[.]next|[.]ipynb|[.]csv|[.]json|[.]joblib|[.]secrets[.]baseline|[.]env|[.]ruff_cache|[.]pytest_cache|^models/|^reports/|^notebooks/" \
  > /tmp/drishya_secrets.json && \
  python scripts/check_secrets.py /tmp/drishya_secrets.json .secrets.baseline'
run "agent skills" python scripts/check_agent_skills.py
run "backend tests" python -m pytest tests/test_temporal_features.py tests/unit tests/integration -q

if [ "${SKIP_FRONTEND:-0}" != "1" ]; then
  run "frontend typecheck" npm --prefix frontend run typecheck
  run "frontend lint" npm --prefix frontend run lint
  run "frontend unit tests" npm --prefix frontend test
  run "frontend build" npm --prefix frontend run build
fi

echo
if [ "$failed" -ne 0 ]; then
  echo "VERIFY_FAILED"
  exit 1
fi
echo "VERIFY_OK"
