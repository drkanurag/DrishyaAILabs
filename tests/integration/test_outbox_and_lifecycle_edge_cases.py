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
    monkeypatch.setattr(settings, "ALLOW_EPHEMERAL_SECRET", True)
    init_database()
    with get_conn() as db:
        db.execute(
            "INSERT INTO sites(site_id,name,region,timezone,environment,created_at) VALUES ('sagd-demo-01','SAGD Demo','AB','UTC','SIMULATION',:p0) ON CONFLICT DO NOTHING",
            (datetime.now(timezone.utc).isoformat(),),
        )


def test_late_active_does_not_open_zombie_live_instance(
    tmp_path: Path, monkeypatch
) -> None:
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


def test_notification_deduplication_and_outbox_leases(
    tmp_path: Path, monkeypatch
) -> None:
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
        batch = claim_outbox_batch(
            db, worker_id="worker-1", limit=10, lease_seconds=5, now=claim_now
        )
        assert len(batch) >= 1
        oid = batch[0]["outbox_id"]

        # Simulate worker crash & lease expiration -> worker-2 reclaims
        reclaimed = claim_outbox_batch(
            db,
            worker_id="worker-2",
            limit=10,
            lease_seconds=30,
            now=claim_now + timedelta(seconds=10),
        )
        assert any(r["outbox_id"] == oid for r in reclaimed)

        # Bounded retry delay check
        assert retry_delay(0).total_seconds() == 5
        assert retry_delay(3).total_seconds() == 40
        assert retry_delay(20).total_seconds() == 3600

        assert mark_outbox_delivered(db, oid, reclaimed[0]["claim_token"]) is True

        # Create another row and exhaust max_attempts -> DEAD_LETTER
        db.execute(
            """INSERT INTO notification_outbox
               (outbox_id, notification_id, site_id, channel, payload, status, attempts, max_attempts, next_attempt_at, created_at)
               VALUES ('ob-fail', (SELECT notification_id FROM notifications LIMIT 1), 'sagd-demo-01', 'WEBHOOK', '{}', 'PENDING', 4, 5, :p0, :p0)""",
            (claim_now.isoformat(),),
        )
        claimed_fail = claim_outbox_batch(
            db, worker_id="worker-3", limit=10, now=claim_now
        )
        assert any(r["outbox_id"] == "ob-fail" for r in claimed_fail)
        final_status = mark_outbox_failed(
            db, "ob-fail", claimed_fail[0]["claim_token"], "HTTP 502", now=claim_now
        )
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
            params={
                "site_id": "sagd-demo-01",
                "tag_name": "CP-TAG",
                "cursor_id": "abc",
            },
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
        seen_ids = {x["event_id"] for x in p1["items"]} | {
            x["event_id"] for x in p2["items"]
        }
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
            params={
                "site_id": "sagd-demo-01",
                "tag_name": "CP-TAG",
                "limit": 2,
                "offset": 2,
            },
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
                params={
                    "site_id": "sagd-demo-01",
                    "tag_name": "TIED-TAG",
                    "order": order_dir,
                    "limit": 2,
                },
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
            assert (
                len(
                    {x["event_id"] for x in t_p1["items"]}
                    | {x["event_id"] for x in t_p2["items"]}
                )
                == 4
            )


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
        outbox_cnt = db.execute(
            "SELECT COUNT(*) AS n FROM notification_outbox"
        ).fetchone()["n"]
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
            db,
            site_id="sagd-demo-01",
            worker_id="w-esc",
            sender=lambda item: delivered.append(item),
        )
        assert res["delivered"] >= 1
        assert any(
            '"category": "ALARM"' in d["payload"]
            and '"priority": "CRITICAL"' in d["payload"]
            for d in delivered
        )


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

        p1 = client.get(
            "/api/v1/alarms/queue?site_id=sagd-demo-01&limit=50&offset=0"
        ).json()
        assert p1["total"] >= 56
        assert len(p1["items"]) == 50
        assert p1["items"][0]["tag_name"] == "OQ-CRIT"
        assert p1["items"][0]["priority"] == "CRITICAL"

        p2 = client.get(
            "/api/v1/alarms/queue?site_id=sagd-demo-01&limit=50&offset=50"
        ).json()
        assert p2["total"] == p1["total"]
        assert len(p2["items"]) == p1["total"] - 50


