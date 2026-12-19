"""Regression test for Finding 06: expired final-attempt import jobs are marked FAILED."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from backend.app.config import settings
from backend.core.database import get_conn, init_database
from backend.services.dataset_jobs import MAX_ATTEMPTS, process_next


def _setup(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{tmp_path / 'jobs.db'}")
    monkeypatch.setattr(settings, "ENVIRONMENT", "TEST")
    monkeypatch.setattr(settings, "SEED", False)
    init_database()
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as db:
        db.execute(
            "INSERT INTO sites(site_id,name,region,timezone,environment,created_at) VALUES ('s1','Site 1','AB','UTC','SIMULATION',:p0)",
            (now,),
        )
        db.execute(
            "INSERT INTO users(user_id,username,full_name,role_name,password_hash,is_active,failures,locked_until,token_version,created_at) VALUES ('u1','admin','Admin','admin','$argon2id$stub',1,0,0,1,:p0)",
            (now,),
        )


def test_expired_final_attempt_is_marked_failed_and_live_lease_preserved(
    tmp_path: Path, monkeypatch
) -> None:
    _setup(tmp_path, monkeypatch)
    now_ts = int(datetime.now(timezone.utc).timestamp())
    now_iso = datetime.now(timezone.utc).isoformat()

    with get_conn(site_id="s1") as db:
        # Expired job at MAX_ATTEMPTS (crashed dead worker)
        db.execute(
            """INSERT INTO dataset_import_jobs
               (job_id, site_id, user_id, mode, version, replace_existing,
                expected_active_revision, payload, status, attempts, progress,
                available_at, lease_until, claim, result, last_error, error_history,
                created_at, updated_at)
               VALUES ('job-expired','s1','u1','dry_run','v1',0,NULL,:p0,'RUNNING',:p1,25,
                       :p2,:p3,'dead-worker:1',NULL,NULL,'[]',:p4,:p4)""",
            (b"xlsx", MAX_ATTEMPTS, now_ts - 600, now_ts - 10, now_iso),
        )
        # Live job at MAX_ATTEMPTS (active worker — must NOT be touched)
        db.execute(
            """INSERT INTO dataset_import_jobs
               (job_id, site_id, user_id, mode, version, replace_existing,
                expected_active_revision, payload, status, attempts, progress,
                available_at, lease_until, claim, result, last_error, error_history,
                created_at, updated_at)
               VALUES ('job-live','s1','u1','dry_run','v1',0,NULL,:p0,'RUNNING',:p1,50,
                       :p2,:p3,'live-worker:1',NULL,NULL,'[]',:p4,:p4)""",
            (b"xlsx", MAX_ATTEMPTS, now_ts - 60, now_ts + 300, now_iso),
        )

    assert process_next("s1", "sweeper-1") is False
    # Calling a second time must be idempotent (no duplicate error row)
    assert process_next("s1", "sweeper-2") is False

    with get_conn(site_id="s1") as db:
        expired = db.execute(
            "SELECT status, payload, claim, lease_until, last_error, error_history FROM dataset_import_jobs WHERE job_id='job-expired'"
        ).fetchone()
        live = db.execute(
            "SELECT status, payload, claim FROM dataset_import_jobs WHERE job_id='job-live'"
        ).fetchone()
        err_count = db.execute(
            "SELECT COUNT(*) AS n FROM dataset_import_errors WHERE job_id='job-expired'"
        ).fetchone()["n"]

    assert expired["status"] == "FAILED"
    assert expired["payload"] is None
    assert expired["claim"] is None
    assert expired["lease_until"] is None
    assert expired["last_error"]
    history = json.loads(expired["error_history"])
    assert len(history) == 1
    assert history[0]["error_type"] == "LeaseExpired"
    assert err_count == 1

    assert live["status"] == "RUNNING"
    assert live["payload"] is not None
    assert live["claim"] == "live-worker:1"
