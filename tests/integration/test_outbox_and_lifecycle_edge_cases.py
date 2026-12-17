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
    monkeypatch.setenv("DRISHYA_NOTIFICATION_WEBHOOK_URL", "http://127.0.0.1:9999/hook")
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


def test_cursor_pagination_stable_total_validation_and_terminal_page(
    tmp_path: Path, monkeypatch
) -> None:
    import secrets
    from fastapi.testclient import TestClient
    from backend.app.config import settings
    from backend.app.main import app

    db_path = tmp_path / "cursor_page.db"
    pw = secrets.token_urlsafe(16)
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setattr(settings, "ENVIRONMENT", "SIMULATION")
    monkeypatch.setattr(settings, "SEED", True)
    monkeypatch.setattr(settings, "DEMO_PASSWORD", pw)

    with TestClient(app) as client:
        client.get("/api/v1/auth/csrf")
        client.headers["X-CSRF-Token"] = client.cookies["drishya_csrf"]
        login = client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": pw}
        )
        assert login.status_code == 200
        client.headers["X-CSRF-Token"] = client.cookies["drishya_csrf"]

        base = datetime(2026, 3, 1, 10, 0, tzinfo=timezone.utc)
        for i in range(5):
            r = client.post(
                "/api/v1/events",
                json={
                    "source_event_id": f"cp-{i}",
                    "site_id": "sagd-demo-01",
                    "asset_id": "P-204",
                    "console_id": "CONSOLE-EVAP",
                    "tag_name": "CP-TAG",
                    "alarm_type": "Pressure",
                    "state": "ACTIVE",
                    "priority": "MEDIUM",
                    "occurred_at": (base + timedelta(minutes=i)).isoformat(),
                },
            )
            assert r.status_code == 200

        # Incomplete cursor must return 422
        bad = client.get(
            "/api/v1/events",
            params={"site_id": "sagd-demo-01", "tag_name": "CP-TAG", "cursor_id": "abc"},
        )
        assert bad.status_code == 422

        # Page 1 (limit=3): total=5, has next cursor
        p1 = client.get(
            "/api/v1/events",
            params={"site_id": "sagd-demo-01", "tag_name": "CP-TAG", "limit": 3},
        ).json()
        assert p1["total"] == 5
        assert len(p1["items"]) == 3
        assert p1["next_cursor_time"] is not None
        assert p1["next_cursor_id"] is not None

        # Page 2 (terminal): total remains 5, items=2, next_cursor_* is None
        p2 = client.get(
            "/api/v1/events",
            params={
                "site_id": "sagd-demo-01",
                "tag_name": "CP-TAG",
                "limit": 3,
                "cursor_time": p1["next_cursor_time"],
                "cursor_id": p1["next_cursor_id"],
            },
        ).json()
        assert p2["total"] == 5
        assert len(p2["items"]) == 2
        assert p2["next_cursor_time"] is None
        assert p2["next_cursor_id"] is None
        seen_ids = {x["event_id"] for x in p1["items"]} | {x["event_id"] for x in p2["items"]}
        assert len(seen_ids) == 5

        # Blank cursor_id -> 422
        blank_cid = client.get(
            "/api/v1/events",
            params={
                "site_id": "sagd-demo-01",
                "cursor_time": p1["next_cursor_time"],
                "cursor_id": "   ",
            },
        )
        assert blank_cid.status_code == 422

        # Non-zero offset with cursor -> 422
        bad_off = client.get(
            "/api/v1/events",
            params={
                "site_id": "sagd-demo-01",
                "cursor_time": p1["next_cursor_time"],
                "cursor_id": p1["next_cursor_id"],
                "offset": 2,
            },
        )
        assert bad_off.status_code == 422

        # Offset-only client still works
        off_page = client.get(
            "/api/v1/events",
            params={"site_id": "sagd-demo-01", "tag_name": "CP-TAG", "limit": 2, "offset": 2},
        ).json()
        assert len(off_page["items"]) == 2
        assert off_page["total"] == 5

        # Tied timestamps traversal (asc and desc)
        tied_ts = datetime(2026, 3, 2, 12, 0, tzinfo=timezone.utc).isoformat()
        for idx in range(4):
            client.post(
                "/api/v1/events",
                json={
                    "source_event_id": f"tied-{idx}",
                    "site_id": "sagd-demo-01",
                    "asset_id": "P-204",
                    "console_id": "CONSOLE-EVAP",
                    "tag_name": "TIED-TAG",
                    "alarm_type": "Pressure",
                    "state": "ACTIVE",
                    "priority": "LOW",
                    "occurred_at": tied_ts,
                },
            )
        for order_dir in ("desc", "asc"):
            t_p1 = client.get(
                "/api/v1/events",
                params={"site_id": "sagd-demo-01", "tag_name": "TIED-TAG", "order": order_dir, "limit": 2},
            ).json()
            t_p2 = client.get(
                "/api/v1/events",
                params={
                    "site_id": "sagd-demo-01",
                    "tag_name": "TIED-TAG",
                    "order": order_dir,
                    "limit": 2,
                    "cursor_time": t_p1["next_cursor_time"],
                    "cursor_id": t_p1["next_cursor_id"],
                },
            ).json()
            assert t_p1["total"] == 4
            assert t_p2["total"] == 4
            assert t_p2["next_cursor_id"] is None
            assert len({x["event_id"] for x in t_p1["items"]} | {x["event_id"] for x in t_p2["items"]}) == 4