def test_high_to_critical_escalation_consistent_across_queue_kpis_clearance_and_reactivation(
    tmp_path: Path, monkeypatch
):
    import secrets
    from fastapi.testclient import TestClient
    from backend.app.config import settings
    from backend.app.main import app

    db_path = tmp_path / "escalation.db"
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
        base = datetime(2026, 4, 1, 10, 0, tzinfo=timezone.utc)
        # 1. Initial HIGH activation
        r1 = client.post(
            "/api/v1/events",
            json={
                "source_event_id": "esc-high-1",
                "site_id": "sagd-demo-01",
                "asset_id": "P-204",
                "console_id": "CONSOLE-EVAP",
                "tag_name": "ESC-TAG",
                "alarm_type": "Pressure",
                "state": "ACTIVE",
                "priority": "HIGH",
                "message": "Initial high pressure",
                "occurred_at": base.isoformat(),
            },
        )
        assert r1.status_code == 200
        ev1_id = r1.json()["event"]["event_id"]

        ov1 = client.get(
            "/api/v1/metrics/overview?site_id=sagd-demo-01&hours=24"
        ).json()
        q1 = client.get(
            "/api/v1/alarms/queue?site_id=sagd-demo-01&limit=50&offset=0"
        ).json()
        esc_q1 = [x for x in q1["items"] if x["tag_name"] == "ESC-TAG"]
        assert len(esc_q1) == 1
        assert esc_q1[0]["priority"] == "HIGH"
        assert ov1["kpis"]["critical_alarms"] == 0

        # 2. Escalate same open instance to CRITICAL
        r2 = client.post(
            "/api/v1/events",
            json={
                "source_event_id": "esc-crit-2",
                "site_id": "sagd-demo-01",
                "asset_id": "P-204",
                "console_id": "CONSOLE-EVAP",
                "tag_name": "ESC-TAG",
                "alarm_type": "Pressure",
                "state": "ACTIVE",
                "priority": "CRITICAL",
                "message": "Escalated critical pressure",
                "occurred_at": (base + timedelta(minutes=2)).isoformat(),
            },
        )
        assert r2.status_code == 200

        # Duplicate delivery is ignored cleanly
        dup = client.post(
            "/api/v1/events",
            json={
                "source_event_id": "esc-crit-2",
                "site_id": "sagd-demo-01",
                "asset_id": "P-204",
                "console_id": "CONSOLE-EVAP",
                "tag_name": "ESC-TAG",
                "alarm_type": "Pressure",
                "state": "ACTIVE",
                "priority": "CRITICAL",
                "message": "Escalated critical pressure",
                "occurred_at": (base + timedelta(minutes=2)).isoformat(),
            },
        )
        assert dup.status_code == 200
        assert dup.json()["status"] == "DUPLICATE_IGNORED"

        # Notification, queue, and critical_alarms KPI all reflect CRITICAL while original activation event remains preserved.
        ov2 = client.get(
            "/api/v1/metrics/overview?site_id=sagd-demo-01&hours=24"
        ).json()
        q2 = client.get(
            "/api/v1/alarms/queue?site_id=sagd-demo-01&limit=50&offset=0"
        ).json()
        esc_q2 = [x for x in q2["items"] if x["tag_name"] == "ESC-TAG"]
        assert len(esc_q2) == 1
        assert esc_q2[0]["priority"] == "CRITICAL"
        assert esc_q2[0]["event_id"] == ev1_id
        assert ov2["kpis"]["critical_alarms"] == 1

        notifs = client.get("/api/v1/notifications?limit=20").json()["items"]
        esc_notifs = [n for n in notifs if "ESC-TAG" in n["message"]]
        assert len(esc_notifs) == 1
        assert esc_notifs[0]["priority"] == "CRITICAL"

        # 3. Clear the instance -> KPI drops to 0 and queue empties
        r3 = client.post(
            "/api/v1/events",
            json={
                "source_event_id": "esc-clr-3",
                "site_id": "sagd-demo-01",
                "asset_id": "P-204",
                "console_id": "CONSOLE-EVAP",
                "tag_name": "ESC-TAG",
                "alarm_type": "Pressure",
                "state": "CLEARED",
                "priority": "LOW",
                "occurred_at": (base + timedelta(minutes=5)).isoformat(),
            },
        )
        assert r3.status_code == 200
        ov3 = client.get(
            "/api/v1/metrics/overview?site_id=sagd-demo-01&hours=24"
        ).json()
        assert ov3["kpis"]["critical_alarms"] == 0

        # 4. Reactivation at MEDIUM starts a fresh instance with effective_priority == MEDIUM
        r4 = client.post(
            "/api/v1/events",
            json={
                "source_event_id": "esc-react-4",
                "site_id": "sagd-demo-01",
                "asset_id": "P-204",
                "console_id": "CONSOLE-EVAP",
                "tag_name": "ESC-TAG",
                "alarm_type": "Pressure",
                "state": "ACTIVE",
                "priority": "MEDIUM",
                "occurred_at": (base + timedelta(minutes=10)).isoformat(),
            },
        )
        assert r4.status_code == 200
        q4 = client.get(
            "/api/v1/alarms/queue?site_id=sagd-demo-01&limit=50&offset=0"
        ).json()
        esc_q4 = [x for x in q4["items"] if x["tag_name"] == "ESC-TAG"]
        assert len(esc_q4) == 1
        assert esc_q4[0]["priority"] == "MEDIUM"


