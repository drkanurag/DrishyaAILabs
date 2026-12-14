#!/usr/bin/env bash
# Synthetic recovery drill. Never consumes a connection string or a real backup.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
if (( $# != 0 )); then
  echo "This drill accepts no external database or backup arguments" >&2
  exit 2
fi
# Ignore inherited libpq service, host, credential and option configuration.
for name in ${!PG@}; do
  case "$name" in PGBIN) ;; *) unset "$name" ;; esac
done
export PATH="${PGBIN:-$(pg_config --bindir)}:$PATH"
root="$(mktemp -d /tmp/dr-restore.XXXXXXXX)"
export PGPASSWORD="$(openssl rand -hex 32)"
printf '%s\n' "$PGPASSWORD" >"$root/pg-pass"
phase="initializing disposable PostgreSQL clusters"
cleanup() {
  local status=$?
  trap - EXIT
  if (( status != 0 )); then echo "Recovery drill failed while $phase" >&2; fi
  for instance in source target; do
    if [[ -s "$root/$instance/postmaster.pid" ]]; then
      pg_ctl -D "$root/$instance" -m fast -w stop >/dev/null || status=1
    fi
  done
  rm -rf -- "$root"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
allocate_port() {
  python -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'
}
start_cluster() {
  local instance=$1 port=$2
  initdb -D "$root/$instance" --username=drill_owner --auth-local=reject \
    --auth-host=scram-sha-256 --pwfile="$root/pg-pass" --no-locale -E UTF8 >/dev/null
  pg_ctl -D "$root/$instance" -l "$root/$instance.log" \
    -o "-h 127.0.0.1 -p $port -c unix_socket_directories=" -w start \
    >/dev/null || { cat "$root/$instance.log" >&2; return 1; }
  psql -X -h 127.0.0.1 -p "$port" -U drill_owner -d postgres -v ON_ERROR_STOP=1 \
    -qc 'CREATE DATABASE drishya_drill'
}
db() {
  local port=$1
  shift
  psql -X -h 127.0.0.1 -p "$port" -U drill_owner -d drishya_drill -v ON_ERROR_STOP=1 "$@"
}
crypt() {
  # Fernet is authenticated encryption. Bound the synthetic fixture; this is
  # not a streaming or production-size backup utility.
  "${DRILL_CRYPTO_PYTHON:-python}" -c '
import pathlib
import sys
from cryptography.fernet import Fernet, InvalidToken

operation, path = sys.argv[1:]
if operation == "key":
    pathlib.Path(path).write_bytes(Fernet.generate_key())
    raise SystemExit
cipher = Fernet(pathlib.Path(path).read_bytes())
limit = 16 * 1024 * 1024
data = sys.stdin.buffer.read(limit + 1)
if len(data) > limit:
    raise SystemExit("Synthetic backup exceeds the drill size limit")
try:
    result = cipher.encrypt(data) if operation == "encrypt" else cipher.decrypt(data)
except InvalidToken:
    raise SystemExit("Backup ciphertext failed authentication")
sys.stdout.buffer.write(result)
' "$@"
}
source_port="$(allocate_port)"
start_cluster source "$source_port"
target_port="$(allocate_port)"
start_cluster target "$target_port"
phase="applying real application migrations"
# The real app migrations create the schema, policies, and audit protections.
# The Python process receives only the disposable database configuration.
env -i PATH="$PATH" HOME="$root" PYTHONPATH="$PWD" \
  PGPASSWORD="$PGPASSWORD" \
  DATABASE_URL="postgresql+psycopg://drill_owner@127.0.0.1:$source_port/drishya_drill" \
  DRISHYA_ENV=SIMULATION \
  python -m alembic upgrade head
phase="seeding fixture rows"
db "$source_port" -q <<'SQL'
INSERT INTO sites(site_id,name,created_at) VALUES
  ('drill-a','Fixture A',clock_timestamp()::text),
  ('drill-b','Fixture B',clock_timestamp()::text);
INSERT INTO audit_logs(audit_id,site_id,actor,role_name,action,resource_type,created_at)
  VALUES ('drill-log-a','drill-a','fixture','admin','DRILL','backup',clock_timestamp()::text),
         ('drill-log-b','drill-b','fixture','admin','DRILL','backup',clock_timestamp()::text);
INSERT INTO alarm_events(event_id,source_event_id,site_id,tag_name,alarm_type,state,
                         priority,occurred_at,received_at,provenance,raw_payload)
VALUES ('drill-event-a','fixture-a','drill-a','PRESSURE','Pressure','ACTIVE',
        'HIGH',clock_timestamp()::text,clock_timestamp()::text,'TEST','{}'),
       ('drill-event-b','fixture-b','drill-b','PRESSURE','Pressure','ACTIVE',
        'HIGH',clock_timestamp()::text,clock_timestamp()::text,'TEST','{}');
CREATE TABLE recovery_drill(marker integer PRIMARY KEY, recorded_at timestamptz NOT NULL);
INSERT INTO recovery_drill VALUES (1, clock_timestamp());
SQL
phase="encrypting synthetic backup"
# Keep dumped ownership/grants and RLS policies. Cluster-wide roles are managed
# independently of pg_dump; recreate the two known NOLOGIN groups in the target.
db "$target_port" -qc 'CREATE ROLE drishya_app NOLOGIN; CREATE ROLE drishya_readonly NOLOGIN'
crypt key "$root/pass"
crypt key "$root/wrong"
artifact="$root/backup.pgdump.fernet"
# Dump directly to encryption so the drill never writes a plaintext dump.
pg_dump -h 127.0.0.1 -p "$source_port" -U drill_owner -d drishya_drill --format=custom |
  crypt encrypt "$root/pass" >"$artifact"
phase="checking encrypted artifact"
# Represent the outage by a committed fixture write after the backup snapshot.
db "$source_port" -qc 'INSERT INTO recovery_drill VALUES (2, clock_timestamp())'
snapshot="$(db "$source_port" -Atc 'SELECT extract(epoch FROM recorded_at) FROM recovery_drill WHERE marker=1')"
outage="$(db "$source_port" -Atc 'SELECT extract(epoch FROM recorded_at) FROM recovery_drill WHERE marker=2')"
if pg_restore --list "$artifact" >/dev/null 2>&1; then
  echo "Encrypted artifact was readable without decryption" >&2
  exit 1
fi
if crypt decrypt "$root/wrong" <"$artifact" >/dev/null 2>&1; then
  echo "Wrong key unexpectedly decrypted backup" >&2
  exit 1
fi
head -c -16 "$artifact" >"$root/truncated.fernet"
if crypt decrypt "$root/pass" <"$root/truncated.fernet" >/dev/null 2>&1; then
  echo "Truncated ciphertext unexpectedly passed authentication" >&2
  exit 1
fi
phase="authenticating and restoring backup"
start_ns="$(python -c 'import time; print(time.monotonic_ns())')"
# Read through the whole encrypted message to authenticate it before applying
# any SQL. The artifact is private and never leaves this temporary directory.
crypt decrypt "$root/pass" <"$artifact" >/dev/null
crypt decrypt "$root/pass" <"$artifact" |
  pg_restore -h 127.0.0.1 -p "$target_port" -U drill_owner -d drishya_drill \
    --single-transaction --exit-on-error
phase="checking restored schema revision"
expected_revision="$(db "$source_port" -Atc 'TABLE alembic_version')"
[[ "$(db "$target_port" -Atc 'TABLE alembic_version')" == "$expected_revision" ]]
phase="checking restored fixture sites"
[[ "$(db "$target_port" -Atc "SELECT string_agg(site_id, chr(44) ORDER BY site_id) FROM sites WHERE site_id IN ('drill-a','drill-b')")" == "drill-a,drill-b" ]]
phase="checking restored alarm events"
[[ "$(db "$target_port" -Atc "SELECT string_agg(event_id, chr(44) ORDER BY event_id) FROM alarm_events WHERE event_id IN ('drill-event-a','drill-event-b')")" == "drill-event-a,drill-event-b" ]]
phase="checking restored audit records"
[[ "$(db "$target_port" -Atc "SELECT string_agg(audit_id, chr(44) ORDER BY audit_id) FROM audit_logs WHERE audit_id IN ('drill-log-a','drill-log-b')")" == "drill-log-a,drill-log-b" ]]
[[ "$(db "$target_port" -Atc 'SELECT max(marker) FROM recovery_drill')" == "1" ]]
phase="checking restored site isolation"
visible="$(db "$target_port" -qAt <<'SQL'
BEGIN;
SET LOCAL ROLE drishya_app;
SET LOCAL drishya.site_id = 'drill-a';
SELECT string_agg(event_id, chr(44) ORDER BY event_id) FROM alarm_events;
ROLLBACK;
SQL
)"
[[ "$visible" == "drill-event-a" ]]
phase="checking restored audit immutability"
if db "$target_port" -qc "UPDATE audit_logs SET action='TAMPER' WHERE audit_id='drill-log-a'" \
  >"$root/audit.log" 2>&1; then
  echo "Restored audit table unexpectedly allowed alteration" >&2
  exit 1
fi
grep -Eq 'append[- ]only' "$root/audit.log"
end_ns="$(python -c 'import time; print(time.monotonic_ns())')"
awk -v snapshot="$snapshot" -v outage="$outage" -v start="$start_ns" -v end="$end_ns" \
  'BEGIN { printf "Synthetic PostgreSQL recovery drill PASS (no production guarantee)\nMeasured fixture RPO: %.3f s (one committed marker absent)\nMeasured database restore and validation RTO: %.3f s (pre-provisioned target)\n", outage - snapshot, (end - start) / 1000000000 }'