def test_late_active_before_raw_clearance_does_not_extend_newer_open_instance(
    tmp_path: Path, monkeypatch
) -> None:
    _setup_db(tmp_path, monkeypatch)
    t_1000 = datetime(2026, 4, 1, 10, 0, tzinfo=timezone.utc)
    t_1005 = datetime(2026, 4, 1, 10, 5, tzinfo=timezone.utc)
    t_1010 = datetime(2026, 4, 1, 10, 10, tzinfo=timezone.utc)

    # 1. CLEARED at 10:05 (no open instance yet)
    ingest_validated_event(
        AlarmEventInput(
            source_event_id="rec-clr-1005",
            site_id="sagd-demo-01",
            asset_id="P-204",
            console_id="CONSOLE-EVAP",
            tag_name="REC-TAG",
            alarm_type="Pressure",
            state="CLEARED",
            priority="HIGH",
            occurred_at=t_1005,
        )
    )
    # 2. ACTIVE at 10:10 -> opens instance at 10:10
    act_1010 = ingest_validated_event(
        AlarmEventInput(
            source_event_id="rec-act-1010",
            site_id="sagd-demo-01",
            asset_id="P-204",
            console_id="CONSOLE-EVAP",
            tag_name="REC-TAG",
            alarm_type="Pressure",
            state="ACTIVE",
            priority="HIGH",
            occurred_at=t_1010,
        )
    )
    # 3. Late ACTIVE at 10:00 -> must NOT extend 10:10 instance across 10:05 clearance
    ingest_validated_event(
        AlarmEventInput(
            source_event_id="rec-act-1000",
            site_id="sagd-demo-01",
            asset_id="P-204",
            console_id="CONSOLE-EVAP",
            tag_name="REC-TAG",
            alarm_type="Pressure",
            state="ACTIVE",
            priority="HIGH",
            occurred_at=t_1000,
        )
    )

    with get_conn() as db:
        inst = db.execute(
            "SELECT activation_event_id, activated_at FROM alarm_instances WHERE site_id='sagd-demo-01' AND tag_name='REC-TAG' AND cleared_at IS NULL"
        ).fetchone()
        assert inst["activation_event_id"] == act_1010["event"]["event_id"]
        assert inst["activated_at"] == t_1010.isoformat()
        raw_1000 = db.execute(
            "SELECT event_id FROM alarm_events WHERE site_id='sagd-demo-01' AND source_event_id='rec-act-1000'"
        ).fetchone()
        assert raw_1000 is not None