def test_two_phase_external_notification_delivery_crash_recovery_and_two_workers(
    tmp_path: Path, monkeypatch
):
    import json
    from backend.core.database import get_conn
    from backend.services.notifications import (
        claim_outbox_batch,
        dispatch_outbox_batch,
        mark_outbox_delivered,
    )

    _setup_db(tmp_path, monkeypatch)

    now = datetime.now(timezone.utc)
    with get_conn(site_id="sagd-demo-01") as db:
        db.execute(
            "INSERT INTO sites(site_id,name,region,timezone,environment,created_at) VALUES ('site-two','Site Two','West','UTC','SIMULATION',:p0) ON CONFLICT DO NOTHING",
            (now.isoformat(),),
        )
        for site_id, oid, nid in (
            ("sagd-demo-01", "out-a-1", "notif-a-1"),
            ("site-two", "out-b-1", "notif-b-1"),
        ):
            db.execute(
                "INSERT INTO notifications(notification_id,site_id,category,message,priority,created_at) VALUES (:p0,:p1,'ALARM','Msg','CRITICAL',:p2)",
                (nid, site_id, now.isoformat()),
            )
            db.execute(
                "INSERT INTO notification_outbox(outbox_id,notification_id,site_id,channel,payload,status,attempts,max_attempts,next_attempt_at,created_at) VALUES (:p0,:p1,:p2,'WEBHOOK',:p3,'PENDING',0,5,:p4,:p5)",
                (
                    oid,
                    nid,
                    site_id,
                    json.dumps({"site": site_id}),
                    (now - timedelta(seconds=20)).isoformat(),
                    now.isoformat(),
                ),
            )

    accepted_by_receiver: dict[str, int] = {}

    def fake_sender(item):
        did = item["delivery_id"]
        accepted_by_receiver[did] = accepted_by_receiver.get(did, 0) + 1

    # Worker 1 claims site A in a short transaction, receiver accepts, then worker 1 crashes before finalizing.
    with get_conn(site_id="sagd-demo-01") as claim_db:
        claimed_a = claim_outbox_batch(
            claim_db,
            worker_id="worker-1",
            lease_seconds=1,
            now=now - timedelta(seconds=10),
            site_id="sagd-demo-01",
        )
    assert len(claimed_a) == 1
    fake_sender(claimed_a[0])

    # Stale claim token cannot finalize after lease expiration (0 affected rows).
    with get_conn(site_id="sagd-demo-01") as stale_db:
        assert (
            mark_outbox_delivered(
                stale_db,
                claimed_a[0]["outbox_id"],
                claimed_a[0]["claim_token"],
                site_id="sagd-demo-01",
                now=now,
            )
            is False
        )

    # Worker 2 restarts/sweeps both sites using two-phase dispatch_outbox_batch(db=None, ...)
    res_a = dispatch_outbox_batch(
        site_id="sagd-demo-01", worker_id="worker-2", sender=fake_sender
    )
    res_b = dispatch_outbox_batch(
        site_id="site-two", worker_id="worker-2", sender=fake_sender
    )
    assert res_a["delivered"] == 1
    assert res_b["delivered"] == 1
    # Receiver saw stable delivery_id on retry so it can deduplicate.
    assert accepted_by_receiver["out-a-1"] == 2
    assert accepted_by_receiver["out-b-1"] == 1


