from __future__ import annotations

import secrets
from pathlib import Path

from fastapi.testclient import TestClient

PASSWORD = secrets.token_urlsafe(24)


def _client(tmp_path: Path) -> TestClient:
    from backend.app.config import settings

    settings.DATABASE_URL = f"sqlite:///{tmp_path / 'notifications.db'}"
    settings.REDIS_URL = None
    settings.ENVIRONMENT = "SIMULATION"
    settings.SEED = True
    settings.DEMO_PASSWORD = PASSWORD
    from backend.app.main import app

    return TestClient(app)


def _login(client: TestClient) -> None:
    client.get("/api/v1/auth/csrf")
    response = client.post(
        "/api/v1/auth/login",
        headers={"X-CSRF-Token": client.cookies["drishya_csrf"]},
        json={"username": "admin", "password": PASSWORD},
    )
    assert response.status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies["drishya_csrf"]


def _event(
    source_id: str, *, tag: str = "P-101", priority: str = "CRITICAL", minute: int = 0
):
    return {
        "source_event_id": source_id,
        "site_id": "sagd-demo-01",
        "tag_name": tag,
        "alarm_type": "Pressure",
        "state": "ACTIVE",
        "priority": priority,
        "occurred_at": f"2026-01-01T00:{minute:02d}:00+00:00",
    }


def test_alarm_notification_is_durable_deduplicated_and_keeps_inbox_content(tmp_path):
    from backend.core.database import get_conn

    with _client(tmp_path) as client:
        _login(client)
        event = _event("notification-alarm-1")
        first = client.post("/api/v1/events", json=event)
        duplicate = client.post("/api/v1/events", json=event)
        assert first.status_code == 200
        assert duplicate.json()["status"] == "DUPLICATE_IGNORED"

        with get_conn(site_id="sagd-demo-01") as db:
            deliveries = db.execute(
                "SELECT delivery_id,category,recipient,status,inbox_category,priority,message,resource_type,resource_id FROM notification_deliveries"
            ).fetchall()
            inbox = db.execute(
                "SELECT category,priority,message,recipient_username FROM notifications"
            ).fetchall()
            audits = db.execute(
                "SELECT action FROM audit_logs WHERE resource_type='notification_delivery'"
            ).fetchall()

        assert len(deliveries) == 3
        assert {row["category"] for row in deliveries} == {"CRITICAL_ALARM"}
        assert {row["recipient"] for row in deliveries} == {
            "admin",
            "engineer",
            "operator",
        }
        assert {row["status"] for row in deliveries} == {"PENDING"}
        assert inbox == []
        assert all(row["inbox_category"] == "ALARM" for row in deliveries)
        assert all(row["priority"] == "CRITICAL" for row in deliveries)
        assert all(row["message"] == "P-101 · CRITICAL" for row in deliveries)
        assert all(row["resource_type"] == "alarm_event" for row in deliveries)
        assert all(row["message"] == "P-101 · CRITICAL" for row in inbox)
        assert len(audits) == len(deliveries)

        from backend.services.notifications import deliver_inbox_batch

        assert deliver_inbox_batch("sagd-demo-01") == 3
        assert deliver_inbox_batch("sagd-demo-01") == 0
        with get_conn(site_id="sagd-demo-01") as db:
            assert (
                db.execute("SELECT COUNT(*) AS n FROM notifications").fetchone()["n"]
                == 3
            )
            assert (
                db.execute(
                    "SELECT COUNT(*) AS n FROM notification_deliveries WHERE status='DELIVERED'"
                ).fetchone()["n"]
                == 3
            )
            assert {
                row["message"]
                for row in db.execute("SELECT message FROM notifications").fetchall()
            } == {"P-101 · CRITICAL"}


def test_flood_and_chattering_notices_use_durable_pipeline(tmp_path):
    from backend.core.database import get_conn

    with _client(tmp_path) as client:
        _login(client)
        for minute in range(10):
            result = client.post(
                "/api/v1/events",
                json=_event(
                    f"notification-flood-{minute}",
                    priority="MEDIUM",
                    minute=minute,
                ),
            )
            assert result.status_code == 200
        with get_conn(site_id="sagd-demo-01") as db:
            deliveries = db.execute(
                "SELECT category,recipient FROM notification_deliveries"
            ).fetchall()
            inbox_categories = db.execute(
                "SELECT category FROM notifications"
            ).fetchall()

        counts = {}
        for row in deliveries:
            counts[row["category"]] = counts.get(row["category"], 0) + 1
        assert counts == {"FLOOD": 3, "CHATTERING": 3}
        assert inbox_categories == []
        from backend.services.notifications import deliver_inbox_batch

        assert deliver_inbox_batch("sagd-demo-01") == 6
        with get_conn(site_id="sagd-demo-01") as db:
            delivered = db.execute(
                "SELECT category,priority,message FROM notifications"
            ).fetchall()
        assert len(delivered) == 6
        assert {row["category"] for row in delivered} == {"FLOOD", "CHATTERING"}


