import base64
import hashlib
import time

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from backend.app.config import settings
from backend.app.main import app
from backend.core.database import database_engine, get_conn, init_database
from backend.core.security import verify_password
from backend.services.ingestion import replay

SITE = "sagd-demo-01"
PASSWORD = "isolated-test-123"


def login(c, name="admin", password=PASSWORD):
    c.get("/api/v1/auth/csrf")
    c.headers["X-CSRF-Token"] = c.cookies["drishya_csrf"]
    r = c.post("/api/v1/auth/login", json={"username": name, "password": password})
    c.headers["X-CSRF-Token"] = c.cookies["drishya_csrf"]
    return r


@pytest.fixture
def client(tmp_path, monkeypatch):
    for key, val in dict(
        DATABASE_URL="sqlite:///" + str(tmp_path / "isolated.db"),
        ENVIRONMENT="SIMULATION",
        SEED=True,
        DEMO_PASSWORD=PASSWORD,
        REDIS_URL=None,
    ).items():
        monkeypatch.setattr(settings, key, val)
    with TestClient(app) as c:
        yield c
    database_engine(settings.DATABASE_URL).dispose()


def test_session_lifecycle(client):
    c = client
    assert (
        c.get("/api/v1/events", headers={"X-Drishya-Role": "admin"}).status_code == 401
    )
    assert c.post("/api/v1/auth/login", json={}).status_code == 403
    assert login(c).status_code == 200
    old = c.cookies["drishya_session"]
    assert (
        c.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "bad"}).status_code
        == 403
    )
    assert (
        c.post(
            "/api/v1/auth/logout", headers={"Origin": "https://example.invalid"}
        ).status_code
        == 403
    )
    assert c.post("/api/v1/auth/logout").status_code == 200
    c.cookies.set("drishya_session", old)
    assert c.get("/api/v1/auth/me").status_code == 401
    payload = jwt.decode(old, settings.AUTH_SECRET, algorithms=["HS256"])
    c.cookies.set(
        "drishya_session",
        jwt.encode(
            dict(payload, exp=int(time.time()) - 1),
            settings.AUTH_SECRET,
            algorithm="HS256",
        ),
    )
    assert c.get("/api/v1/auth/me").status_code == 401


def test_lockout_and_reset(client):
    for _ in range(5):
        assert login(client, "operator", "wrong").status_code == 401
    assert login(client, "operator").status_code == 401
    assert login(client).status_code == 200
    body = {
        "username": "operator",
        "password": "new-password-for-test",
        "role": "operator",
    }
    assert client.post("/api/v1/auth/users", json=body).is_success
    assert login(client, "operator", body["password"]).is_success
    assert client.get("/api/v1/audit-logs").status_code == 403
    assert client.get("/metrics").status_code == 403
    assert client.post(
        "/api/v1/auth/password",
        json={"current_password": body["password"], "password": PASSWORD},
    ).is_success
    assert login(client, "operator").is_success


def test_isolation(client):
    c = client
    login(c)
    assert c.post("/api/v1/sites", json={"code": "two", "name": "Plant B"}).is_success
    uid = c.get("/api/v1/events").json()["items"][0]["event_id"]
    incident = c.get("/api/v1/incidents").json()["items"][0]["incident_id"]
    assert c.get("/api/v1/events?site_id=two").json()["total"] == 0
    for path in ["events/" + uid, "alarms/" + uid, "assets/P-204/relationships"]:
        assert c.get("/api/v1/" + path + "?site_id=two").status_code == 404
    assert (
        c.post("/api/v1/alarms/" + uid + "/acknowledge?site_id=two").status_code == 404
    )
    assert (
        c.patch(
            "/api/v1/incidents/" + incident + "?site_id=two", json={"status": "CLOSED"}
        ).status_code
        == 404
    )
    assert (
        c.post(
            "/api/v1/incidents",
            json={"site_id": "two", "title": "Cross site", "event_ids": [uid]},
        ).status_code
        == 404
    )
    assert c.get("/api/v1/metrics/overview?site_id=two").json()["timeline"] == []
    login(c, "operator")
    assert c.get("/api/v1/events?site_id=two").status_code == 403
    assert (
        c.post(
            "/api/v1/investigations", json={"site_id": "two", "question": "P-204"}
        ).status_code
        == 403
    )
    assert (
        c.post(
            "/api/v1/events/csv?site_id=two",
            content="site_id\ntwo",
            headers={"Content-Type": "text/csv"},
        ).status_code
        == 403
    )


