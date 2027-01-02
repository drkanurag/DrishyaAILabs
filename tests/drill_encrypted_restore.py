"""SYNTHETIC_ONLY encrypted backup-and-restore verification drill on isolated PostgreSQL 16.

Seeds fixed identifiers for two sites, an active historical dataset pointer,
an alarm activation + event membership, and performs a real acknowledgement
through FastAPI ``POST /api/v1/alarms/{event_id}/acknowledge`` so an immutable
``ACKNOWLEDGE_ALARM`` audit record exists.

Encrypts ``pg_dump`` with AES-256-GCM, verifies SHA-256 checksum, decrypts in
a restricted temporary directory, restores into a fresh disposable PostgreSQL
database, compares ACTUAL restored rows against pre-backup snapshots, verifies
restricted runtime role isolation (authorized site / missing / wrong site),
and cleans up decrypted artifacts and disposable state on exit.

Never accesses production and NEVER claims synthetic timings as production RTO/RPO.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import create_engine, text


def run_drill(container: str, owner_user: str, owner_pass: str, port: int) -> dict:
    src_db = "drishya_drill_src"
    rst_db = "drishya_drill_rst"
    app_user = "drishya_app"
    app_pass = secrets.token_urlsafe(20)
    demo_pass = secrets.token_urlsafe(20)
    src_url = (
        f"postgresql+psycopg://{owner_user}:{owner_pass}@127.0.0.1:{port}/{src_db}"
    )
    rst_url = (
        f"postgresql+psycopg://{owner_user}:{owner_pass}@127.0.0.1:{port}/{rst_db}"
    )
    app_rst_url = (
        f"postgresql+psycopg://{app_user}:{app_pass}@127.0.0.1:{port}/{rst_db}"
    )

    os.environ.update(
        DATABASE_URL=src_url,
        MIGRATION_DATABASE_URL=src_url,
        DRISHYA_APP_DB_USER=app_user,
        DRISHYA_APP_DB_PASSWORD=app_pass,
        DRISHYA_ENV="SIMULATION",
        DRISHYA_SEED_DEMO="1",
        DRISHYA_DEMO_PASSWORD=demo_pass,
        AUTH_SECRET=secrets.token_urlsafe(32),
        REDIS_URL="",
    )

    from fastapi.testclient import TestClient

    from backend.app.main import app
    from backend.core.database import database_engine

    # Fixed fixture identifiers
    site_a = "drill-site-a"
    site_b = "drill-site-b"
    rev_id = "drill-rev-001"
    event_a = "drill-evt-a-001"
    event_b = "drill-evt-b-001"
    inst_a = "drill-inst-a-001"
    inst_b = "drill-inst-b-001"
    fixed_ts = "2026-06-15T10:00:00+00:00"

    with TestClient(app) as client:
        # Seed two isolated sites, historical pointer, alarm activations & memberships
        eng = create_engine(src_url)
        with eng.begin() as c:
            c.execute(
                text(
                    "INSERT INTO sites (site_id, name, environment, created_at) "
                    "VALUES (:a, 'Drill A', 'SIMULATION', :ts), (:b, 'Drill B', 'SIMULATION', :ts) "
                    "ON CONFLICT DO NOTHING"
                ),
                {"a": site_a, "b": site_b, "ts": fixed_ts},
            )
            c.execute(
                text(
                    "INSERT INTO memberships (user_id, site_id, role_name) "
                    "SELECT user_id, :a, 'admin' FROM users WHERE username='admin' "
                    "ON CONFLICT DO NOTHING"
                ),
                {"a": site_a},
            )
            # Active historical revision pointer on site_a
            c.execute(
                text(
                    "INSERT INTO dataset_revisions "
                    "(import_id, site_id, dataset_name, dataset_version, revision_version, "
                    " source_filename, file_sha256, parser_version, status, source_rows, "
                    " imported_rows, rejected_rows, duplicate_rows, source_metadata, "
                    " quality_report, imported_by, created_at) "
                    "VALUES (:rev, :s, 'sagd', 'v1', 'v1', 'drill.xlsx', 'drillsha', 'v2', "
                    " 'COMPLETED', 1, 1, 0, 0, '{}', '{}', 'admin', :ts)"
                ),
                {"rev": rev_id, "s": site_a, "ts": fixed_ts},
            )
            c.execute(
                text(
                    "INSERT INTO dataset_active (site_id, active_import_id) "
                    "VALUES (:s, :rev) ON CONFLICT(site_id) DO UPDATE SET active_import_id=excluded.active_import_id"
                ),
                {"s": site_a, "rev": rev_id},
            )
            for s_id, e_id, i_id, tag in (
                (site_a, event_a, inst_a, "DRILL-TAG-A"),
                (site_b, event_b, inst_b, "DRILL-TAG-B"),
            ):
                canonical = json.dumps(
                    [s_id, None, "C1", tag, "Pressure"], separators=(",", ":")
                )
                c.execute(
                    text(
                        "INSERT INTO alarm_events "
                        "(event_id, source_event_id, site_id, console_id, tag_name, alarm_type, "
                        " state, priority, message, occurred_at, received_at, provenance) "
                        "VALUES (:eid, :src, :sid, 'C1', :tag, 'Pressure', 'ACTIVE', 'CRITICAL', "
                        " 'drill msg', :ts, :ts, 'SIMULATION')"
                    ),
                    {
                        "eid": e_id,
                        "src": f"src-{e_id}",
                        "sid": s_id,
                        "tag": tag,
                        "ts": fixed_ts,
                    },
                )
                c.execute(
                    text(
                        "INSERT INTO alarm_instances "
                        "(instance_id, site_id, canonical_alarm_id, console_id, tag_name, alarm_type, "
                        " activation_event_id, activated_at, effective_priority) "
                        "VALUES (:iid, :sid, :cid, 'C1', :tag, 'Pressure', :eid, :ts, 'CRITICAL')"
                    ),
                    {
                        "iid": i_id,
                        "sid": s_id,
                        "cid": canonical,
                        "tag": tag,
                        "eid": e_id,
                        "ts": fixed_ts,
                    },
                )
                c.execute(
                    text(
                        "INSERT INTO alarm_instance_events (site_id, event_id, instance_id) "
                        "VALUES (:sid, :eid, :iid)"
                    ),
                    {"sid": s_id, "eid": e_id, "iid": i_id},
                )
        eng.dispose()

        # Perform a REAL acknowledgement through the application HTTP route so an
        # immutable ACKNOWLEDGE_ALARM audit entry is written.
        client.get("/api/v1/auth/csrf").raise_for_status()
        client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": demo_pass},
            headers={"X-CSRF-Token": client.cookies["drishya_csrf"]},
        ).raise_for_status()
        ack_resp = client.post(
            f"/api/v1/alarms/{event_a}/acknowledge?site_id={site_a}",
            headers={"X-CSRF-Token": client.cookies["drishya_csrf"]},
        )
        ack_resp.raise_for_status()
        ack_body = ack_resp.json()

    # Capture exact expected rows BEFORE backup
    eng = create_engine(src_url)
    with eng.begin() as c:
        expected_migration = c.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar()
        expected_pointer = c.execute(
            text("SELECT active_import_id FROM dataset_active WHERE site_id=:s"),
            {"s": site_a},
        ).scalar()
        expected_inst = dict(
            c.execute(
                text(
                    "SELECT instance_id, site_id, activation_event_id, acknowledged_by, acknowledged_at "
                    "FROM alarm_instances WHERE instance_id=:i"
                ),
                {"i": inst_a},
            )
            .mappings()
            .one()
        )
        expected_mem = dict(
            c.execute(
                text(
                    "SELECT site_id, event_id, instance_id FROM alarm_instance_events WHERE event_id=:e"
                ),
                {"e": event_a},
            )
            .mappings()
            .one()
        )
        expected_audit = dict(
            c.execute(
                text(
                    "SELECT action, actor, resource_type, resource_id "
                    "FROM audit_logs WHERE action='ACKNOWLEDGE_ALARM' AND resource_id=:i "
                    "ORDER BY created_at DESC LIMIT 1"
                ),
                {"i": inst_a},
            )
            .mappings()
            .one()
        )
        audit_total = c.execute(text("SELECT COUNT(*) FROM audit_logs")).scalar()
    eng.dispose()
    assert audit_total and audit_total > 0, (
        "Audit table must not be empty before backup."
    )
    snapshot_utc = datetime.now(timezone.utc).isoformat()

    # Dump -> AES-256-GCM encrypt -> SHA-256 checksum -> decrypt in temp dir -> restore -> validate
    with tempfile.TemporaryDirectory(prefix="drishya-enc-drill-") as tmp:
        enc_path = Path(tmp) / "backup.sql.enc"
        key_bytes = os.urandom(32)
        nonce = os.urandom(12)
        dump_bytes = subprocess.check_output(
            ["docker", "exec", container, "pg_dump", "-U", owner_user, src_db]
        )
        ciphertext = AESGCM(key_bytes).encrypt(nonce, dump_bytes, None)
        enc_path.write_bytes(nonce + ciphertext)
        sha256_expected = hashlib.sha256(enc_path.read_bytes()).hexdigest()

        # Timed decrypt + checksum + restore
        t_restore = time.perf_counter()
        raw = enc_path.read_bytes()
        assert hashlib.sha256(raw).hexdigest() == sha256_expected, (
            "Encrypted artifact checksum mismatch."
        )
        decrypted = AESGCM(key_bytes).decrypt(raw[:12], raw[12:], None)
        subprocess.run(
            [
                "docker",
                "exec",
                "-i",
                container,
                "psql",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                owner_user,
                rst_db,
            ],
            input=decrypted,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        restore_ms = (time.perf_counter() - t_restore) * 1000
        del decrypted

        # Timed validation (exact row comparisons + restricted runtime role isolation)
        t_validate = time.perf_counter()
        eng_r = create_engine(rst_url)
        with eng_r.begin() as c:
            rst_migration = c.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar()
            rst_pointer = c.execute(
                text("SELECT active_import_id FROM dataset_active WHERE site_id=:s"),
                {"s": site_a},
            ).scalar()
            rst_inst = dict(
                c.execute(
                    text(
                        "SELECT instance_id, site_id, activation_event_id, acknowledged_by, acknowledged_at "
                        "FROM alarm_instances WHERE instance_id=:i"
                    ),
                    {"i": inst_a},
                )
                .mappings()
                .one()
            )
            rst_mem = dict(
                c.execute(
                    text(
                        "SELECT site_id, event_id, instance_id FROM alarm_instance_events WHERE event_id=:e"
                    ),
                    {"e": event_a},
                )
                .mappings()
                .one()
            )
            rst_audit = dict(
                c.execute(
                    text(
                        "SELECT action, actor, resource_type, resource_id "
                        "FROM audit_logs WHERE action='ACKNOWLEDGE_ALARM' AND resource_id=:i "
                        "ORDER BY created_at DESC LIMIT 1"
                    ),
                    {"i": inst_a},
                )
                .mappings()
                .one()
            )
            rst_audit_total = c.execute(
                text("SELECT COUNT(*) FROM audit_logs")
            ).scalar()
            rls_forced = c.execute(
                text(
                    "SELECT COUNT(*) FROM pg_class "
                    "WHERE relname IN ('alarm_events','alarm_instances','alarm_instance_events','alarm_tags','dataset_revisions','historical_alarm_observations','audit_logs') "
                    "AND relforcerowsecurity"
                )
            ).scalar()
        eng_r.dispose()

        assert rst_migration == expected_migration
        assert rst_pointer == expected_pointer == rev_id
        assert rst_inst == expected_inst
        assert rst_inst["acknowledged_by"] == "admin"
        assert rst_inst["acknowledged_at"] is not None
        assert rst_mem == expected_mem
        assert rst_audit == expected_audit
        assert rst_audit_total >= 1

        # Restricted runtime role isolation checks: missing context, authorized site_a, wrong site_b
        eng_app = create_engine(app_rst_url)
        with eng_app.begin() as c:
            missing_ctx_rows = c.execute(
                text("SELECT COUNT(*) FROM alarm_events WHERE event_id=:e"),
                {"e": event_a},
            ).scalar()
        with eng_app.begin() as c:
            c.execute(text("SELECT set_config('app.site_id', :s, true)"), {"s": site_a})
            auth_a_rows = c.execute(
                text("SELECT COUNT(*) FROM alarm_events WHERE event_id=:e"),
                {"e": event_a},
            ).scalar()
            cross_b_rows = c.execute(
                text("SELECT COUNT(*) FROM alarm_events WHERE event_id=:e"),
                {"e": event_b},
            ).scalar()
        eng_app.dispose()
        assert missing_ctx_rows == 0
        assert auth_a_rows == 1
        assert cross_b_rows == 0
        validate_ms = (time.perf_counter() - t_validate) * 1000

    database_engine(src_url).dispose()
    return {
        "classification": "SYNTHETIC_ONLY (does not measure production RPO/RTO)",
        "snapshot_utc": snapshot_utc,
        "enc_sha256_prefix": sha256_expected[:12],
        "alembic_revision": rst_migration,
        "active_revision_pointer": rst_pointer,
        "ack_event_id": event_a,
        "ack_instance_id": inst_a,
        "ack_actor": ack_body["acknowledged_by"],
        "ack_timestamp_matched": rst_inst["acknowledged_at"]
        == expected_inst["acknowledged_at"],
        "audit_rows_total": int(rst_audit_total),
        "audit_entry_matched": rst_audit == expected_audit,
        "rls_forced_tables": f"{rls_forced}/7",
        "restricted_role_missing_ctx_rows": int(missing_ctx_rows),
        "restricted_role_authorized_site_rows": int(auth_a_rows),
        "restricted_role_cross_site_rows": int(cross_b_rows),
        "restore_ms": round(restore_ms, 2),
        "validate_ms": round(validate_ms, 2),
    }


def main() -> int:
    container = os.environ.get("DRISHYA_DRILL_CONTAINER", "drishya-ack-drill")
    owner = os.environ.get("DRISHYA_DRILL_OWNER", "drishya")
    owner_pass = os.environ.get("DRISHYA_DRILL_PASS", "drillpass")
    port = int(os.environ.get("DRISHYA_DRILL_PORT", "55435"))
    res = run_drill(container, owner, owner_pass, port)
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
