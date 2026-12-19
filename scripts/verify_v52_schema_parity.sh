#!/usr/bin/env bash
# Compare the alarm lifecycle schema of two PostgreSQL installs:
#   1. fresh: empty database upgraded to head;
#   2. legacy: database upgraded to 0003, then given the text-timestamp
#      alarm_instances table that revision 0004 creates, then upgraded to head.
set -euo pipefail
cd "$(dirname "$0")/.."

NAME="drishya_v52_parity_$$_$(date +%s)"
PORT="${DRISHYA_TEST_PG_PORT:-55435}"
BASE="postgresql+psycopg://postgres:test@127.0.0.1:${PORT}" # pragma: allowlist secret
TMPDIR_RUN="$(mktemp -d)"

cleanup() {
  rm -rf "$TMPDIR_RUN"
  docker rm -f "$NAME" >/dev/null 2>&1 || true
}
trap cleanup EXIT

docker run -d --name "$NAME" -e POSTGRES_PASSWORD=test -e POSTGRES_DB=postgres \
  -p "${PORT}:5432" postgres:16-alpine >/dev/null
for _ in $(seq 1 60); do
  docker exec "$NAME" pg_isready -U postgres >/dev/null 2>&1 && break
  sleep 1
done
psql() { docker exec -i "$NAME" psql -U postgres -v ON_ERROR_STOP=1 "$@"; }

psql -c "CREATE DATABASE fresh;" >/dev/null
psql -c "CREATE DATABASE legacy;" >/dev/null

echo "== fresh install to head =="
DATABASE_URL="${BASE}/fresh" python -m alembic upgrade head 2>&1 | tail -2 || exit 1

echo "== legacy install to 0003 =="
DATABASE_URL="${BASE}/legacy" python -m alembic upgrade 0003_merge_histories 2>&1 | tail -2 || exit 1
psql -d legacy <<'SQL' >/dev/null
DROP TABLE IF EXISTS alarm_instance_events;
DROP TABLE IF EXISTS alarm_instances;
CREATE TABLE alarm_instances (
    instance_id TEXT PRIMARY KEY,
    canonical_alarm_id TEXT NOT NULL,
    site_id TEXT NOT NULL REFERENCES sites(site_id),
    asset_id TEXT,
    console_id TEXT,
    tag_name TEXT NOT NULL,
    alarm_type TEXT,
    activation_event_id TEXT NOT NULL UNIQUE REFERENCES alarm_events(event_id),
    clearance_event_id TEXT REFERENCES alarm_events(event_id),
    activated_at TEXT NOT NULL,
    cleared_at TEXT,
    acknowledged_at TEXT,
    acknowledged_by TEXT
);
CREATE INDEX ix_alarm_instances_open
    ON alarm_instances (site_id, canonical_alarm_id, cleared_at);
SQL

echo "== legacy install to head (0004 text -> 0007 timestamptz) =="
DATABASE_URL="${BASE}/legacy" python -m alembic upgrade head 2>&1 | tail -6 || exit 1

schema() {
  psql -d "$1" -At <<'SQL'
SELECT 'col ' || table_name || '.' || column_name || ' ' || data_type ||
       ' null=' || is_nullable
FROM information_schema.columns
WHERE table_name IN ('alarm_instances', 'alarm_instance_events')
UNION ALL
SELECT 'con ' || conname FROM pg_constraint
WHERE conrelid IN ('alarm_instances'::regclass, 'alarm_instance_events'::regclass)
UNION ALL
SELECT 'idx ' || indexname FROM pg_indexes
WHERE tablename IN ('alarm_instances', 'alarm_instance_events')
ORDER BY 1;
SQL
}

schema fresh > "${TMPDIR_RUN}/schema_fresh.txt"
schema legacy > "${TMPDIR_RUN}/schema_legacy.txt"
test -s "${TMPDIR_RUN}/schema_fresh.txt"
test -s "${TMPDIR_RUN}/schema_legacy.txt"

echo "== schema diff (empty means identical) =="
if diff -u "${TMPDIR_RUN}/schema_fresh.txt" "${TMPDIR_RUN}/schema_legacy.txt"; then
  echo "PARITY_OK: fresh and upgraded lifecycle schemas are identical"
else
  echo "PARITY_FAIL"
  exit 1
fi