def test_in_app_does_not_enqueue_outbox_and_escalation_updates_priority(
    tmp_path: Path, monkeypatch
) -> None:
    from backend.services.notifications import dispatch_outbox_batch

    _setup_db(tmp_path, monkeypatch)
    base = datetime(2026, 4, 2, 12, 0, tzinfo=timezone.utc)

    # 1. IN_APP only: no outbox rows enqueued
    ingest_validated_event(
        AlarmEventInput(
            source_event_id="esc-1",
            site_id="sagd-demo-01",
            asset_id="P-204",
            console_id="CONSOLE-EVAP",
            tag_name="ESC-TAG",
            alarm_type="Pressure",
            state="ACTIVE",
            priority="HIGH",
            occurred_at=base,
        )
    )
    # Duplicate HIGH on same activation -> still 1 notification, 0 outbox rows
    ingest_validated_event(
        AlarmEventInput(
            source_event_id="esc-2",
            site_id="sagd-demo-01",
            asset_id="P-204",
            console_id="CONSOLE-EVAP",
            tag_name="ESC-TAG",
            alarm_type="Pressure",
            state="ACTIVE",
            priority="HIGH",
            occurred_at=base + timedelta(seconds=10),
        )
    )
    with get_conn() as db:
        outbox_cnt = db.execute("SELECT COUNT(*) AS n FROM notification_outbox").fetchone()["n"]
        assert outbox_cnt == 0

    # 2. Escalate HIGH -> CRITICAL with external webhook enabled -> updates priority to CRITICAL & enqueues WEBHOOK
    monkeypatch.setenv("DRISHYA_NOTIFICATION_WEBHOOK_URL", "http://127.0.0.1:9999/hook")
    ingest_validated_event(
        AlarmEventInput(
            source_event_id="esc-3",
            site_id="sagd-demo-01",
            asset_id="P-204",
            console_id="CONSOLE-EVAP",
            tag_name="ESC-TAG",
            alarm_type="Pressure",
            state="ACTIVE",
            priority="CRITICAL",
            occurred_at=base + timedelta(seconds=20),
        )
    )
    with get_conn() as db:
        notif = db.execute(
            "SELECT priority FROM notifications WHERE site_id='sagd-demo-01' AND category='ALARM' AND message LIKE 'ESC-TAG%'"
        ).fetchone()
        assert notif["priority"] == "CRITICAL"
        delivered: list[dict] = []
        res = dispatch_outbox_batch(
            db, site_id="sagd-demo-01", worker_id="w-esc", sender=lambda item: delivered.append(item)
        )
        assert res["delivered"] >= 1
        assert any('"category": "ALARM"' in d["payload"] and '"priority": "CRITICAL"' in d["payload"] for d in delivered)


def test_operator_queue_orders_critical_before_newer_low_and_paginates(
    tmp_path: Path, monkeypatch
) -> None:
    import secrets
    from fastapi.testclient import TestClient
    from backend.app.config import settings
    from backend.app.main import app

    db_path = tmp_path / "op_queue.db"
    pw = secrets.token_urlsafe(16)
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setattr(settings, "ENVIRONMENT", "SIMULATION")
    monkeypatch.setattr(settings, "SEED", True)
    monkeypatch.setattr(settings, "DEMO_PASSWORD", pw)

    with TestClient(app) as client:
        client.get("/api/v1/auth/csrf")
        client.headers["X-CSRF-Token"] = client.cookies["drishya_csrf"]
        client.post("/api/v1/auth/login", json={"username": "admin", "password": pw})
        client.headers["X-CSRF-Token"] = client.cookies["drishya_csrf"]

        base = datetime(2026, 4, 3, 8, 0, tzinfo=timezone.utc)
        # 1 older unacknowledged CRITICAL instance
        r_crit = client.post(
            "/api/v1/events",
            json={
                "source_event_id": "oq-crit",
                "site_id": "sagd-demo-01",
                "asset_id": "P-204",
                "console_id": "CONSOLE-EVAP",
                "tag_name": "OQ-CRIT",
                "alarm_type": "Pressure",
                "state": "ACTIVE",
                "priority": "CRITICAL",
                "occurred_at": base.isoformat(),
            },
        )
        assert r_crit.status_code == 200

        # 55 newer unacknowledged LOW instances
        for i in range(55):
            r_low = client.post(
                "/api/v1/events",
                json={
                    "source_event_id": f"oq-low-{i}",
                    "site_id": "sagd-demo-01",
                    "asset_id": f"A-{i}",
                    "console_id": "CONSOLE-EVAP",
                    "tag_name": f"OQ-LOW-{i}",
                    "alarm_type": "Pressure",
                    "state": "ACTIVE",
                    "priority": "LOW",
                    "occurred_at": (base + timedelta(minutes=i + 1)).isoformat(),
                },
            )
            assert r_low.status_code == 200

        p1 = client.get("/api/v1/alarms/queue?site_id=sagd-demo-01&limit=50&offset=0").json()
        assert p1["total"] >= 56
        assert len(p1["items"]) == 50
        assert p1["items"][0]["tag_name"] == "OQ-CRIT"
        assert p1["items"][0]["priority"] == "CRITICAL"

        p2 = client.get("/api/v1/alarms/queue?site_id=sagd-demo-01&limit=50&offset=50").json()
        assert p2["total"] == p1["total"]
        assert len(p2["items"]) == p1["total"] - 50

