"""Integration and end-to-end tests for FastAPI backend, ingestion, RBAC, and operational workflow."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient


TEST_PASSWORD = secrets.token_urlsafe(24)


def _make_client(tmp_path: Path) -> TestClient:
    from backend.app.config import settings

    settings.DATABASE_URL = f"sqlite:///{tmp_path / 'test_drishya.db'}"
    settings.REDIS_URL = None
    settings.ENVIRONMENT = "SIMULATION"
    settings.ALLOW_EPHEMERAL_SECRET = True
    settings.SEED = True
    settings.DEMO_PASSWORD = TEST_PASSWORD
    from backend.app.main import app

    return TestClient(app)


def login(client, role):
    client.get("/api/v1/auth/csrf")
    client.headers["X-CSRF-Token"] = client.cookies["drishya_csrf"]
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"username": role, "password": TEST_PASSWORD},
        ).status_code
        == 200
    )
    client.headers["X-CSRF-Token"] = client.cookies["drishya_csrf"]


def test_twin_snapshot_requires_authentication(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        response = client.get(
            "/api/v1/assets/twin?site_id=sagd-demo-01&limit=24&offset=0"
        )
        assert response.status_code == 401


def test_health_and_rbac_and_e2e_workflow(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        # 1. Health checks
        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").status_code == 200

        login(client, "engineer")
        # 2. Invalid event gets quarantined (missing timezone -> 422)
        bad_resp = client.post(
            "/api/v1/events",
            json={
                "source_event_id": "bad-1",
                "site_id": "sagd-demo-01",
                "tag_name": "PI-204A",
                "alarm_type": "Pressure",
                "state": "ACTIVE",
                "occurred_at": "2026-01-01T12:00:00",  # naive timestamp
            },
        )
        assert bad_resp.status_code == 422
        assert bad_resp.json()["detail"]["status"] == "QUARANTINED"

        # 3. Canonical idempotent ingestion
        good_payload = {
            "source_event_id": "e2e-evt-001",
            "site_id": "sagd-demo-01",
            "asset_id": "P-204",
            "console_id": "CONSOLE-EVAP",
            "tag_name": "PI-204A",
            "alarm_type": "Pressure",
            "state": "ACTIVE",
            "priority": "HIGH",
            "message": "E2E pressure spike",
            "occurred_at": datetime.now(timezone.utc).isoformat(),
        }
        r1 = client.post("/api/v1/events", json=good_payload)
        assert r1.status_code == 200
        assert r1.json()["status"] == "INGESTED"
        event_id = r1.json()["event"]["event_id"]

        # Duplicate ignored
        r2 = client.post("/api/v1/events", json=good_payload)
        assert r2.status_code == 200
        assert r2.json()["status"] == "DUPLICATE_IGNORED"

        # 4. Simulate burst & verify overview/bad-actors/floods recalculate
        sim = client.post(
            "/api/v1/events/simulate?site_id=sagd-demo-01&tag_name=PI-204A&count=3"
        )
        assert sim.status_code == 200
        overview = client.get("/api/v1/metrics/overview?site_id=sagd-demo-01&hours=24")
        assert overview.status_code == 200
        assert overview.json()["kpis"]["active_alarms"] >= 1

        bad_actors = client.get(
            "/api/v1/metrics/bad-actors?site_id=sagd-demo-01&hours=24"
        )
        assert bad_actors.status_code == 200
        assert len(bad_actors.json()["bad_actors"]) >= 1

        # 5. Predictions (chattering + next-alarm)
        chat_pred = client.post(
            "/api/v1/predictions/chattering",
            json={
                "site_id": "sagd-demo-01",
                "tag_name": "PI-204A",
                "asset_id": "P-204",
                "console_id": "CONSOLE-EVAP",
            },
        )
        assert chat_pred.status_code == 200
        assert "confidence" in chat_pred.json()

        seq_pred = client.get(
            "/api/v1/predictions/next-alarm?current_alarm_type=Pressure"
        )
        assert seq_pred.status_code == 200
        assert len(seq_pred.json()["top_k"]) >= 1

        # 6. Plant Memory Graph & AI Copilot
        graph = client.get("/api/v1/assets/graph?site_id=sagd-demo-01")
        assert graph.status_code == 200
        assert len(graph.json()["nodes"]) >= 5

        twin = client.get("/api/v1/assets/twin?site_id=sagd-demo-01&limit=24&offset=0")
        assert twin.status_code == 200
        twin_body = twin.json()
        assert twin_body["site_id"] == "sagd-demo-01"
        assert twin_body["total"] >= 1
        assert all(asset["active_count"] >= 0 for asset in twin_body["assets"])
        assert (
            client.get("/api/v1/assets/twin?site_id=sagd-demo-01&limit=49").status_code
            == 422
        )

        inv = client.post(
            "/api/v1/investigations",
            json={
                "site_id": "sagd-demo-01",
                "question": "Why is PI-204A alarming on P-204?",
            },
        )
        assert inv.status_code == 200
        assert len(inv.json()["citations"]) >= 1

        # 7. Acknowledge alarm, submit feedback, check audit log
        ack = client.post(f"/api/v1/alarms/{event_id}/acknowledge")
        assert ack.status_code == 200
        assert ack.json()["status"] == "ACKNOWLEDGED"

        fb = client.post(
            "/api/v1/feedback",
            json={
                "site_id": "sagd-demo-01",
                "target_type": "PREDICTION",
                "target_id": "PI-204A",
                "feedback_category": "PREDICTION_CORRECT",
            },
        )
        assert fb.status_code == 200

        # 8. RBAC check: operator cannot approve rationalization, admin can
        prop = client.post(
            "/api/v1/rationalization",
            headers={"X-Drishya-Role": "engineer"},
            json={
                "site_id": "sagd-demo-01",
                "tag_name": "PI-204A",
                "current_priority": "HIGH",
                "proposed_priority": "HIGH (15s On-Delay)",
                "justification": "Reduce chattering nuisance alarms",
            },
        )
        assert prop.status_code == 200
        req_id = prop.json()["request_id"]

        login(client, "operator")
        denied = client.patch(
            f"/api/v1/rationalization/{req_id}",
            headers={"X-Drishya-Role": "operator"},
            json={"status": "APPROVED"},
        )
        assert denied.status_code == 403

        login(client, "admin")
        approved = client.patch(
            f"/api/v1/rationalization/{req_id}",
            headers={"X-Drishya-Role": "admin"},
            json={"status": "APPROVED"},
        )
        assert approved.status_code == 200
        assert approved.json()["status"] == "APPROVED"

        audits = client.get("/api/v1/audit-logs?limit=20")
        assert audits.status_code == 200
        assert len(audits.json()["items"]) >= 2