def test_historical_delayed_critical_after_clearance_does_not_create_live_notification(
    tmp_path: Path, monkeypatch
) -> None:
    _setup_db(tmp_path, monkeypatch)
    t0 = datetime(2026, 5, 1, 10, 0, tzinfo=timezone.utc)
    # 1. LOW ACTIVE -> CLEARED
    ingest_validated_event(
        AlarmEventInput(
            source_event_id="hist-low-1",
            site_id="sagd-demo-01",
            asset_id="P-204",
            console_id="CONSOLE-EVAP",
            tag_name="HIST-NO-NOTIF",
            alarm_type="Pressure",
            state="ACTIVE",
            priority="LOW",
            occurred_at=t0,
        )
    )
    ingest_validated_event(
        AlarmEventInput(
            source_event_id="hist-clr-2",
            site_id="sagd-demo-01",
            asset_id="P-204",
            console_id="CONSOLE-EVAP",
            tag_name="HIST-NO-NOTIF",
            alarm_type="Pressure",
            state="CLEARED",
            priority="LOW",
            occurred_at=t0 + timedelta(minutes=10),
        )
    )
    # 2. Delayed CRITICAL ACTIVE inside the closed [t0, t0+10m] interval -> HISTORICAL_ACTIVE_MATCHED
    res = ingest_validated_event(
        AlarmEventInput(
            source_event_id="hist-crit-3",
            site_id="sagd-demo-01",
            asset_id="P-204",
            console_id="CONSOLE-EVAP",
            tag_name="HIST-NO-NOTIF",
            alarm_type="Pressure",
            state="ACTIVE",
            priority="CRITICAL",
            occurred_at=t0 + timedelta(minutes=5),
        )
    )
    assert res["status"] == "INGESTED"
    with get_conn() as db:
        open_cnt = db.execute(
            "SELECT COUNT(*) AS n FROM alarm_instances WHERE site_id='sagd-demo-01' AND tag_name='HIST-NO-NOTIF' AND cleared_at IS NULL"
        ).fetchone()["n"]
        notif_cnt = db.execute(
            "SELECT COUNT(*) AS n FROM notifications WHERE site_id='sagd-demo-01' AND category='ALARM' AND message LIKE 'HIST-NO-NOTIF%'"
        ).fetchone()["n"]
        assert open_cnt == 0
        assert notif_cnt == 0


def test_worker_site_isolation_observability_and_error_redaction(
    tmp_path: Path, monkeypatch
) -> None:
    from backend import worker
    from backend.services.notifications import _redact_error, validate_webhook_url

    _setup_db(tmp_path, monkeypatch)
    redacted = _redact_error(
        "POST https://user:secretpass@hooks.example.com/hook?token=abc123 failed Bearer mytoken"  # pragma: allowlist secret
    )
    assert "secretpass" not in redacted
    assert "abc123" not in redacted
    assert "mytoken" not in redacted

    try:
        validate_webhook_url(
            "https://user:pass@hooks.example.com/hook"  # pragma: allowlist secret
        )
        raise AssertionError("Expected ValueError for embedded credentials")
    except ValueError:
        pass

    monkeypatch.setenv("DRISHYA_WORKER_SITES", "sagd-demo-01,missing-site")
    worker.run_sweep()
    hb = worker.heartbeat_status()
    assert "last_successful_sweep_utc" in hb
    assert "oldest_pending_work_utc" in hb
    assert "dead_letters" in hb
    assert "lease_losses" in hb