def test_csv_and_cursor(client):
    login(client)
    cursor = replay(SITE, 0)[-1]["seq"]
    csv = "source_event_id,occurred_at,state,priority,alarm_type,tag_name\nabc,2025-01-01T05:30:00+05:30,ACTIVE,CRITICAL,Heat,H4\ndef,bad,X,LOW,Heat,H5"
    for status in ["INGESTED", "DUPLICATE_IGNORED"]:
        result = client.post(
            "/api/v1/events/csv", content=csv, headers={"Content-Type": "text/csv"}
        ).json()["items"]
        assert [r["status"] for r in result] == [status, "QUARANTINED"]
    rows = replay(SITE, cursor)
    assert len(rows) == 1 and rows[0]["occurred_at"] == "2025-01-01T00:00:00+00:00"
    database_engine(settings.DATABASE_URL).dispose()
    assert (
        replay(SITE, cursor) == rows
        and not replay(SITE, rows[0]["seq"])
        and not replay("other", 0)
    )
    notifications = client.get("/api/v1/notifications").json()["items"]
    assert client.post(
        "/api/v1/notifications/" + notifications[0]["notification_id"] + "/read"
    ).is_success
    assert client.get("/api/v1/notifications").json()["items"][0]["seen"]


def test_knowledge_and_handover(client):
    c = client
    login(c)

    def ask(q):
        return c.post(
            "/api/v1/investigations", json={"site_id": SITE, "question": q}
        ).json()

    assert ask("Unknown asset ZZ-9999")["citations"] == []
    doc = c.post(
        "/api/v1/documents",
        json={"title": "ZY-700 manual", "content": "Offline assessment."},
    ).json()
    r = ask("ZY-700")
    assert r["citations"][0]["reference_id"].startswith(doc["document_id"])
    assert (
        c.get("/api/v1/investigations").json()["items"][0]["citations"]
        == r["citations"]
    )
    with get_conn() as db:
        db.execute(
            "UPDATE investigations SET citations='[{}]' WHERE investigation_id=:p0",
            (r["investigation_id"],),
        )
    archived = c.get("/api/v1/investigations").json()["items"][0]
    assert archived["citations"] == [] and "unavailable" in archived["answer"]
    proposal = c.post(
        "/api/v1/rationalization",
        json={
            "site_id": SITE,
            "tag_name": "PI-204A",
            "current_priority": "HIGH",
            "proposed_priority": "HIGH",
            "justification": "Review activations",
        },
    ).json()
    assert (
        c.patch(
            "/api/v1/rationalization/" + proposal["request_id"],
            json={"status": "APPROVED"},
        ).status_code
        == 409
    )
    assert c.get("/api/v1/reports/shift/export").is_success
    assert c.post("/api/v1/simulations/what-if", json={"site_id": SITE}).json()[
        "is_simulation"
    ]
    uid = c.post("/api/v1/handovers").json()["report_id"]
    path = "/api/v1/handovers/" + uid + "/approve"
    assert c.post(path).status_code == 409
    login(c, "engineer")
    assert c.post(path).is_success
    assert c.get("/api/v1/handovers").json()["items"][0]["approved_by"] == "engineer"


def test_upgrade_and_rehash(tmp_path, monkeypatch):
    url = "sqlite:///" + str(tmp_path / "legacy.db")
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    monkeypatch.setattr(settings, "SEED", False)
    monkeypatch.setattr(settings, "REDIS_URL", None)
    salt = b"legacy"
    hashed = "$".join(
        base64.b64encode(x).decode()
        for x in [salt, hashlib.pbkdf2_hmac("sha256", PASSWORD.encode(), salt, 100000)]
    )
    with database_engine(url).begin() as db:
        db.exec_driver_sql(
            "CREATE TABLE users(user_id TEXT PRIMARY KEY,username TEXT UNIQUE,role_name TEXT,password_hash TEXT,is_active INTEGER,created_at TEXT,full_name TEXT)"
        )
        db.exec_driver_sql(
            "INSERT INTO users VALUES('u','old','operator',?,1,'2024','Legacy')",
            (hashed,),
        )
        db.exec_driver_sql(
            "CREATE TABLE sites(site_id TEXT PRIMARY KEY,name TEXT,region TEXT,timezone TEXT,environment TEXT,created_at TEXT)"
        )
        db.exec_driver_sql(
            "INSERT INTO sites VALUES('old','Existing',NULL,'UTC','TEST','2024')"
        )
    init_database()
    with TestClient(app) as c:
        assert login(c, "old").json()["user"]["site_id"] == "old"
    with get_conn() as db:
        pwd = db.execute("SELECT password_hash FROM users").fetchone()["password_hash"]
        assert pwd.startswith("$argon2id$") and verify_password(PASSWORD, pwd)
    with pytest.raises(IntegrityError):
        with get_conn() as db:
            db.execute("DELETE FROM audit_logs")
    database_engine(url).dispose()