def test_notification_routing_uses_member_role_and_rejects_untrusted_area(tmp_path):
    from backend.core.database import get_conn

    with _client(tmp_path) as client:
        _login(client)
        route = client.post(
            "/api/v1/notification-routes",
            json={"category": "CRITICAL_ALARM", "role_name": "operator"},
        )
        assert route.status_code == 200
        unsupported = client.post(
            "/api/v1/notification-routes",
            json={"category": "CRITICAL_ALARM", "area": "Evaporator"},
        )
        assert unsupported.status_code == 422
        for recipient, expected in (("operator", 1), ("admin", 0)):
            response = client.post(
                "/api/v1/notification-routes/test",
                json={"category": "CRITICAL_ALARM", "recipient": recipient},
            )
            assert response.status_code == 200
            assert len(response.json()["routes"]) == expected

        result = client.post("/api/v1/events", json=_event("notification-routed-alarm"))
        assert result.status_code == 200
        with get_conn(site_id="sagd-demo-01") as db:
            deliveries = db.execute(
                "SELECT recipient,route_id FROM notification_deliveries"
            ).fetchall()
        assert len(deliveries) == 1
        assert deliveries[0]["recipient"] == "operator"
        assert deliveries[0]["route_id"] == route.json()["route_id"]


def test_legacy_area_route_falls_back_within_site_instead_of_dropping_alarm(tmp_path):
    from backend.core.database import get_conn

    with _client(tmp_path) as client:
        _login(client)
        with get_conn(site_id="sagd-demo-01") as db:
            db.execute(
                """INSERT INTO notification_routes
                   (route_id,site_id,category,area,active,created_by,created_at)
                   VALUES (:p0,:p1,'CRITICAL_ALARM','Evaporator',TRUE,'admin','2026-01-01')""",
                (secrets.token_hex(16), "sagd-demo-01"),
            )

        response = client.post("/api/v1/events", json=_event("legacy-area-route-alarm"))
        assert response.status_code == 200, response.text
        with get_conn(site_id="sagd-demo-01") as db:
            deliveries = db.execute(
                "SELECT recipient,route_id FROM notification_deliveries"
            ).fetchall()
            fallback_audit = db.execute(
                """SELECT details FROM audit_logs
                   WHERE action='NOTIFICATION_UNTRUSTED_ROUTE_FALLBACK'"""
            ).fetchall()
        assert {row["recipient"] for row in deliveries} == {
            "admin",
            "engineer",
            "operator",
        }
        assert all(row["route_id"] is None for row in deliveries)
        assert len(fallback_audit) == 1


def test_enqueue_api_requires_an_inbox_message(tmp_path):
    with _client(tmp_path) as client:
        _login(client)
        response = client.post(
            "/api/v1/notifications/enqueue",
            json={
                "category": "INFORMATIONAL",
                "entity_id": "one",
                "recipient": "admin",
                "inbox_category": "INFORMATIONAL",
                "priority": "MEDIUM",
            },
        )
        assert response.status_code == 422


def test_worker_retries_instead_of_acknowledging_a_mismatched_existing_inbox_row(
    tmp_path,
):
    from backend.core.database import get_conn
    from backend.services.governance import notification_enqueue
    from backend.services.notifications import deliver_inbox_batch

    with _client(tmp_path) as client:
        _login(client)
        with get_conn(site_id="sagd-demo-01") as db:
            queued = notification_enqueue(
                db,
                "sagd-demo-01",
                "INFORMATIONAL",
                "conflict-event",
                "admin",
                inbox_category="INFORMATIONAL",
                priority="MEDIUM",
                message="Stored delivery payload",
            )
            db.execute(
                """INSERT INTO notifications
                   (notification_id,site_id,category,priority,message,recipient_username,created_at)
                   VALUES (:p0,:p1,'INFORMATIONAL','MEDIUM','Different row','admin','2026-01-01')""",
                (queued["delivery_id"], "sagd-demo-01"),
            )
        assert deliver_inbox_batch("sagd-demo-01") == 0
        with get_conn(site_id="sagd-demo-01") as db:
            delivery = db.execute(
                "SELECT status FROM notification_deliveries WHERE delivery_id=:p0",
                (queued["delivery_id"],),
            ).fetchone()
            inbox = db.execute(
                "SELECT message FROM notifications WHERE notification_id=:p0",
                (queued["delivery_id"],),
            ).fetchone()
        assert delivery["status"] == "RETRY"
        assert inbox["message"] == "Different row"
