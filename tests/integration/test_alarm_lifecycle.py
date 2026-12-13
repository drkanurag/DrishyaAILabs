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
    with pytest.raises(ValueError):
        canonical_alarm_id(SITE, "A|1", "C", "T", "Pressure")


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
