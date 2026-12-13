"""Integration and end-to-end tests for FastAPI SQLAlchemy backend, auth, CSRF, site isolation, and workflows."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


def _make_client(tmp_path: Path) -> TestClient:
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp_path / 'test_drishya.db'}"
    os.environ["DRISHYA_ENV"] = "SIMULATION"
    os.environ["DRISHYA_SEED_DEMO_ACCOUNTS"] = "true"
    os.environ["DRISHYA_ALLOW_DEMO_HEADER"] = "false"
    from backend.app.main import app
    from backend.core.database import init_database

    init_database()
    return TestClient(app)


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    return {"X-CSRF-Token": data["csrf_token"]}


def test_health_auth_csrf_site_isolation_and_e2e_workflow(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        # 1. Health & metrics
        assert client.get("/health/live").status_code == 200
        ready = client.get("/health/ready")
        assert ready.status_code == 200
        assert ready.json()["database"] == "connected"

        # 2. Unauthenticated access rejected
        assert client.get("/api/v1/events?site_id=sagd-demo-01").status_code == 401
        assert client.post("/api/v1/events", json={}).status_code == 401

        # 3. Login as operator -> cookie + CSRF enforcement
        op_headers = _login(client, "operator", "operator123")

        # Cross-site isolation: operator only has access to sagd-demo-01
        assert client.get("/api/v1/events?site_id=refinery-west-02").status_code == 403

        # Missing CSRF header on cookie-authenticated POST -> 403
        no_csrf = client.post(
            "/api/v1/events",
            json={
                "source_event_id": "bad-csrf",
                "site_id": "sagd-demo-01",
                "tag_name": "PI-204A",
                "alarm_type": "Pressure",
                "state": "ACTIVE",
                "occurred_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        assert no_csrf.status_code == 403

        # 4. Invalid event gets quarantined (missing timezone -> 422)
        bad_resp = client.post(
            "/api/v1/events",
            headers=op_headers,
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

        # 5. Canonical idempotent ingestion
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
        r1 = client.post("/api/v1/events", headers=op_headers, json=good_payload)
        assert r1.status_code == 200
        assert r1.json()["status"] == "INGESTED"
        event_id = r1.json()["event"]["event_id"]

        r2 = client.post("/api/v1/events", headers=op_headers, json=good_payload)
        assert r2.status_code == 200
        assert r2.json()["status"] == "DUPLICATE_IGNORED"

        # 6. Simulate burst & verify overview/bad-actors/floods
        sim = client.post("/api/v1/events/simulate?site_id=sagd-demo-01&tag_name=PI-204A&count=3", headers=op_headers)
        assert sim.status_code == 200
        overview = client.get("/api/v1/metrics/overview?site_id=sagd-demo-01&hours=24")
        assert overview.status_code == 200
        assert overview.json()["kpis"]["active_alarms"] >= 1
        assert "risk_assessment" in overview.json()

        bad_actors = client.get("/api/v1/metrics/bad-actors?site_id=sagd-demo-01&hours=24")
        assert bad_actors.status_code == 200
        assert len(bad_actors.json()["bad_actors"]) >= 1

        # 7. Predictions (chattering + next-alarm + anomalies)
        chat_pred = client.post(
            "/api/v1/predictions/chattering",
            headers=op_headers,
            json={"site_id": "sagd-demo-01", "tag_name": "PI-204A", "asset_id": "P-204", "console_id": "CONSOLE-EVAP"},
        )
        assert chat_pred.status_code == 200
        assert "confidence" in chat_pred.json()

        seq_pred = client.get("/api/v1/predictions/next-alarm?current_alarm_type=Pressure")
        assert seq_pred.status_code == 200
        assert len(seq_pred.json()["top_k"]) >= 1

        anom = client.get("/api/v1/predictions/anomalies?site_id=sagd-demo-01")
        assert anom.status_code == 200

        # 8. Plant Memory Graph, Digital Twin & RAG Copilot
        graph = client.get("/api/v1/assets/graph?site_id=sagd-demo-01")
        assert graph.status_code == 200
        assert len(graph.json()["nodes"]) >= 5

        twin = client.get("/api/v1/assets/P-204/intelligence")
        assert twin.status_code == 200
        assert twin.json()["asset"]["asset_id"] == "P-204"

        inv = client.post(
            "/api/v1/investigations",
            headers=op_headers,
            json={"site_id": "sagd-demo-01", "question": "Why is PI-204A alarming on P-204?"},
        )
        assert inv.status_code == 200
        assert len(inv.json()["citations"]) >= 1
        assert inv.json()["status"] == "ANSWERED"

        # Unrelated question must NOT fabricate incident citations
        inv_empty = client.post(
            "/api/v1/investigations",
            headers=op_headers,
            json={"site_id": "sagd-demo-01", "question": "Explain quantum turbine flux capacitor xz999"},
        )
        assert inv_empty.status_code == 200
        assert inv_empty.json()["status"] == "INSUFFICIENT_EVIDENCE"
        assert inv_empty.json()["citations"] == []

        # 9. Acknowledge alarm, submit feedback, notifications
        ack = client.post(f"/api/v1/alarms/{event_id}/acknowledge", headers=op_headers)
        assert ack.status_code == 200
        assert ack.json()["status"] == "ACKNOWLEDGED"

        fb = client.post(
            "/api/v1/feedback",
            headers=op_headers,
            json={
                "site_id": "sagd-demo-01",
                "target_type": "PREDICTION",
                "target_id": "PI-204A",
                "feedback_category": "PREDICTION_CORRECT",
            },
        )
        assert fb.status_code == 200

        notifs = client.get("/api/v1/notifications?site_id=sagd-demo-01")
        assert notifs.status_code == 200

        # Operator cannot view audit logs or propose rationalization
        assert client.get("/api/v1/audit-logs").status_code == 403
        assert (
            client.post(
                "/api/v1/rationalization",
                headers=op_headers,
                json={
                    "site_id": "sagd-demo-01",
                    "tag_name": "TI-305C",
                    "current_priority": "MEDIUM",
                    "proposed_priority": "LOW",
                    "justification": "Operator should not be allowed to propose.",
                },
            ).status_code
            == 403
        )

        # 10. Engineer proposes rationalization & approves shift handover; Admin approves rationalization & reads audit logs
        eng_headers = _login(client, "engineer", "engineer123")
        prop = client.post(
            "/api/v1/rationalization",
            headers=eng_headers,
            json={
                "site_id": "sagd-demo-01",
                "tag_name": "TI-305C",
                "current_priority": "MEDIUM",
                "proposed_priority": "LOW",
                "justification": "Reduce nuisance drift alarm burden.",
            },
        )
        assert prop.status_code == 200
        req_id = prop.json()["request_id"]

        handover = client.post(
            "/api/v1/reports/shift/approve?site_id=sagd-demo-01",
            headers=eng_headers,
            json={"shift_name": "Day Shift (06:00-14:00)", "hours": 8},
        )
        assert handover.status_code == 200
        assert handover.json()["status"] == "APPROVED"

        # Engineer cannot approve rationalization -> 403
        assert (
            client.patch(
                f"/api/v1/rationalization/{req_id}",
                headers=eng_headers,
                json={"status": "APPROVED"},
            ).status_code
            == 403
        )

        adm_headers = _login(client, "admin", "admin123")
        approve = client.patch(
            f"/api/v1/rationalization/{req_id}",
            headers=adm_headers,
            json={"status": "APPROVED", "review_note": "Approved in MOC review"},
        )
        assert approve.status_code == 200
        assert approve.json()["status"] == "APPROVED"

        audits = client.get("/api/v1/audit-logs?limit=10")
        assert audits.status_code == 200
        assert len(audits.json()["items"]) >= 3

        # 11. Logout revokes session token
        logout_resp = client.post("/api/v1/auth/logout", headers=adm_headers)
        assert logout_resp.status_code == 200
        assert client.get("/api/v1/auth/me").status_code == 401


def test_production_startup_rejects_unsafe_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("DRISHYA_ENV", "PRODUCTION")
    monkeypatch.setenv("AUTH_SECRET", "change-me-in-production")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'bad.db'}")
    from backend.app.config import settings

    with pytest.raises(RuntimeError, match="Unsafe AUTH_SECRET"):
        settings.validate_startup()
