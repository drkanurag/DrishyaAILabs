"""Regression tests for out-of-order alarm lifecycle events, notification deduplication, and outbox delivery."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.core.database import get_conn, init_database
from backend.schemas.alarm import AlarmEventInput
from backend.services.alarm_lifecycle import derive_instance
from backend.services.ingestion import ingest_validated_event
from backend.services.notifications import (
    claim_outbox_batch,
    mark_outbox_delivered,
    mark_outbox_failed,
    retry_delay,
)


def _setup_db(tmp_path: Path, monkeypatch) -> None:
    from backend.app.config import settings

    db_path = tmp_path / "lifecycle_outbox.db"
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setattr(settings, "ENVIRONMENT", "SIMULATION")
    init_database()
    with get_conn() as db:
        db.execute(
            "INSERT INTO sites(site_id,name,region,timezone,environment,created_at) VALUES ('sagd-demo-01','SAGD Demo','AB','UTC','SIMULATION',:p0) ON CONFLICT DO NOTHING",
            (datetime.now(timezone.utc).isoformat(),),
        )


def test_late_active_does_not_open_zombie_live_instance(tmp_path: Path, monkeypatch) -> None:
    _setup_db(tmp_path, monkeypatch)
    t0 = datetime(2026, 2, 1, 10, 0, tzinfo=timezone.utc)
    t1 = t0 + timedelta(minutes=5)
    t_mid = t0 + timedelta(minutes=2)
    t_before = t0 - timedelta(minutes=10)

    ingest_validated_event(
        AlarmEventInput(
            source_event_id="evt-open-1",
            site_id="sagd-demo-01",
            asset_id="P-204",
            console_id="CONSOLE-EVAP",
            tag_name="PI-204-LATE",
            alarm_type="Pressure",
            state="ACTIVE",
            priority="HIGH",
            occurred_at=t0,
        )
    )
    ingest_validated_event(
        AlarmEventInput(
            source_event_id="evt-clear-1",
            site_id="sagd-demo-01",
            asset_id="P-204",
            console_id="CONSOLE-EVAP",
            tag_name="PI-204-LATE",
            alarm_type="Pressure",
            state="CLEARED",
            priority="HIGH",
            occurred_at=t1,
        )
    )

    # Late ACTIVE inside closed [t0, t1] must attach to closed instance, not open a new live one
    ingest_validated_event(
        AlarmEventInput(
            source_event_id="evt-late-mid",
            site_id="sagd-demo-01",
            asset_id="P-204",
            console_id="CONSOLE-EVAP",
            tag_name="PI-204-LATE",
            alarm_type="Pressure",
            state="ACTIVE",
            priority="HIGH",
            occurred_at=t_mid,
        )
    )

    # Late ACTIVE strictly before closed activation must not open a zombie live instance
    with get_conn() as db:
        res_before = derive_instance(
            db,
            {
                "event_id": "evt-late-before",
                "site_id": "sagd-demo-01",
                "asset_id": "P-204",
                "console_id": "CONSOLE-EVAP",
                "tag_name": "PI-204-LATE",
                "alarm_type": "Pressure",
                "state": "ACTIVE",
                "occurred_at": t_before.isoformat(),
            },
        )
        assert res_before["status"] == "LATE_ACTIVE_AFTER_CLOSED"
        open_rows = db.execute(
            "SELECT COUNT(*) AS n FROM alarm_instances WHERE site_id='sagd-demo-01' AND tag_name='PI-204-LATE' AND cleared_at IS NULL"
        ).fetchone()["n"]
        assert open_rows == 0


def test_notification_deduplication_and_outbox_leases(tmp_path: Path, monkeypatch) -> None:
    _setup_db(tmp_path, monkeypatch)
    base = datetime(2026, 2, 1, 12, 0, tzinfo=timezone.utc)

    # Two repeated CRITICAL ACTIVE events on same open activation must produce only 1 ALARM notification
    for idx in range(2):
        ingest_validated_event(
            AlarmEventInput(
                source_event_id=f"crit-rep-{idx}",
                site_id="sagd-demo-01",
                asset_id="P-204",
                console_id="CONSOLE-EVAP",
                tag_name="PI-901A",
                alarm_type="Pressure",
                state="ACTIVE",
                priority="CRITICAL",
                occurred_at=base + timedelta(seconds=idx * 10),
            )
        )

    # Same tag on DIFFERENT assets (A1, A2, A3) must NOT trigger chattering notification
    for idx, asset in enumerate(["A1", "A2", "A3"]):
        ingest_validated_event(
            AlarmEventInput(
                source_event_id=f"diff-asset-{idx}",
                site_id="sagd-demo-01",
                asset_id=asset,
                console_id="CONSOLE-EVAP",
                tag_name="SHARED-TAG",
                alarm_type="Pressure",
                state="ACTIVE",
                priority="MEDIUM",
                occurred_at=base + timedelta(seconds=idx * 5),
            )
        )

    with get_conn() as db:
        alarm_notifs = db.execute(
            "SELECT COUNT(*) AS n FROM notifications WHERE site_id='sagd-demo-01' AND category='ALARM' AND message LIKE 'PI-901A%'"
        ).fetchone()["n"]
        assert alarm_notifs == 1
        chatter_notifs = db.execute(
            "SELECT COUNT(*) AS n FROM notifications WHERE site_id='sagd-demo-01' AND category='CHATTERING' AND message LIKE 'SHARED-TAG%'"
        ).fetchone()["n"]
        assert chatter_notifs == 0

        # Outbox lease, retry backoff, and dead-letter transition
        claim_now = datetime.now(timezone.utc) + timedelta(seconds=1)
        batch = claim_outbox_batch(db, worker_id="worker-1", limit=10, lease_seconds=5, now=claim_now)
        assert len(batch) >= 1
        oid = batch[0]["outbox_id"]

        # Simulate worker crash & lease expiration -> worker-2 reclaims
        reclaimed = claim_outbox_batch(
            db, worker_id="worker-2", limit=10, lease_seconds=30, now=claim_now + timedelta(seconds=10)
        )
        assert any(r["outbox_id"] == oid for r in reclaimed)

        # Bounded retry delay check
        assert retry_delay(0).total_seconds() == 5
        assert retry_delay(3).total_seconds() == 40
        assert retry_delay(20).total_seconds() == 3600

        assert mark_outbox_delivered(db, oid, "worker-2") is True

        # Create another row and exhaust max_attempts -> DEAD_LETTER
        db.execute(
            """INSERT INTO notification_outbox
               (outbox_id, notification_id, site_id, channel, payload, status, attempts, max_attempts, next_attempt_at, created_at)
               VALUES ('ob-fail', (SELECT notification_id FROM notifications LIMIT 1), 'sagd-demo-01', 'WEBHOOK', '{}', 'PENDING', 4, 5, :p0, :p0)""",
            (claim_now.isoformat(),),
        )
        claimed_fail = claim_outbox_batch(db, worker_id="worker-3", limit=10, now=claim_now)
        assert any(r["outbox_id"] == "ob-fail" for r in claimed_fail)
        final_status = mark_outbox_failed(db, "ob-fail", "worker-3", "HTTP 502", now=claim_now)
        assert final_status == "DEAD_LETTER"