def test_compute_chattering_tags_separates_alarm_types_and_simulate_what_if_joins_instances(
    tmp_path: Path, monkeypatch
) -> None:
    from backend.services.analytics import (
        _load_events_df,
        compute_chattering_tags,
        simulate_what_if,
    )

    _setup_db(tmp_path, monkeypatch)
    base = datetime(2026, 5, 2, 10, 0, tzinfo=timezone.utc)
    # 2 Pressure + 2 Temperature activations for the same tag/asset/console -> neither should reach 2 repeats (3 total)
    for idx, atype in enumerate(("Pressure", "Pressure", "Temperature", "Temperature")):
        ingest_validated_event(
            AlarmEventInput(
                source_event_id=f"chat-sep-{idx}",
                site_id="sagd-demo-01",
                asset_id="P-204",
                console_id="CONSOLE-EVAP",
                tag_name="CHAT-SEP",
                alarm_type=atype,
                state="ACTIVE",
                priority="HIGH",
                occurred_at=base + timedelta(minutes=idx),
            )
        )
    df = _load_events_df("sagd-demo-01", hours=24, end=base + timedelta(hours=1))
    assert compute_chattering_tags(df, min_repeats_30m=2) == []

    # Clear first Pressure instance promptly (10s) and check simulate_what_if uses instance_id membership
    ingest_validated_event(
        AlarmEventInput(
            source_event_id="chat-sep-clr",
            site_id="sagd-demo-01",
            asset_id="P-204",
            console_id="CONSOLE-EVAP",
            tag_name="CHAT-SEP",
            alarm_type="Pressure",
            state="CLEARED",
            priority="HIGH",
            occurred_at=base + timedelta(seconds=10),
        )
    )
    sim = simulate_what_if(
        "sagd-demo-01",
        suppress_chattering_window_minutes=0,
        min_on_delay_seconds=30,
        exclude_tags=[],
        hours=24,
        end=base + timedelta(hours=1),
    )
    assert sim["unmatched_events"] == 0
    assert sim["events_suppressed"] >= 1


def test_p1_002_canonical_alarm_metadata_isolates_reused_tags_and_sites(
    tmp_path: Path, monkeypatch
) -> None:
    import secrets
    from fastapi.testclient import TestClient
    from backend.app.config import settings
    from backend.app.main import app
    from backend.services.alarm_lifecycle import canonical_alarm_id

    db_path = tmp_path / "p1_002.db"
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

        with get_conn(site_id="sagd-demo-01") as db:
            for asset, console, atype, sop in (
                ("P-204", "CONSOLE-EVAP", "Pressure", "SOP-P204-PRESS"),
                ("B-102", "CONSOLE-UTIL", "Temperature", "SOP-B102-TEMP"),
            ):
                cid = canonical_alarm_id(
                    "sagd-demo-01", asset, console, "SHARED-META", atype
                )
                db.execute(
                    """INSERT INTO alarm_tags
                       (canonical_alarm_id, tag_name, site_id, asset_id, console_id, alarm_type, default_priority, description, sop_reference)
                       VALUES (:p0, 'SHARED-META', 'sagd-demo-01', :p1, :p2, :p3, 'HIGH', :p4, :p4)""",
                    (cid, asset, console, atype, sop),
                )

        ev1 = client.post(
            "/api/v1/events",
            json={
                "source_event_id": "meta-1",
                "site_id": "sagd-demo-01",
                "asset_id": "P-204",
                "console_id": "CONSOLE-EVAP",
                "tag_name": "SHARED-META",
                "alarm_type": "Pressure",
                "state": "ACTIVE",
                "priority": "HIGH",
                "occurred_at": "2026-06-01T10:00:00+00:00",
            },
        ).json()["event"]["event_id"]
        ev2 = client.post(
            "/api/v1/events",
            json={
                "source_event_id": "meta-2",
                "site_id": "sagd-demo-01",
                "asset_id": "B-102",
                "console_id": "CONSOLE-UTIL",
                "tag_name": "SHARED-META",
                "alarm_type": "Temperature",
                "state": "ACTIVE",
                "priority": "HIGH",
                "occurred_at": "2026-06-01T10:01:00+00:00",
            },
        ).json()["event"]["event_id"]

        d1 = client.get(f"/api/v1/alarms/{ev1}").json()
        d2 = client.get(f"/api/v1/alarms/{ev2}").json()
        assert d1["tag_metadata"]["sop_reference"] == "SOP-P204-PRESS"
        assert d2["tag_metadata"]["sop_reference"] == "SOP-B102-TEMP"


