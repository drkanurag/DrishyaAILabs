import base64
import hashlib
import time

import secrets
import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from backend.app.config import settings
from backend.app.main import app
from backend.core.database import database_engine, get_conn, init_database
from backend.core.security import verify_password
from backend.services.ingestion import replay
from backend.services.notifications import deliver_inbox_batch

SITE = "sagd-demo-01"
PASSWORD = secrets.token_urlsafe(24)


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


def test_authorized_site_timezone(client):
    result = login(client)
    assert result.status_code == 200
    assert result.json()["user"]["sites"][0]["timezone"] == "UTC"

    for configured, expected in (
        ("America/Edmonton", "America/Edmonton"),
        ("Invalid/Timezone", None),
    ):
        with get_conn() as db:
            db.execute(
                "UPDATE sites SET timezone=:p0 WHERE site_id=:p1",
                (configured, SITE),
            )
        response = client.get("/api/v1/auth/me", params={"site_id": SITE})
        assert response.status_code == 200
        assert response.json()["sites"][0]["timezone"] == expected


def test_lockout_and_reset(client):
    for _ in range(5):
        assert login(client, "operator", "wrong").status_code == 401
    assert login(client, "operator").status_code == 401
    assert login(client).status_code == 200
    body = {
        "username": "operator",
        "password": secrets.token_urlsafe(24),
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
    assert deliver_inbox_batch(SITE) >= 1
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
    legacy = c.post(
        "/api/v1/documents",
        json={
            "title": "ZY-700 legacy manual",
            "content": "Unverified legacy attachment.",
        },
    )
    assert legacy.is_success and ask("ZY-700")["citations"] == []
    doc = c.post(
        "/api/v1/sop-documents",
        json={
            "document_id": "ZY-700",
            "title": "ZY-700 manual",
            "version": "1",
            "doc_type": "SOP",
            "evidence_text": "ZY-700 is offline pending inspection.",
            "equipment_ids": ["ZY-700"],
        },
    )
    doc.raise_for_status()
    c.post(
        "/api/v1/auth/users",
        json={
            "username": "reviewer",
            "password": PASSWORD,
            "role": "admin",
        },
    ).raise_for_status()
    login(c, "reviewer").raise_for_status()
    c.post(
        "/api/v1/sop-documents/" + doc.json()["record_id"] + "/approve"
    ).raise_for_status()
    login(c).raise_for_status()
    r = ask("ZY-700")
    assert r["citations"][0]["reference_id"] == doc.json()["record_id"]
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
    client.get("/api/v1/events").raise_for_status()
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
    with get_conn(site_id=site) as db:
        db.execute(
            "UPDATE alarm_events SET priority=:p0 WHERE event_id=:p1 AND site_id=:p2",
            (" critical ", uid, site),
        )
    queue = client.get("/api/v1/alarms/unresolved" + endpoint).json()
    assert queue["total_unresolved"] == queue["total_critical"] == 1
    assert queue["items"][0]["priority"] == "CRITICAL"
    assert queue["total_unacknowledged"] == 0

    def overview():
        return client.get("/api/v1/metrics/overview" + endpoint + "&hours=8").json()

    assert overview()["activations"] == 0
    assert overview()["kpis"]["critical_alarms"] == 1
    cadence = client.get("/api/v1/metrics/chattering" + endpoint).json()
    assert cadence["rule"]["window_minutes"] == 30
    assert cadence["rule"]["min_repetitions"] == 2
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
    diagnostics = client.get("/api/v1/system").json()["job_diagnostics"]
    assert diagnostics["reports"] == {"queued": 0, "running": 0, "failed": 1}
    assert diagnostics["datasets"] == {"queued": 0, "running": 0, "failed": 0}
    client.post(
        "/api/v1/sites", json={"name": "Other site", "code": "OTHER"}
    ).raise_for_status()
    assert client.get(url + "/" + job + "?site_id=OTHER").status_code == 404
    other = client.get("/api/v1/system?site_id=OTHER").json()["job_diagnostics"]
    assert other["reports"] == {"queued": 0, "running": 0, "failed": 0}


def test_site_roles_and_review(client):
    c = client
    login(c)
    c.post("/api/v1/sites", json={"code": "west", "name": "West"}).raise_for_status()
    access = {"username": "operator", "target_site": "west", "role": "engineer"}
    path = "/api/v1/auth/membership"
    c.post(path, json=access).raise_for_status()
    c.post(
        "/api/v1/auth/review-policy?site_id=west", json={"engineer_review": True}
    ).raise_for_status()
    proposal = c.post(
        "/api/v1/rationalization?site_id=west",
        json={
            "site_id": "west",
            "tag_name": "ABC",
            "current_priority": "HIGH",
            "proposed_priority": "LOW",
            "justification": "Review workload",
        },
    ).json()
    login(c, "operator")
    assert c.get("/api/v1/auth/me").json()["role"] == "operator"
    west = c.get("/api/v1/auth/me?site_id=west").json()
    assert west["role"] == "engineer" and west["engineer_review"]
    assert c.post(path, json=access).status_code == 403
    c.patch(
        "/api/v1/rationalization/" + proposal["request_id"] + "?site_id=west",
        json={"status": "APPROVED"},
    ).raise_for_status()
    login(c)
    c.post(path, json=dict(access, role="revoke")).raise_for_status()
    login(c, "operator")
    assert c.get("/api/v1/auth/me?site_id=west").status_code == 403
    init_database()
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from backend.app.config import ROOT_DIR

    config = Config()
    config.set_main_option("script_location", str(ROOT_DIR / "alembic"))
    expected = set(ScriptDirectory.from_config(config).get_heads())
    with get_conn() as db:
        assert {
            row["version_num"]
            for row in db.execute("SELECT version_num FROM alembic_version")
        } == expected


def test_recover_expired_claim_once(client):
    from backend.api.routes.workspace import recover_reports, run_report

    user = login(client).json()["user"]
    with get_conn() as db:
        db.execute(
            "INSERT INTO refresh_jobs(job_id,site_id,status,hours,user_id,lease_until,claim,created_at) VALUES('abandoned',:p0,'RUNNING',8,:p1,1,'expired','2026-01-01')",
            (SITE, user["user_id"]),
        )
    recover_reports()
    run_report("abandoned", SITE)
    assert (
        client.get("/api/v1/handovers/jobs/abandoned").json()["status"] == "COMPLETED"
    )
    assert len(client.get("/api/v1/handovers").json()["items"]) == 1


def test_select_and_restore_experiment(client):
    path = "/api/v1/models/sequence"

    def choose(v):
        return client.post(
            path, json={"version": v, "reason": "Compare historical versions"}
        )

    login(client, "operator")
    assert choose("2.1.0").status_code == 403
    login(client)
    assert choose("99").status_code == 422
    for v in ("2.1.0", None, "2.0.0"):
        assert choose(v).json() == {"version": v, "operational": False}
        result = client.get(
            "/api/v1/predictions/next-alarm?current_alarm_type=Pressure"
        )
        if v:
            assert result.json()["model_version"] == v
        else:
            assert result.status_code == 409
    assert len(client.get("/api/v1/models/registry").json()["history"]) == 3


def test_provider_cannot_add_sources(client, monkeypatch):
    from backend.services import copilot_service as service

    login(client)
    monkeypatch.setenv("DRISHYA_RAG_URL", "https://test.invalid")
    monkeypatch.setenv("DRISHYA_RAG_KEY", "test-only")

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"citation_ids": ["INCIDENT:made-up"]}

    monkeypatch.setattr(service.httpx, "post", lambda *args, **kwargs: Response())
    answer = client.post(
        "/api/v1/investigations", json={"site_id": SITE, "question": "Why PI-204A?"}
    ).json()
    assert answer["status"] == "LLM_UNAVAILABLE" and answer["citations"]
    assert all("made-up" not in item["source_id"] for item in answer["citations"])
    wrong = client.post(
        "/api/v1/investigations",
        json={"site_id": SITE, "question": "Why repeated ZZ-9999?"},
    ).json()
    assert wrong["status"] == "INSUFFICIENT_EVIDENCE" and not wrong["citations"]


