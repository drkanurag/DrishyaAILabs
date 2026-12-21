"""Regression tests for P0/P1 alarm contract, flood bisect, atomic imports, and worker stats."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from backend.core.database import get_conn
from backend.services import analytics, dataset_jobs, historical_analytics
from backend.worker import _collect_queue_stats, heartbeat_status


def _seed_site(db, site_id: str) -> None:
    db.execute(
        "INSERT INTO sites (site_id, name, environment, created_at) VALUES (:p0, :p1, 'SIMULATION', :p2) ON CONFLICT DO NOTHING",
        (site_id, site_id, datetime.now(timezone.utc).isoformat()),
    )


def _insert_event_and_instance(
    db,
    *,
    site_id: str,
    event_id: str,
    instance_id: str,
    tag_name: str,
    raw_priority: str | None,
    effective_priority: str | None,
    activated_at: str,
    cleared_at: str | None = None,
    acknowledged_at: str | None = None,
) -> None:
    canonical = json.dumps(
        [site_id, "A1", "C1", tag_name, "Pressure"], separators=(",", ":")
    )
    db.execute(
        """INSERT INTO alarm_events
           (event_id, source_event_id, site_id, asset_id, console_id, tag_name,
            alarm_type, state, priority, message, occurred_at, received_at, provenance)
           VALUES (:p0, :p1, :p2, 'A1', 'C1', :p3, 'Pressure', 'ACTIVE', :p4, 'msg', :p5, :p5, 'SIMULATION')""",
        (event_id, f"src-{event_id}", site_id, tag_name, raw_priority, activated_at),
    )
    db.execute(
        """INSERT INTO alarm_instances
           (instance_id, site_id, canonical_alarm_id, asset_id, console_id, tag_name,
            alarm_type, activation_event_id, activated_at, cleared_at, acknowledged_at, effective_priority)
           VALUES (:p0, :p1, :p2, 'A1', 'C1', :p3, 'Pressure', :p4, :p5, :p6, :p7, :p8)""",
        (
            instance_id,
            site_id,
            canonical,
            tag_name,
            event_id,
            activated_at,
            cleared_at,
            acknowledged_at,
            effective_priority,
        ),
    )


def test_unified_priority_and_as_of_active_contract(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "contract.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("DRISHYA_ENV", "SIMULATION")
    monkeypatch.setenv("AUTH_SECRET", "test-secret-contract-1234567890")
    import backend.core.database as db_mod

    db_mod.init_database()

    as_of = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    site_id = f"site-contract-{uuid.uuid4().hex[:8]}"
    prefix = uuid.uuid4().hex[:6]
    with get_conn(site_id=site_id) as db:
        _seed_site(db, site_id)
        # 1. Old open alarm (>48h ago), lowercase priority, acknowledged before as_of -> stays active, NOT unack
        _insert_event_and_instance(
            db,
            site_id=site_id,
            event_id=f"{prefix}-e-old-ack",
            instance_id=f"{prefix}-i-001",
            tag_name="T-OLD",
            raw_priority="critical",
            effective_priority="  critical  ",
            activated_at=(as_of - timedelta(hours=72)).isoformat(),
            acknowledged_at=(as_of - timedelta(hours=1)).isoformat(),
        )
        # 2. Unknown priority -> must stay UNKNOWN (not silently MEDIUM), unack
        _insert_event_and_instance(
            db,
            site_id=site_id,
            event_id=f"{prefix}-e-unknown",
            instance_id=f"{prefix}-i-002",
            tag_name="T-UNK",
            raw_priority="CUSTOM_UNMAPPED",
            effective_priority="   ",
            activated_at=(as_of - timedelta(hours=2)).isoformat(),
        )
        # 3. Whitespace HIGH, ACK after as_of -> unack as of as_of, cleared after as_of -> still active
        _insert_event_and_instance(
            db,
            site_id=site_id,
            event_id=f"{prefix}-e-future-ack-clear",
            instance_id=f"{prefix}-i-003",
            tag_name="T-HIGH",
            raw_priority="  high ",
            effective_priority=None,
            activated_at=(as_of - timedelta(hours=1)).isoformat(),
            acknowledged_at=(as_of + timedelta(minutes=10)).isoformat(),
            cleared_at=(as_of + timedelta(minutes=30)).isoformat(),
        )
        # 4. Future-dated activation -> must be excluded at as_of
        _insert_event_and_instance(
            db,
            site_id=site_id,
            event_id=f"{prefix}-e-future",
            instance_id=f"{prefix}-i-004",
            tag_name="T-FUT",
            raw_priority="CRITICAL",
            effective_priority="CRITICAL",
            activated_at=(as_of + timedelta(minutes=5)).isoformat(),
        )
        # 5. Cleared at exact as_of -> excluded at as_of
        _insert_event_and_instance(
            db,
            site_id=site_id,
            event_id=f"{prefix}-e-cleared",
            instance_id=f"{prefix}-i-005",
            tag_name="T-CLR",
            raw_priority="HIGH",
            effective_priority="HIGH",
            activated_at=(as_of - timedelta(hours=3)).isoformat(),
            cleared_at=as_of.isoformat(),
        )
        # 6. Duplicate timestamp tie-break check (two MEDIUMs at same instant)
        tie_ts = (as_of - timedelta(minutes=30)).isoformat()
        _insert_event_and_instance(
            db,
            site_id=site_id,
            event_id=f"{prefix}-e-tie-a",
            instance_id=f"{prefix}-i-010",
            tag_name="T-TIE-A",
            raw_priority="medium",
            effective_priority="medium",
            activated_at=tie_ts,
        )
        _insert_event_and_instance(
            db,
            site_id=site_id,
            event_id=f"{prefix}-e-tie-b",
            instance_id=f"{prefix}-i-020",
            tag_name="T-TIE-B",
            raw_priority="MEDIUM",
            effective_priority="MEDIUM",
            activated_at=tie_ts,
        )

    assert analytics.normalize_priority("  critical ") == "CRITICAL"
    assert analytics.normalize_priority("CUSTOM") == "UNKNOWN"
    assert analytics.normalize_priority("") == "UNKNOWN"
    assert analytics.normalize_priority(None) == "UNKNOWN"

    active = analytics.unresolved_alarms(site_id, as_of=as_of)
    assert [r["instance_id"] for r in active] == [
        f"{prefix}-i-001",  # CRITICAL (even though acknowledged & >48h old!)
        f"{prefix}-i-003",  # HIGH
        f"{prefix}-i-020",  # MEDIUM tie -> higher instance_id first
        f"{prefix}-i-010",  # MEDIUM tie
        f"{prefix}-i-002",  # UNKNOWN last
    ]
    assert active[0]["priority"] == "CRITICAL"
    assert active[0]["acknowledged_at"] is not None
    assert active[1]["priority"] == "HIGH"
    assert active[1]["acknowledged_at"] is None  # future ACK excluded
    assert active[-1]["priority"] == "UNKNOWN"

    queue = analytics.unresolved_unacknowledged_queue(site_id, as_of=as_of)
    assert queue["total"] == 4
    assert [r["instance_id"] for r in queue["items"]] == [
        f"{prefix}-i-003",
        f"{prefix}-i-020",
        f"{prefix}-i-010",
        f"{prefix}-i-002",
    ]

    overview = analytics.get_overview_metrics(site_id, hours=24, as_of=as_of)
    assert overview["kpis"]["active_alarms"] == 5
    assert overview["kpis"]["critical_alarms"] == 1
    assert overview["kpis"]["unacknowledged_alarms"] == 4
    assert overview["unresolved_unack_total"] == 4


def test_historical_floods_bisect_matches_bruteforce(tmp_path: Path, monkeypatch):
    db_file = tmp_path / "floods.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("DRISHYA_ENV", "SIMULATION")
    monkeypatch.setenv("AUTH_SECRET", "test-secret-floods-1234567890")
    import backend.core.database as db_mod

    db_mod.init_database()
    site_id = f"site-flood-{uuid.uuid4().hex[:8]}"
    rev_id = f"rev-{uuid.uuid4().hex[:8]}"
    base = datetime(2026, 1, 10, 8, 0, 0)
    with get_conn(site_id=site_id) as db:
        _seed_site(db, site_id)
        db.execute(
            """INSERT INTO dataset_revisions
               (import_id, site_id, dataset_name, dataset_version, revision_version,
                source_filename, file_sha256, parser_version, source_rows,
                status, imported_rows, rejected_rows, duplicate_rows,
                source_metadata, quality_report, imported_by, created_at)
               VALUES (:p0, :p1, 'sagd', 'v1', 'v1', 'x.xlsx', 'abc', 'v2', 30,
                       'STAGING', 0, 0, 0, '{}', '{}', 'tester', :p2)""",
            (rev_id, site_id, datetime.now(timezone.utc).isoformat()),
        )
        db.execute(
            "INSERT INTO dataset_active (site_id, active_import_id) VALUES (:p0, :p1)",
            (site_id, rev_id),
        )
        # Episode 1: 12 alarms in 5 minutes (with duplicate timestamps/fingerprints)
        # Episode 2: 12 alarms 2 hours later
        timestamps = [base + timedelta(seconds=20 * i) for i in range(13)]
        timestamps[12] = timestamps[11]  # duplicate inside the flood interval
        timestamps += [base + timedelta(hours=2, seconds=15 * i) for i in range(12)]
        for idx, ts in enumerate(timestamps):
            fp = "dup-fp" if idx in (11, 12) else f"fp-{idx}"
            db.execute(
                """INSERT INTO historical_alarm_observations
                   (record_id, import_id, site_id, source_sheet, source_row_id,
                    occurred_at, source_timezone, tag_name, severity, alarm_group, alarm_type,
                    plant_area, is_evaporator, is_3k_series, source_order, row_hash,
                    duplicate_fingerprint, original_values, normalized_values)
                   VALUES (:p0, :p1, :p2, 'Viz', :p3, :p4, NULL, :p5, 2, 'G1', 'HH',
                           'Evaporator', 1, 0, :p3, :p6, :p6, '{}', '{}')""",
                (
                    f"{rev_id}-rec-{idx}",
                    rev_id,
                    site_id,
                    idx + 1,
                    ts.isoformat(sep=" "),
                    f"TAG-{idx % 4}",
                    fp,
                ),
            )

        db.execute(
            "UPDATE dataset_revisions SET status='COMPLETED', imported_rows=24 WHERE site_id=:p0 AND import_id=:p1",
            (site_id, rev_id),
        )
        f = historical_analytics.Filter(
            site_id,
            start=(base + timedelta(seconds=10)).isoformat(sep=" "),
            end=(base + timedelta(hours=2, minutes=4)).isoformat(sep=" "),
            revision_id=rev_id,
        )
        res = historical_analytics.floods(db, f, window_minutes=10, threshold=10)
        assert res["episode_count"] == 2
        assert res["episodes"][0]["repeated_record_count"] == 1
        # Verify exact parity with brute-force [start, end) scan
        for ep in res["episodes"]:
            ep_start = datetime.fromisoformat(ep["started_at"])
            ep_end = datetime.fromisoformat(ep["ended_at"])
            brute = [
                (ts, f"TAG-{i % 4}", ("dup-fp" if i in (11, 12) else f"fp-{i}"))
                for i, ts in enumerate(timestamps)
                if ep_start <= ts < ep_end
            ]
            assert ep["alarm_records"] == len(brute)
            assert ep["affected_tags"] == sorted({t for _, t, _ in brute})
            assert ep["repeated_record_count"] == len(brute) - len(
                {fp for _, _, fp in brute}
            )
        assert res["episodes"][1]["ongoing"] is True
        assert res["time_in_flood_percent"] is None


def test_dataset_job_rolls_back_published_revision_on_lost_lease(
    tmp_path: Path, monkeypatch
):
    db_file = tmp_path / "atomic_job.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("DRISHYA_ENV", "SIMULATION")
    monkeypatch.setenv("AUTH_SECRET", "test-secret-atomic-1234567890")
    import backend.core.database as db_mod

    db_mod.init_database()
    site_id = f"site-atomic-{uuid.uuid4().hex[:8]}"
    user_id = f"u-{uuid.uuid4().hex[:8]}"
    username = f"eng-{uuid.uuid4().hex[:6]}"
    with get_conn(site_id=site_id) as db:
        _seed_site(db, site_id)
        db.execute(
            "INSERT INTO users (user_id, username, full_name, password_hash, role_name, created_at) VALUES (:p0, :p1, 'Admin', 'x', 'admin', :p2)",
            (user_id, username, datetime.now(timezone.utc).isoformat()),
        )
        db.execute(
            "INSERT INTO memberships (user_id, site_id, role_name) VALUES (:p0, :p1, 'admin')",
            (user_id, site_id),
        )
        job = dataset_jobs.enqueue(
            db,
            site_id=site_id,
            user_id=user_id,
            mode="apply",
            version="v-atomic",
            replace_existing=True,
            payload=b"dummy-xlsx-bytes",
        )

    def fake_import(db, path, site, actor, **kwargs):
        # Publish a revision inside the caller's transaction
        db.execute(
            """INSERT INTO dataset_revisions
               (import_id, site_id, dataset_name, dataset_version, revision_version,
                source_filename, file_sha256, parser_version, source_rows,
                status, imported_rows, rejected_rows, duplicate_rows,
                source_metadata, quality_report, imported_by, created_at)
               VALUES ('rev-orphan', :p0, 'sagd', 'v-atomic', 'v-atomic', 'x.xlsx',
                       'sha', 'v2', 1, 'COMPLETED', 1, 0, 0, '{}', '{}', 'eng', :p1)""",
            (site, datetime.now(timezone.utc).isoformat()),
        )
        # Simulate another worker stealing the claim right before completion update
        db.execute(
            "UPDATE dataset_import_jobs SET claim='other-worker' WHERE site_id=:p0 AND job_id=:p1",
            (site, job["job_id"]),
        )
        return {"status": "IMPORTED", "import_id": "rev-orphan", "stored_rows": 1}

    monkeypatch.setattr(dataset_jobs, "import_workbook", fake_import)
    assert dataset_jobs.process_next(site_id, "worker-1") is True

    with get_conn(site_id=site_id) as db:
        rev = db.execute(
            "SELECT * FROM dataset_revisions WHERE site_id=:p0 AND import_id='rev-orphan'",
            (site_id,),
        ).fetchone()
        assert rev is None  # Rolled back atomically!
        jrow = db.execute(
            "SELECT status FROM dataset_import_jobs WHERE site_id=:p0 AND job_id=:p1",
            (site_id, job["job_id"]),
        ).fetchone()
        assert jrow["status"] == "PENDING"


def test_worker_queue_stats_excludes_dead_letters_and_reads_redis(
    tmp_path: Path, monkeypatch
):
    db_file = tmp_path / "worker_stats.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("DRISHYA_ENV", "SIMULATION")
    monkeypatch.setenv("AUTH_SECRET", "test-secret-worker-1234567890")
    site_id = f"site-w-{uuid.uuid4().hex[:8]}"
    prefix = uuid.uuid4().hex[:6]
    monkeypatch.setenv("DRISHYA_WORKER_SITES", site_id)
    import backend.core.database as db_mod
    import backend.worker as worker_mod

    db_mod.init_database()
    now = datetime.now(timezone.utc)
    old_dl = (now - timedelta(hours=5)).isoformat()
    pending_ts = (now - timedelta(minutes=2)).isoformat()

    with get_conn(site_id=site_id) as db:
        _seed_site(db, site_id)
        for oid, nid, status, ts in (
            (f"{prefix}-o-dl", f"{prefix}-n-dl", "DEAD_LETTER", old_dl),
            (f"{prefix}-o-p1", f"{prefix}-n-p1", "PENDING", pending_ts),
        ):
            db.execute(
                """INSERT INTO notifications
                   (notification_id, site_id, category, message, priority, created_at)
                   VALUES (:p0, :p1, 'ALARM', 'm', 'HIGH', :p2)""",
                (nid, site_id, ts),
            )
            db.execute(
                """INSERT INTO notification_outbox
                   (outbox_id, notification_id, site_id, channel, payload, status,
                    attempts, max_attempts, next_attempt_at, created_at)
                   VALUES (:p0, :p1, :p2, 'WEBHOOK', '{}', :p3, 0, 5, :p4, :p4)""",
                (oid, nid, site_id, status, ts),
            )

    stats = _collect_queue_stats()
    assert stats["stats_available"] is True
    assert stats["queue_depth"] == 1
    assert stats["dead_letters"] == 1
    assert stats["oldest_pending_work_utc"] == pending_ts
    assert isinstance(stats["oldest_due_age_seconds"], int)
    assert stats["oldest_due_age_seconds"] >= 60

    remote_hb = {
        "timestamp": int(now.timestamp()),
        "state": "healthy",
        "last_successful_sweep_utc": now.isoformat(),
        "stats_available": True,
        "queue_depth": 1,
        "oldest_pending_work_utc": pending_ts,
        "oldest_due_age_seconds": 120,
        "dead_letters": 1,
        "lease_losses": 2,
    }
    monkeypatch.setattr(worker_mod, "_heartbeat", None)
    with patch.object(worker_mod, "_read_redis_heartbeat", return_value=remote_hb):
        hb = heartbeat_status()
        assert hb["state"] == "healthy"
        assert hb["queue_depth"] == 1
        assert hb["dead_letters"] == 1
        assert hb["lease_losses"] == 2
