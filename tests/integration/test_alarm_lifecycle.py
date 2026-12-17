"""Alarm lifecycle and acknowledgement integration tests (DR-007, DR-008)."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app.config import settings
from backend.app.main import app
from backend.core.database import database_engine, get_conn
from backend.services.alarm_lifecycle import canonical_alarm_id

SITE = "sagd-demo-01"
PASSWORD = secrets.token_urlsafe(24)


def login(client, name="operator", password=PASSWORD):
    client.get("/api/v1/auth/csrf")
    client.headers["X-CSRF-Token"] = client.cookies["drishya_csrf"]
    response = client.post(
        "/api/v1/auth/login", json={"username": name, "password": password}
    )
    client.headers["X-CSRF-Token"] = client.cookies["drishya_csrf"]
    return response


@pytest.fixture
def client(tmp_path, monkeypatch):
    for key, value in dict(
        DATABASE_URL="sqlite:///" + str(tmp_path / "lifecycle.db"),
        ENVIRONMENT="SIMULATION",
        SEED=True,
        DEMO_PASSWORD=PASSWORD,
        REDIS_URL=None,
    ).items():
        monkeypatch.setattr(settings, key, value)
    with TestClient(app) as c:
        yield c
    database_engine(settings.DATABASE_URL).dispose()


def _stamp(minutes_ago: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).isoformat()


def _event(client, site, source_id, state, minutes_ago, tag="TT-900", asset="A-900"):
    response = client.post(
        f"/api/v1/events?site_id={site}",
        json={
            "site_id": site,
            "source_event_id": source_id,
            "tag_name": tag,
            "alarm_type": "Pressure",
            "asset_id": asset,
            "console_id": "CONSOLE-TEST",
            "state": state,
            "priority": "HIGH",
            "occurred_at": _stamp(minutes_ago),
        },
    )
    response.raise_for_status()
    return response.json()["event"]["event_id"]


def _instances(site):
    with get_conn() as db:
        return [
            dict(row)
            for row in db.execute(
                "SELECT * FROM alarm_instances WHERE site_id=:p0 ORDER BY activated_at",
                (site,),
            ).fetchall()
        ]


def test_canonical_identity_separates_assets_and_sites():
    base = canonical_alarm_id(SITE, "A-1", "C", "T", "Pressure")
    assert base != canonical_alarm_id(SITE, "A-2", "C", "T", "Pressure")
    assert base != canonical_alarm_id("other", "A-1", "C", "T", "Pressure")
    assert base == canonical_alarm_id(SITE, "A-1", "C", "T", "Pressure")
    assert canonical_alarm_id(SITE, "A|1", "C", "T", "Pressure") != canonical_alarm_id(
        SITE, "A", "1|C", "T", "Pressure"
    )


def test_activation_clearance_and_acknowledgement(client):
    assert login(client, "admin").is_success

    activation = _event(client, SITE, "life-1", "ACTIVE", 30)
    first = client.post(f"/api/v1/alarms/{activation}/acknowledge")
    assert first.status_code == 200
    instance_id = first.json()["activation_instance_id"]
    assert len(_instances(SITE)) >= 1

    # Duplicate acknowledgement must not overwrite the first actor.
    duplicate = client.post(f"/api/v1/alarms/{activation}/acknowledge")
    assert duplicate.status_code == 409

    _event(client, SITE, "life-1-clear", "CLEARED", 20)
    cleared = [i for i in _instances(SITE) if i["instance_id"] == instance_id][0]
    assert cleared["cleared_at"] is not None

    # A cleared activation can no longer be acknowledged.
    assert client.post(f"/api/v1/alarms/{activation}/acknowledge").status_code == 409

    # Reactivation opens a separate instance with its own acknowledgement.
    reopened = _event(client, SITE, "life-2", "ACTIVE", 10)
    detail = client.get(f"/api/v1/alarms/{reopened}").json()["activation"]
    assert detail["instance_id"] != instance_id
    assert detail["cleared_at"] is None
    assert client.post(f"/api/v1/alarms/{reopened}/acknowledge").status_code == 200
    instances = [i for i in _instances(SITE) if i["tag_name"] == "TT-900"]
    assert len(instances) == 2
    assert [i["cleared_at"] is None for i in instances] == [False, True]


def test_repeated_active_does_not_open_a_new_instance(client):
    assert login(client, "admin").is_success
    first = _event(client, SITE, "repeat-1", "ACTIVE", 25)
    second = _event(client, SITE, "repeat-2", "ACTIVE", 20)
    open_for_tag = [i for i in _instances(SITE) if i["tag_name"] == "TT-900"]
    assert len(open_for_tag) == 1
    # A repeated ACTIVE acknowledges the current activation, not a new one.
    assert client.post(f"/api/v1/alarms/{first}/acknowledge").status_code == 200
    assert client.post(f"/api/v1/alarms/{second}/acknowledge").status_code == 409


def test_reused_tag_on_another_asset_is_a_different_activation(client):
    assert login(client, "admin").is_success
    first = _event(client, SITE, "asset-1", "ACTIVE", 15, asset="A-900")
    second = _event(client, SITE, "asset-2", "ACTIVE", 14, asset="A-901")
    assert client.post(f"/api/v1/alarms/{first}/acknowledge").status_code == 200
    other = client.get(f"/api/v1/alarms/{second}").json()["activation"]
    assert other["acknowledged_at"] is None
    assert (
        other["canonical_alarm_id"]
        != client.get(f"/api/v1/alarms/{first}").json()["activation"][
            "canonical_alarm_id"
        ]
    )


def test_delayed_clearance_does_not_close_newer_activation(client):
    assert login(client, "admin").is_success
    _event(client, SITE, "late-1", "ACTIVE", 30)
    _event(client, SITE, "late-2", "CLEARED", 20)
    _event(client, SITE, "late-3", "ACTIVE", 10)
    # A clearance for the older activation arrives after the new one started.
    _event(client, SITE, "late-4", "CLEARED", 20)
    instances = [i for i in _instances(SITE) if i["tag_name"] == "TT-900"]
    assert len(instances) == 2
    assert instances[0]["cleared_at"] is not None
    assert instances[1]["cleared_at"] is None


def test_acknowledgement_never_falls_back_to_a_newer_activation(client):
    assert login(client, "admin").is_success
    first = _event(client, SITE, "fallback-1", "ACTIVE", 30)
    repeat = _event(client, SITE, "fallback-2", "ACTIVE", 25)
    _event(client, SITE, "fallback-3", "CLEARED", 20)
    newer = _event(client, SITE, "fallback-4", "ACTIVE", 10)
    # The repeat belongs to the closed activation; it must not acknowledge the
    # activation that opened later.
    assert client.post(f"/api/v1/alarms/{repeat}/acknowledge").status_code == 409
    newer_activation = client.get(f"/api/v1/alarms/{newer}").json()["activation"]
    assert newer_activation["acknowledged_at"] is None
    assert newer_activation["can_acknowledge"] is True
    # The original activation event still resolves to its own instance.
    first_activation = client.get(f"/api/v1/alarms/{first}").json()["activation"]
    assert first_activation["instance_id"] == older_instance_id(client, repeat)


def older_instance_id(client, event_id):
    with get_conn() as db:
        row = db.execute(
            """SELECT instance_id FROM alarm_instance_events
               WHERE site_id=:p0 AND event_id=:p1""",
            (SITE, event_id),
        ).fetchone()
    return row["instance_id"]


def test_one_open_activation_per_canonical_alarm(client):
    assert login(client, "admin").is_success
    for index in range(6):
        _event(client, SITE, f"burst-{index}", "ACTIVE", 20 - index)
    with get_conn() as db:
        duplicates = db.execute(
            """SELECT site_id, canonical_alarm_id, COUNT(*) AS n
               FROM alarm_instances WHERE cleared_at IS NULL
               GROUP BY site_id, canonical_alarm_id HAVING COUNT(*) > 1"""
        ).fetchall()
        memberships = db.execute(
            "SELECT COUNT(*) AS n FROM alarm_instance_events WHERE site_id=:p0",
            (SITE,),
        ).fetchone()["n"]
    assert duplicates == []
    assert memberships > 0


def test_drift_endpoint_returns_model_health(client):
    assert login(client, "admin").is_success
    response = client.get("/api/v1/models/drift")
    assert response.status_code == 200
    body = response.json()
    assert body["site_id"] == SITE
    assert "verified_outcome_samples" in body
    assert body["drift_status"] == "MODEL_DISABLED"
    assert body["operational_forecasting_enabled"] is False


def test_cross_site_acknowledgement_is_rejected(client):
    assert login(client, "admin").is_success
    client.post(
        "/api/v1/sites", json={"code": "iso", "name": "Isolated"}
    ).raise_for_status()
    foreign = _event(client, SITE, "cross-1", "ACTIVE", 5)
    assert (
        client.post(f"/api/v1/alarms/{foreign}/acknowledge?site_id=iso").status_code
        == 404
    )
    assert client.get(f"/api/v1/alarms/{foreign}?site_id=iso").status_code == 404
    assert (
        client.post(f"/api/v1/alarms/{foreign}/acknowledge?site_id={SITE}").status_code
        == 200
    )


def test_unresolved_queue_paginates_instance_priority_and_keeps_acknowledged(client):
    assert login(client, "admin").is_success
    critical = client.post(
        "/api/v1/events",
        json={
            "site_id": SITE,
            "source_event_id": "queue-critical",
            "tag_name": "QUEUE-TEST",
            "alarm_type": "Pressure",
            "asset_id": "queue-asset",
            "state": "ACTIVE",
            "priority": "CRITICAL",
            "occurred_at": _stamp(75),
        },
    )
    critical.raise_for_status()
    item_id = critical.json()["event"]["event_id"]
    assert client.post(f"/api/v1/alarms/{item_id}/acknowledge").is_success
    first = client.get("/api/v1/alarms/unresolved?limit=1")
    assert first.is_success, first.text
    payload = first.json()
    assert payload["next_offset"] == 1
    assert payload["total_unresolved"] >= 2
    assert payload["total_critical"] >= 1
    assert payload["total_unacknowledged"] < payload["total_unresolved"]
    assert payload["items"][0]["alarm_id"] == item_id
    assert payload["items"][0]["acknowledged_at"] is not None
    second = client.get("/api/v1/alarms/unresolved?limit=1&offset=1").json()
    assert second["items"][0]["instance_id"] != payload["items"][0]["instance_id"]
    assert second["total_unresolved"] == payload["total_unresolved"]
    assert (
        client.get("/api/v1/alarms/unresolved?site_id=another-site").status_code == 403
    )


def test_performance_summary_counts_real_fields_and_rolling_peaks(client):
    assert login(client, "admin").is_success
    with get_conn() as db:
        db.execute(
            "UPDATE alarm_events SET occurred_at='2020-01-01T00:00:00+00:00' WHERE site_id=:p0",
            (SITE,),
        )
        before = datetime.now(timezone.utc) - timedelta(minutes=30)
        boundary = before.replace(
            minute=(before.minute // 10) * 10, second=0, microsecond=0
        )
        for n, offset, source, state in [
            (1, -1, "valid", "ACTIVE"),
            (2, 1, "", "ACTIVE"),
            (3, 2, "clear", "CLEARED"),
        ]:
            stamp = (boundary + timedelta(minutes=offset)).isoformat()
            db.execute(
                """INSERT INTO alarm_events
                   (event_id,source_event_id,site_id,tag_name,alarm_type,priority,state,occurred_at,received_at,provenance,raw_payload)
                   VALUES (:p0,:p1,:p2,'fixture','Pressure','HIGH',:p3,:p4,:p4,'SIMULATION','{}')""",
                (str(n), source, SITE, state, stamp),
            )
    response = client.get("/api/v1/analysis/performance/summary?hours=1")
    assert response.is_success, response.text
    result = response.json()
    assert result["event_count"] == 2
    assert result["peak_alarm_rate_10m"] == 2
    assert result["data_completeness"] == 0.5