def test_grouping_and_search_are_scoped(client):
    login(client)
    assert client.get("/api/v1/search?q=PI-204").json()["items"]
    client.post(
        "/api/v1/sites", json={"code": "GROUP", "name": "Grouping lab"}
    ).raise_for_status()
    assert not client.get("/api/v1/search?q=PI-204&site_id=GROUP").json()["items"]
    for i, priority in enumerate(("LOW", "LOW", "HIGH")):
        client.post(
            "/api/v1/events",
            json=dict(
                site_id="GROUP",
                source_event_id=str(i),
                tag_name="T" + str(i),
                asset_id="A",
                console_id="C",
                alarm_type="Test",
                priority=priority,
                state="ACTIVE",
                occurred_at=f"2023-05-01T12:00:0{i}Z",
            ),
        ).raise_for_status()
    scenario = client.post(
        "/api/v1/simulations/what-if",
        json=dict(
            site_id="GROUP",
            group_seconds=10,
            baseline_seconds=60,
            proposed_seconds=30,
            end="2023-05-01T12:03:00Z",
        ),
    ).json()
    assert scenario["grouped"] == 1
    assert scenario["priorities_after"] == {"LOW": 1, "HIGH": 1}
    assert (
        scenario["handling_minutes_before"],
        scenario["handling_minutes_after"],
    ) == (3, 1)
    assert client.get("/api/v1/events?site_id=GROUP").json()["total"] == 3


