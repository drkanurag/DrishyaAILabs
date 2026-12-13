#!/usr/bin/env bash
# Verify the P0 fixes against a disposable PostgreSQL 16 instance.
set -Eeuo pipefail
cd "$(dirname "$0")/.." || exit 1

NAME=drishya_v52_check
PORT=55433
URL="postgresql+psycopg://postgres:test@127.0.0.1:${PORT}/drishya"

cleanup() { docker rm -f "$NAME" >/dev/null 2>&1; }
trap cleanup EXIT

docker rm -f "$NAME" >/dev/null 2>&1
docker run -d --name "$NAME" -e POSTGRES_PASSWORD=test -e POSTGRES_DB=drishya \
  -p "${PORT}:5432" postgres:16-alpine >/dev/null || exit 1

for _ in $(seq 1 60); do
  if docker exec "$NAME" pg_isready -U postgres -d drishya >/dev/null 2>&1; then break; fi
  sleep 1
done

psql() { docker exec -i "$NAME" psql -U postgres -d drishya -v ON_ERROR_STOP=1 "$@"; }

echo "== migrate to 0003 (pre-lifecycle baseline) =="
DATABASE_URL="$URL" python -m alembic upgrade 0003_merge_histories 2>&1 | tail -3 || exit 1

echo "== simulate a legacy integer column =="
psql -c "ALTER TABLE operator_feedback ALTER COLUMN verified_outcome DROP DEFAULT;" >/dev/null
psql -c "ALTER TABLE operator_feedback ALTER COLUMN verified_outcome TYPE integer USING (verified_outcome::int);" >/dev/null
psql -c "ALTER TABLE operator_feedback ALTER COLUMN verified_outcome SET DEFAULT 0;" >/dev/null

psql <<'SQL' >/dev/null
INSERT INTO sites (site_id, name, region, timezone, environment, created_at)
VALUES ('sagd-demo-01','SAGD Demo','North','UTC','SIMULATION','2026-01-01T00:00:00+00:00');

INSERT INTO alarm_events (event_id, source_event_id, site_id, asset_id, console_id,
  tag_name, alarm_type, state, priority, message, occurred_at, received_at,
  provenance, raw_payload, acknowledged_by, acknowledged_at)
VALUES
 ('e1','s1','sagd-demo-01','P-204','CONSOLE-EVAP','PI-204A','Pressure','ACTIVE','HIGH','a','2026-01-01T10:00:00+00:00','2026-01-01T10:00:05+00:00','SIMULATION','{}',NULL,NULL),
 ('e2','s2','sagd-demo-01','P-204','CONSOLE-EVAP','PI-204A','Pressure','ACTIVE','HIGH','repeat','2026-01-01T10:02:00+00:00','2026-01-01T10:02:05+00:00','SIMULATION','{}','engineer','2026-01-01T10:03:00+00:00'),
 ('e3','s3','sagd-demo-01','P-204','CONSOLE-EVAP','PI-204A','Pressure','CLEARED','HIGH','clear','2026-01-01T10:05:00+00:00','2026-01-01T10:05:05+00:00','SIMULATION','{}',NULL,NULL),
 ('e4','s4','sagd-demo-01','P-204','CONSOLE-EVAP','PI-204A','Pressure','ACTIVE','HIGH','b','2026-01-01T10:10:00+00:00','2026-01-01T10:10:05+00:00','SIMULATION','{}',NULL,NULL),
 ('e5','s5','sagd-demo-01','P-204','CONSOLE-EVAP','PI-204A','Pressure','CLEARED','HIGH','late clear of A','2026-01-01T10:05:00+00:00','2026-01-01T10:15:05+00:00','SIMULATION','{}',NULL,NULL);

INSERT INTO operator_feedback (feedback_id, site_id, target_type, target_id,
  feedback_category, notes, verified_outcome, submitted_by, created_at)
VALUES ('f1','sagd-demo-01','PREDICTION','p1','PREDICTION_CORRECT',NULL,1,'engineer','2026-01-01T11:00:00+00:00');
SQL

echo "== reproduce the drift failure on the integer column =="
if psql -c "SELECT COUNT(*) FROM operator_feedback WHERE site_id='sagd-demo-01' AND target_type='PREDICTION' AND verified_outcome;" >/tmp/drift_repro.txt 2>&1; then
  echo "UNEXPECTED: the drift query succeeded on the integer column"
  exit 1
fi
grep -m1 "argument of AND must be type boolean" /tmp/drift_repro.txt   || { cat /tmp/drift_repro.txt; exit 1; }
echo "reproduced: AND verified_outcome is rejected on the integer column"

echo "== upgrade to head (0004 buggy backfill, 0005 conversion, 0006 repair) =="
DATABASE_URL="$URL" python -m alembic upgrade head 2>&1 | tail -6 || exit 1

echo "== column type =="
psql -t -c "SELECT data_type FROM information_schema.columns WHERE table_name='operator_feedback' AND column_name='verified_outcome';"

echo "== drift query after conversion =="
psql -t -c "SELECT COUNT(*) FROM operator_feedback WHERE site_id='sagd-demo-01' AND target_type='PREDICTION' AND verified_outcome IS TRUE;"

echo "== lifecycle projection =="
psql -c "SELECT instance_id IS NOT NULL AS has_id, canonical_alarm_id, activated_at, cleared_at, acknowledged_by FROM alarm_instances ORDER BY activated_at;"
psql -t -c "SELECT 'open_duplicates=' || COUNT(*) FROM (SELECT site_id, canonical_alarm_id FROM alarm_instances WHERE cleared_at IS NULL GROUP BY 1,2 HAVING COUNT(*)>1) d;"
psql -t -c "SELECT 'memberships=' || COUNT(*) FROM alarm_instance_events;"

echo "== delayed clearance must not close the newer activation =="
psql -t -c "SELECT 'open_activation_started_at=' || activated_at FROM alarm_instances WHERE cleared_at IS NULL;"