def test_limit(client, monkeypatch):
    login(client)
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MIN", 1)
    assert client.get("/api/v1/events").status_code == 429


def test_midnight_and_site_policy(client):
    from datetime import datetime, timedelta, timezone

    login(client)
    assert client.post(
        "/api/v1/policies", json={"console_id": "NIGHT", "entry": 3, "exit_count": 1}
    ).is_success
    midnight = datetime.now(timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    ) - timedelta(days=1)
    for i, delta in enumerate([-2, -1, 0, 1, -1440]):
        assert client.post(
            "/api/v1/events",
            json=dict(
                site_id=SITE,
                source_event_id=f"night-{i}",
                tag_name="N",
                alarm_type="Level",
                state="ACTIVE",
                console_id="NIGHT",
                occurred_at=(midnight + timedelta(minutes=delta)).isoformat(),
            ),
        ).is_success
    timeline = client.get("/api/v1/metrics/overview?hours=72").json()["timeline"]
    assert {midnight.isoformat(), (midnight - timedelta(days=1)).isoformat()}.issubset(
        {x["time"] for x in timeline}
    )
    floods = client.get("/api/v1/metrics/floods?hours=72").json()["flood_windows"]
    assert any(f["console_id"] == "NIGHT" and f["peak_10m_rate"] == 4 for f in floods)


def test_all_private_routes_require_session(client):
    api = client.get("/openapi.json").json()["paths"]
    for path, methods in api.items():
        if path.startswith("/health/") or path in [
            "/api/v1/auth/login",
            "/api/v1/auth/csrf",
        ]:
            continue
        for method in methods:
            assert client.request(method, path).status_code == 401, path


def test_state_carries_between_shifts(client):
    from datetime import datetime, timedelta, timezone

    assert login(client).is_success
    site = "NIGHT"
    assert client.post(
        "/api/v1/sites", json={"name": "Night shift", "code": site}
    ).is_success
    endpoint = "?site_id=" + site

    def create(state, hours):
        event = dict(
            site_id=site,
            source_event_id=state,
            state=state,
            priority="CRITICAL",
            tag_name="PRESS-22",
            alarm_type="Pressure",
            asset_id="A-22",
            occurred_at=(
                datetime.now(timezone.utc) - timedelta(hours=hours)
            ).isoformat(),
        )
        return client.post("/api/v1/events" + endpoint, json=event).json()["event"][
            "event_id"
        ]

    uid = create("ACTIVE", 36)
    ack = f"/api/v1/alarms/{uid}/acknowledge" + endpoint
    assert client.post(ack).status_code == 200
    assert client.post(ack).status_code == 409

    def overview():
        return client.get("/api/v1/metrics/overview" + endpoint + "&hours=8").json()

    assert overview()["activations"] == 0
    assert overview()["kpis"]["critical_alarms"] == 1
    report = client.get("/api/v1/reports/shift" + endpoint).json()
    assert report["unresolved_alarms"][0]["tag_name"] == "PRESS-22"
    assert report["review_actions"][0]["count"] == 1
    create("CLEARED", 1)
    assert overview()["kpis"]["active_alarms"] == 0
    assert client.get("/api/v1/predictions/equipment" + endpoint).json()["items"] == []
    client.post("/api/v1/events/simulate?tag_name=PI-204A&count=3").raise_for_status()
    trend = client.get("/api/v1/predictions/equipment").json()
    assert any(r["asset_id"] == "P-204" and r["recent"] >= 3 for r in trend["items"])
    assert trend["operational_prediction"] is False


def test_report_jobs(client, monkeypatch):
    from backend.api.routes import workspace

    assert login(client).is_success
    url = "/api/v1/handovers/jobs"
    job = client.post(url).json()["job_id"]
    assert client.get(url + "/" + job).json()["status"] == "COMPLETED"
    assert client.get("/api/v1/handovers").json()["items"][0]["report_id"] == job

    def fail(*args):
        raise ValueError("synthetic test failure")

    monkeypatch.setattr(workspace, "build_shift_report", fail)
    bad = client.post(url).json()["job_id"]
    assert client.get(url + "/" + bad).json()["status"] == "FAILED"
    assert client.get("/api/v1/system").json()["report_jobs"] == {
        "COMPLETED": 1,
        "FAILED": 1,
    }
    client.post(
        "/api/v1/sites", json={"name": "Other site", "code": "OTHER"}
    ).raise_for_status()
    assert client.get(url + "/" + job + "?site_id=OTHER").status_code == 404