def test_muted_notifications_and_unsupported_category(client):
    login(client)
    client.post("/api/v1/preferences", json=["ALARM"]).raise_for_status()
    client.post("/api/v1/events/simulate?tag_name=PI-204A").raise_for_status()
    assert all(
        n["category"] != "ALARM" or n["priority"] == "CRITICAL"
        for n in client.get("/api/v1/notifications").json()["items"]
    )
    assert (
        client.get(
            "/api/v1/predictions/next-alarm?current_alarm_type=Others"
        ).status_code
        == 400
    )


def test_incident_links_and_neighbor_timing(client):
    login(client)
    details = client.get("/api/v1/assets/P-204/relationships").json()
    pairs = details["first_activations"]
    assert len(pairs) == 2
    for pair in pairs:
        source = pair["source_event"]
        target = pair["target_event"]
        assert source and target and pair["lag_seconds"] is not None
        event = source["event_id"]
        case = client.post(
            "/api/v1/incidents",
            json=dict(site_id=SITE, title="Review order", event_ids=[event]),
        ).json()
        alarm = client.get("/api/v1/alarms/" + event).json()
        assert case["incident_id"] in {i["incident_id"] for i in alarm["incidents"]}
        assert alarm["alarm"]["asset_id"] == pair["source"]


def test_failed_report_retries_and_completes_once(client, monkeypatch):
    from backend.api.routes import workspace

    original = workspace.persist_report
    calls = []

    def once_failing(*args, **kwargs):
        calls.append(args[2])
        if len(calls) == 1:
            raise RuntimeError("transient fixture error")
        return original(*args, **kwargs)

    monkeypatch.setattr(workspace, "persist_report", once_failing)
    login(client)
    response = client.post("/api/v1/handovers/jobs")
    assert response.status_code == 202
    job_id = response.json()["job_id"]
    path = f"/api/v1/handovers/jobs/{job_id}"
    assert client.get(path).json()["status"] == "QUEUED"
    with get_conn() as db:
        db.execute("UPDATE refresh_jobs SET lease_until=1 WHERE job_id=:p0", (job_id,))
    workspace.recover_reports()
    workspace.recover_reports()
    assert client.get(path).json()["status"] == "COMPLETED"
    assert client.get(path).json()["attempts"] == 2
    assert calls == [job_id, job_id]