def test_p1_004_list_alarms_repeat_count_uses_canonical_instances(
    tmp_path: Path, monkeypatch
) -> None:
    import secrets
    from fastapi.testclient import TestClient
    from backend.app.config import settings
    from backend.app.main import app

    db_path = tmp_path / "p1_004.db"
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

        for idx, (asset, console, atype, state, ts) in enumerate(
            (
                (
                    "P-204",
                    "CONSOLE-EVAP",
                    "Pressure",
                    "ACTIVE",
                    "2026-06-02T10:00:00+00:00",
                ),
                (
                    "P-204",
                    "CONSOLE-EVAP",
                    "Pressure",
                    "ACTIVE",
                    "2026-06-02T10:01:00+00:00",
                ),
                (
                    "B-102",
                    "CONSOLE-UTIL",
                    "Temperature",
                    "ACTIVE",
                    "2026-06-02T10:02:00+00:00",
                ),
                (
                    "P-204",
                    "CONSOLE-EVAP",
                    "Pressure",
                    "CLEARED",
                    "2026-06-02T10:03:00+00:00",
                ),
                (
                    "P-204",
                    "CONSOLE-EVAP",
                    "Pressure",
                    "ACTIVE",
                    "2026-06-02T10:04:00+00:00",
                ),
            )
        ):
            r = client.post(
                "/api/v1/events",
                json={
                    "source_event_id": f"rec-{idx}",
                    "site_id": "sagd-demo-01",
                    "asset_id": asset,
                    "console_id": console,
                    "tag_name": "SHARED-REC",
                    "alarm_type": atype,
                    "state": state,
                    "priority": "HIGH",
                    "occurred_at": ts,
                },
            )
            assert r.status_code == 200

        items = client.get("/api/v1/alarms?limit=100").json()["items"]
        rec_items = [x for x in items if x["tag_name"] == "SHARED-REC"]
        # Ordered newest first: 10:04 (2nd P-204 instance -> repeat_count=1), 10:02 (B-102 -> 0), 10:01 (1st P-204 instance -> 0)
        by_ts = {x["occurred_at"]: x["repeat_count"] for x in rec_items}
        assert by_ts["2026-06-02T10:04:00+00:00"] == 1
        assert by_ts["2026-06-02T10:02:00+00:00"] == 0
        assert by_ts["2026-06-02T10:01:00+00:00"] == 0


def test_p1_005_handover_and_approval_notifications_deduplicate(
    tmp_path: Path, monkeypatch
) -> None:
    from backend.services.ingestion import notify
    from backend.services.notifications import notification_key

    _setup_db(tmp_path, monkeypatch)
    with get_conn(site_id="sagd-demo-01") as db:
        for _ in range(2):
            notify(
                db,
                "sagd-demo-01",
                "HANDOVER",
                "Handover awaiting review · admin",
                dedup_key=notification_key("sagd-demo-01", "HANDOVER", "rep-1"),
            )
            notify(
                db,
                "sagd-demo-01",
                "APPROVAL",
                "Review requested · PI-204A",
                dedup_key=notification_key("sagd-demo-01", "APPROVAL", "req-1"),
            )
        cnt = db.execute(
            "SELECT COUNT(*) AS n FROM notifications WHERE site_id='sagd-demo-01' AND category IN ('HANDOVER','APPROVAL')"
        ).fetchone()["n"]
        assert cnt == 2


