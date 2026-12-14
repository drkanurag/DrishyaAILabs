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
                "SELECT delivery_id,category,recipient,status FROM notification_deliveries"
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
        assert len(inbox) == len(deliveries)
        assert all(row["message"] == "P-101 · CRITICAL" for row in inbox)
        assert {row["category"] for row in inbox} == {"ALARM"}
        assert {row["recipient_username"] for row in inbox} == {
            "admin",
            "engineer",
            "operator",
        }
        assert len(audits) == len(deliveries)

        from backend.services.notifications import deliver_inbox_batch

        assert deliver_inbox_batch("sagd-demo-01") == 3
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
        assert len(inbox_categories) == 6