def test_analytics_separates_reused_tag_across_assets(client):
    from datetime import datetime, timedelta, timezone

    assert login(client).is_success
    site = "MULTI"
    assert client.post("/api/v1/sites", json={"name": "Multi", "code": site}).is_success
    now = datetime.now(timezone.utc)

    def add(asset, state, minutes):
        response = client.post(
            f"/api/v1/events?site_id={site}",
            json=dict(
                site_id=site,
                source_event_id=f"{asset}-{state}-{minutes}",
                state=state,
                priority="CRITICAL",
                tag_name="SHARED",
                alarm_type="Pressure",
                asset_id=asset,
                occurred_at=(now - timedelta(minutes=minutes)).isoformat(),
            ),
        )
        response.raise_for_status()
        return response.json()["event"]["event_id"]

    first = add("A", "ACTIVE", 65)
    other = add("B", "ACTIVE", 15)
    repeated = add("A", "ACTIVE", 10)
    listed = client.get(f"/api/v1/alarms?site_id={site}").json()["items"]
    repetitions = {row["alarm_id"]: row["repeat_count"] for row in listed}
    assert repetitions == {first: 1, repeated: 1, other: 0}
    assert client.post(f"/api/v1/alarms/{first}/acknowledge?site_id={site}").is_success
    overview = f"/api/v1/metrics/overview?site_id={site}&hours=1"
    assert client.get(overview).json()["kpis"]["active_alarms"] == 2
    report = client.get(f"/api/v1/reports/shift?site_id={site}").json()
    assert {r["asset_id"] for r in report["unresolved_alarms"]} == {"A", "B"}
    assert (
        sum(r["acknowledged_at"] is not None for r in report["unresolved_alarms"]) == 1
    )
    add("A", "CLEARED", 5)
    assert client.get(overview).json()["kpis"]["active_alarms"] == 1
    actors = client.get(f"/api/v1/metrics/bad-actors?site_id={site}&hours=1").json()
    assert {
        a["asset_id"]: (a["repeats"], a["previous"]) for a in actors["bad_actors"]
    } == {
        "A": (0, 1),
        "B": (0, 0),
    }


def test_operational_repetition_threshold_can_be_selected(client):
    assert login(client).is_success
    url = "/api/v1/metrics/chattering"
    default_rule = client.get(url).raise_for_status().json()["rule"]
    selected_rule = (
        client.get(url, params={"min_repetitions": 4}).raise_for_status().json()["rule"]
    )
    assert default_rule["min_repetitions"] == 2
    assert selected_rule["min_repetitions"] == 4
    assert selected_rule["window_minutes"] == 30
    assert client.get(url, params={"min_repetitions": 0}).status_code == 422


def test_live_chattering_uses_full_alarm_identity(client):
    from datetime import UTC, datetime, timedelta

    assert login(client).is_success
    tag = "SHARED-TAG-RECURRENCE"
    start = datetime.now(UTC) - timedelta(minutes=10)

    def ingest(source, offset, **scope):
        payload = {
            "source_event_id": source,
            "site_id": SITE,
            "tag_name": tag,
            "asset_id": None,
            "console_id": None,
            "alarm_type": "Pressure",
            "state": "ACTIVE",
            "priority": "MEDIUM",
            "occurred_at": (start + timedelta(seconds=offset)).isoformat(),
            **scope,
        }
        return client.post("/api/v1/events", json=payload).raise_for_status().json()

    def chattering_notices():
        return [
            row
            for row in client.get("/api/v1/notifications")
            .raise_for_status()
            .json()["items"]
            if row["category"] == "CHATTERING" and tag in row["message"]
        ]

    ingest("recurrence-initial", 0)
    ingest("recurrence-different-asset", 1, asset_id="-")
    ingest("recurrence-different-console", 2, console_id="-")
    ingest("recurrence-different-type", 3, alarm_type="Temperature")
    assert not chattering_notices()
    ingest("recurrence-repeat-one", 4)
    assert not chattering_notices()
    ingest("recurrence-repeat-two", 5)
    assert deliver_inbox_batch(SITE) >= 1
    assert len(chattering_notices()) == 1
    assert ingest("recurrence-repeat-two", 5)["status"] == "DUPLICATE_IGNORED"
    ingest("recurrence-repeat-three", 6)
    assert len(chattering_notices()) == 1