def test_p1_004_repeat_count_distinguishes_null_from_empty_string(
    tmp_path: Path, monkeypatch
) -> None:
    import secrets
    import uuid
    from fastapi.testclient import TestClient
    from backend.app.config import settings
    from backend.app.main import app
    from backend.services.alarm_lifecycle import canonical_alarm_id

    db_path = tmp_path / "p1_004_null_vs_empty.db"
    pw = secrets.token_urlsafe(16)
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setattr(settings, "ENVIRONMENT", "SIMULATION")
    monkeypatch.setattr(settings, "SEED", True)
    monkeypatch.setattr(settings, "DEMO_PASSWORD", pw)

    with TestClient(app) as client:
        client.get("/api/v1/auth/csrf")
        client.headers["X-CSRF-Token"] = client.cookies["drishya_csrf"]
        client.post("/api/v1/auth/login", json={"username": "admin", "password": pw})

        now = datetime.now(timezone.utc)
        e_null_1 = str(uuid.uuid4())
        e_null_2 = str(uuid.uuid4())
        e_empty_1 = str(uuid.uuid4())
        ts_1 = (now + timedelta(minutes=1)).isoformat()
        ts_2 = (now + timedelta(minutes=2)).isoformat()
        ts_3 = (now + timedelta(minutes=3)).isoformat()
        cid_null = canonical_alarm_id(
            "sagd-demo-01", None, None, "NULL-VS-EMPTY", "Pressure"
        )
        cid_empty = canonical_alarm_id(
            "sagd-demo-01", "", "", "NULL-VS-EMPTY", "Pressure"
        )

        with get_conn(site_id="sagd-demo-01") as db:
            for eid, src, asset, console, atype, ts in (
                (e_null_1, "nve-1", None, None, "Pressure", ts_1),
                (e_null_2, "nve-2", None, None, "Pressure", ts_3),
                (e_empty_1, "nve-3", "", "", "Pressure", ts_2),
            ):
                db.execute(
                    """INSERT INTO alarm_events
                       (event_id, site_id, source_event_id, asset_id, console_id, tag_name, alarm_type, state, priority, message, occurred_at, received_at, provenance, raw_payload)
                       VALUES (:p0, 'sagd-demo-01', :p1, :p2, :p3, 'NULL-VS-EMPTY', :p4, 'ACTIVE', 'HIGH', 'Msg', :p5, :p5, 'TEST', '{}')""",
                    (eid, src, asset, console, atype, ts),
                )
            for iid, cid, asset, console, atype, eid, act_ts, clr_ts in (
                (
                    str(uuid.uuid4()),
                    cid_null,
                    None,
                    None,
                    "Pressure",
                    e_null_1,
                    ts_1,
                    ts_2,
                ),
                (
                    str(uuid.uuid4()),
                    cid_null,
                    None,
                    None,
                    "Pressure",
                    e_null_2,
                    ts_3,
                    None,
                ),
                (
                    str(uuid.uuid4()),
                    cid_empty,
                    "",
                    "",
                    "Pressure",
                    e_empty_1,
                    ts_2,
                    None,
                ),
            ):
                db.execute(
                    """INSERT INTO alarm_instances
                       (instance_id, canonical_alarm_id, site_id, asset_id, console_id, tag_name, alarm_type, activation_event_id, activated_at, cleared_at)
                       VALUES (:p0, :p1, 'sagd-demo-01', :p2, :p3, 'NULL-VS-EMPTY', :p4, :p5, :p6, :p7)""",
                    (iid, cid, asset, console, atype, eid, act_ts, clr_ts),
                )

        items = client.get("/api/v1/alarms?limit=100").json()["items"]
        by_id = {x["alarm_id"]: x["repeat_count"] for x in items}
        assert by_id[e_null_1] == 0
        assert by_id[e_empty_1] == 0
        assert by_id[e_null_2] == 1


def test_0014_sqlite_downgrade_schema_parity_and_zero_warnings(
    tmp_path: Path, monkeypatch
) -> None:
    import warnings
    import sqlalchemy as sa
    from alembic import command
    from alembic.config import Config
    from sqlalchemy.exc import SAWarning
    from backend.app.config import ROOT_DIR, settings
    from backend.core.database import database_engine
    from backend.services.alarm_lifecycle import canonical_alarm_id

    fresh_db = tmp_path / "fresh.db"
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{fresh_db}")
    monkeypatch.setattr(settings, "ENVIRONMENT", "SIMULATION")
    monkeypatch.setattr(settings, "SEED", False)
    with warnings.catch_warnings(record=True) as rec:
        warnings.simplefilter("always", SAWarning)
        init_database()
    assert not [w for w in rec if issubclass(w.category, SAWarning)]

    # Seed two sites with the same tag_name -> downgrade to 0013 must succeed & keep both
    with get_conn() as db:
        now_iso = datetime.now(timezone.utc).isoformat()
        for site in ("site-a", "site-b"):
            db.execute(
                "INSERT INTO sites(site_id, name, region, timezone, environment, created_at) VALUES (:p0, :p0, 'W', 'UTC', 'SIMULATION', :p1)",
                (site, now_iso),
            )
            cid = canonical_alarm_id(site, None, None, "DUP-TAG", "Pressure")
            db.execute(
                "INSERT INTO alarm_tags(canonical_alarm_id, tag_name, site_id, alarm_type, default_priority) VALUES (:p0, 'DUP-TAG', :p1, 'Pressure', 'HIGH')",
                (cid, site),
            )

    cfg = Config()
    cfg.set_main_option("script_location", str(ROOT_DIR / "alembic"))
    engine = database_engine(f"sqlite:///{fresh_db}")
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        with warnings.catch_warnings(record=True) as rec_down:
            warnings.simplefilter("always", SAWarning)
            command.downgrade(cfg, "0013_alarm_identity_v2")
        assert not [w for w in rec_down if issubclass(w.category, SAWarning)]
        insp = sa.inspect(conn)
        assert set(insp.get_pk_constraint("alarm_tags")["constrained_columns"]) == {
            "site_id",
            "tag_name",
        }
        assert (
            conn.execute(sa.text("SELECT COUNT(*) FROM alarm_tags")).scalar_one() == 2
        )

        # Upgrade back to 0014 without SAWarnings
        with warnings.catch_warnings(record=True) as rec_up:
            warnings.simplefilter("always", SAWarning)
            command.upgrade(cfg, "head")
        assert not [w for w in rec_up if issubclass(w.category, SAWarning)]
        insp2 = sa.inspect(conn)
        assert insp2.get_pk_constraint("alarm_tags")["constrained_columns"] == [
            "canonical_alarm_id"
        ]

        # Same (site_id, tag_name) with two canonical identities refuses downgrade without data loss
        cid2 = canonical_alarm_id("site-a", None, "C2", "DUP-TAG", "Temperature")
        conn.execute(
            sa.text(
                "INSERT INTO alarm_tags(canonical_alarm_id, tag_name, site_id, console_id, alarm_type, default_priority) VALUES (:cid, 'DUP-TAG', 'site-a', 'C2', 'Temperature', 'HIGH')"
            ),
            {"cid": cid2},
        )
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        try:
            command.downgrade(cfg, "0013_alarm_identity_v2")
            raise AssertionError(
                "Expected RuntimeError on same-(site_id, tag_name) collision"
            )
        except RuntimeError:
            pass
    with engine.connect() as conn:
        assert (
            conn.execute(sa.text("SELECT COUNT(*) FROM alarm_tags")).scalar_one() == 3
        )


def test_notify_dedup_semantics_across_categories_and_incident_transitions(
    tmp_path: Path, monkeypatch
) -> None:
    import secrets
    from fastapi.testclient import TestClient
    from backend.app.config import settings
    from backend.app.main import app
    from backend.services.ingestion import notify
    from backend.services.notifications import notification_key

    db_path = tmp_path / "notify_semantics.db"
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

        # Distinct incident transitions create distinct notifications; identical retry deduplicates
        inc = client.post(
            "/api/v1/incidents",
            json={
                "site_id": "sagd-demo-01",
                "title": "Pump Trip",
                "severity": "HIGH",
                "event_ids": [],
            },
        ).json()
        inc_id = inc["incident_id"]
        client.patch(
            f"/api/v1/incidents/{inc_id}",
            json={"status": "INVESTIGATING", "assigned_to": "engineer"},
        ).raise_for_status()
        client.patch(
            f"/api/v1/incidents/{inc_id}",
            json={"status": "INVESTIGATING", "assigned_to": "engineer"},
        ).raise_for_status()
        client.patch(
            f"/api/v1/incidents/{inc_id}",
            json={"status": "OPEN", "assigned_to": "engineer"},
        ).raise_for_status()

        notifs = client.get("/api/v1/notifications?limit=50").json()["items"]
        inc_notifs = [
            n
            for n in notifs
            if n["category"] == "INCIDENT" and "Pump Trip" in n["message"]
        ]
        assert len(inc_notifs) == 3

    # Different consoles flooding in same minute & different identities chattering in same minute do not collide
    with get_conn(site_id="sagd-demo-01") as db:
        notify(
            db,
            "sagd-demo-01",
            "FLOOD",
            "C1 flood",
            "HIGH",
            dedup_key=notification_key("sagd-demo-01", "FLOOD", "C1:2026-06-01T10:00"),
        )
        notify(
            db,
            "sagd-demo-01",
            "FLOOD",
            "C2 flood",
            "HIGH",
            dedup_key=notification_key("sagd-demo-01", "FLOOD", "C2:2026-06-01T10:00"),
        )
        flood_cnt = db.execute(
            "SELECT COUNT(*) AS n FROM notifications WHERE site_id='sagd-demo-01' AND category='FLOOD'"
        ).fetchone()["n"]
        assert flood_cnt >= 2
