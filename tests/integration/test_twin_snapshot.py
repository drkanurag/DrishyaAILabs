"""Integration tests for bounded /api/v1/assets/twin snapshot, CHB revision isolation, and webhook SSRF."""

from __future__ import annotations

import os
import secrets
import socket
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.config import settings
from backend.app.main import app
from backend.core.database import database_engine, get_conn, init_database
from backend.services import historical_analytics as ha
from backend.services.ingestion import ingest_raw_payload
from backend.services.notifications import validate_webhook_url

SITE_A = "sagd-demo-01"
SITE_B = "twin-site-b"


def _make_client(tmp_path: Path):
    pw = secrets.token_urlsafe(18)
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp_path / 'twin.db'}"
    os.environ["DRISHYA_ENV"] = "SIMULATION"
    os.environ["DRISHYA_SEED_DEMO"] = "1"
    os.environ["DRISHYA_DEMO_PASSWORD"] = pw
    os.environ["AUTH_SECRET"] = secrets.token_urlsafe(32)
    settings.DATABASE_URL = os.environ["DATABASE_URL"]
    settings.ENVIRONMENT = "SIMULATION"
    settings.SEED = True
    settings.DEMO_PASSWORD = pw
    settings.AUTH_SECRET = os.environ["AUTH_SECRET"]
    settings.REDIS_URL = None
    database_engine.cache_clear()
    init_database()
    return TestClient(app), pw


def _login(client: TestClient, username: str, password: str) -> None:
    assert client.get("/api/v1/auth/csrf").status_code == 200
    csrf = client.cookies["drishya_csrf"]
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 200, resp.text
    client.headers["X-CSRF-Token"] = client.cookies["drishya_csrf"]


def test_twin_snapshot_auth_isolation_lifecycle_and_pagination(tmp_path: Path) -> None:
    client, pw = _make_client(tmp_path)
    with client:
        # Unauthenticated request rejected.
        assert client.get(f"/api/v1/assets/twin?site_id={SITE_A}").status_code == 401

        _login(client, "admin", pw)

        # Foreign site not in user memberships is denied without disclosure.
        denied = client.get(f"/api/v1/assets/twin?site_id={SITE_B}")
        assert denied.status_code == 403
        assert "secret-pump" not in denied.text.lower()

        # Validation bounds.
        assert (
            client.get(f"/api/v1/assets/twin?site_id={SITE_A}&limit=49").status_code
            == 422
        )
        assert (
            client.get(f"/api/v1/assets/twin?site_id={SITE_A}&limit=0").status_code
            == 422
        )
        assert (
            client.get(f"/api/v1/assets/twin?site_id={SITE_A}&offset=-1").status_code
            == 422
        )

        # Seed isolated Site B asset + relation with no membership for admin.
        now = datetime.now(timezone.utc).isoformat()
        with get_conn(site_id=SITE_B) as db:
            db.execute(
                "INSERT INTO sites(site_id,name,region,timezone,environment,created_at) VALUES(:p0,'B','R','UTC','SIMULATION',:p1)",
                (SITE_B, now),
            )
            db.execute(
                "INSERT INTO assets VALUES('B-ONLY',:p0,NULL,'Secret Pump','Pump','CRITICAL','{}')",
                (SITE_B,),
            )

        # Create clean Site A assets to verify lifecycle projection parity + unit filtering + off-page links.
        with get_conn(site_id=SITE_A) as db:
            db.execute(
                "INSERT INTO process_units VALUES('unit-twin','sagd-demo-01','Twin Unit','CONSOLE-T','Synthetic')"
            )
            db.execute(
                "INSERT INTO assets VALUES('T-A1',:p0,'unit-twin','Synthetic Pump','Pump','CRITICAL','{}')",
                (SITE_A,),
            )
            db.execute(
                "INSERT INTO assets VALUES('T-A2',:p0,'unit-twin','Synthetic Vessel','Tank','LOW','{}')",
                (SITE_A,),
            )
            db.execute(
                "INSERT INTO assets VALUES('T-A3',:p0,'unit-twin','Synthetic Idle','Valve','CRITICAL','{}')",
                (SITE_A,),
            )
            db.execute(
                "INSERT INTO asset_relationships VALUES('rel-twin-in',:p0,'T-A1','T-A2','FEEDS','DOWNSTREAM','SYNTH')",
                (SITE_A,),
            )
            db.execute(
                "INSERT INTO asset_relationships VALUES('rel-twin-off',:p0,'T-A1','P-204','FEEDS','DOWNSTREAM','SYNTH')",
                (SITE_A,),
            )
            # Historical workbook row MUST NOT affect operational Twin counts.
            db.execute(
                """INSERT INTO dataset_revisions
                   (import_id,site_id,dataset_name,dataset_version,revision_version,source_filename,
                    file_sha256,parser_version,status,source_rows,imported_rows,rejected_rows,duplicate_rows,
                    source_metadata,quality_report,imported_by,created_at)
                   VALUES('twin-hist-rev',:p0,'sagd','v1','v1','syn.xlsx','twinsha','v1','STAGING',1,1,0,0,'{}','{}','admin',:p1)""",
                (SITE_A, now),
            )
            db.execute(
                """INSERT INTO historical_alarm_observations
                   (record_id,site_id,import_id,source_sheet,source_row_id,occurred_at,source_timezone,
                    tag_name,severity,alarm_group,alarm_type,plant_area,is_evaporator,is_3k_series,
                    source_order,row_hash,duplicate_fingerprint,original_values,normalized_values)
                   VALUES('hist-1',:p0,'twin-hist-rev','Data for Visualization',2,'2020-12-11 08:00:00',NULL,
                    'T-A3',4,'Misc','Pressure','Miscellaneous',0,0,0,'rh1','df1','{}','{}')""",
                (SITE_A,),
            )
            db.execute(
                "UPDATE dataset_revisions SET status='COMPLETED', completed_at=:p0 WHERE import_id='twin-hist-rev'",
                (now,),
            )

        # Ingest live lifecycle events on T-A1 (open CRITICAL) and T-A2 (activated then cleared).
        assert (
            ingest_raw_payload(
                {
                    "source_event_id": f"twin-{uuid.uuid4()}",
                    "site_id": SITE_A,
                    "asset_id": "T-A1",
                    "console_id": "CONSOLE-T",
                    "tag_name": "PI-T1",
                    "alarm_type": "Pressure",
                    "state": "ACTIVE",
                    "priority": "MEDIUM",
                    "message": "Synthetic medium activation",
                    "occurred_at": "2026-12-28T10:00:00+00:00",
                }
            )["status"]
            == "INGESTED"
        )
        # Escalate open activation to CRITICAL via repeated ACTIVE.
        assert (
            ingest_raw_payload(
                {
                    "source_event_id": f"twin-{uuid.uuid4()}",
                    "site_id": SITE_A,
                    "asset_id": "T-A1",
                    "console_id": "CONSOLE-T",
                    "tag_name": "PI-T1",
                    "alarm_type": "Pressure",
                    "state": "ACTIVE",
                    "priority": "CRITICAL",
                    "message": "Synthetic escalation",
                    "occurred_at": "2026-12-28T10:01:00+00:00",
                }
            )["status"]
            == "INGESTED"
        )
        # Activated then cleared on T-A2 -> 0 open.
        assert (
            ingest_raw_payload(
                {
                    "source_event_id": f"twin-{uuid.uuid4()}",
                    "site_id": SITE_A,
                    "asset_id": "T-A2",
                    "console_id": "CONSOLE-T",
                    "tag_name": "LI-T2",
                    "alarm_type": "Level",
                    "state": "ACTIVE",
                    "priority": "HIGH",
                    "message": "Synthetic transient",
                    "occurred_at": "2026-12-28T10:00:00+00:00",
                }
            )["status"]
            == "INGESTED"
        )
        assert (
            ingest_raw_payload(
                {
                    "source_event_id": f"twin-{uuid.uuid4()}",
                    "site_id": SITE_A,
                    "asset_id": "T-A2",
                    "console_id": "CONSOLE-T",
                    "tag_name": "LI-T2",
                    "alarm_type": "Level",
                    "state": "CLEARED",
                    "priority": "HIGH",
                    "message": "Synthetic cleared",
                    "occurred_at": "2026-12-28T10:02:00+00:00",
                }
            )["status"]
            == "INGESTED"
        )

        # Unit-filtered snapshot checks exact counts & excludes off-page relation rel-twin-off.
        snap = client.get(
            f"/api/v1/assets/twin?site_id={SITE_A}&unit_id=%20unit-twin%20&limit=24&offset=0"
        )
        assert snap.status_code == 200
        body = snap.json()
        assert body["total"] == 3
        assert body["relationships_truncated"] is False
        assert [r["relationship_id"] for r in body["relationships"]] == ["rel-twin-in"]
        by_id = {a["asset_id"]: a for a in body["assets"]}
        assert set(by_id.keys()) == {"T-A1", "T-A2", "T-A3"}
        # Effective priority escalation reflected (1 open, 1 unack, 1 critical).
        assert by_id["T-A1"]["active_count"] == 1
        assert by_id["T-A1"]["unacknowledged_count"] == 1
        assert by_id["T-A1"]["critical_count"] == 1
        assert by_id["T-A1"]["high_count"] == 0
        # Cleared instance -> 0 open.
        assert by_id["T-A2"]["active_count"] == 0
        # Historical row + CRITICAL criticality never produce open counts.
        assert by_id["T-A3"]["active_count"] == 0
        assert by_id["T-A3"]["critical_count"] == 0

        # Empty unit filter returns clean empty snapshot.
        empty = client.get(
            f"/api/v1/assets/twin?site_id={SITE_A}&unit_id=nonexistent-unit"
        )
        assert empty.status_code == 200
        assert empty.json()["total"] == 0
        assert empty.json()["assets"] == []

        # Deterministic pagination with limit=1.
        page0 = client.get(
            f"/api/v1/assets/twin?site_id={SITE_A}&unit_id=unit-twin&limit=1&offset=0"
        ).json()
        page1 = client.get(
            f"/api/v1/assets/twin?site_id={SITE_A}&unit_id=unit-twin&limit=1&offset=1"
        ).json()
        assert page0["assets"][0]["asset_id"] == "T-A1"
        assert page1["assets"][0]["asset_id"] == "T-A2"

        # Truncation flag triggers cleanly above 500 relationships.
        with get_conn(site_id=SITE_A) as db:
            db.executemany(
                "INSERT INTO asset_relationships VALUES(:p0,:p1,'T-A1','T-A2','FEEDS','DOWNSTREAM','SYNTH')",
                [(f"rel-cap-{i}", SITE_A) for i in range(505)],
            )
        capped = client.get(
            f"/api/v1/assets/twin?site_id={SITE_A}&unit_id=unit-twin&limit=24&offset=0"
        ).json()
        assert len(capped["relationships"]) == 500
        assert capped["relationships_truncated"] is True


def test_chattering_chb_respects_explicit_revision_id(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    with client:
        with get_conn(site_id=SITE_A) as db:
            db.execute(
                """INSERT INTO dataset_revisions
                   (import_id,site_id,dataset_name,dataset_version,revision_version,source_filename,
                    file_sha256,parser_version,status,source_rows,imported_rows,rejected_rows,duplicate_rows,
                    source_metadata,quality_report,imported_by,created_at,completed_at)
                   VALUES('rev-old',:p0,'sagd','v1','v1','a.xlsx','sha-old','v1','COMPLETED',1,1,0,0,'{}','{}','admin','2026-01-01T00:00:00+00:00','2026-01-01T00:00:00+00:00')""",
                (SITE_A,),
            )
            db.execute(
                """INSERT INTO dataset_revisions
                   (import_id,site_id,dataset_name,dataset_version,revision_version,source_filename,
                    file_sha256,parser_version,status,source_rows,imported_rows,rejected_rows,duplicate_rows,
                    source_metadata,quality_report,imported_by,created_at)
                   VALUES('rev-active',:p0,'sagd','v2','v2','b.xlsx','sha-new','v1','STAGING',1,1,0,0,'{}','{}','admin','2026-01-02T00:00:00+00:00')""",
                (SITE_A,),
            )
            db.execute(
                """INSERT INTO historical_chb_samples
                   (sample_id,site_id,import_id,source_sheet,source_row_id,tag_name,chb_label,
                    original_values,normalized_values,features)
                   VALUES('s-active',:p0,'rev-active','Training Data 20000',2,'TAG-1',1,'{}','{}','{}')""",
                (SITE_A,),
            )
            db.execute(
                "UPDATE dataset_revisions SET status='COMPLETED' WHERE import_id='rev-active'"
            )
            db.execute(
                "INSERT INTO dataset_active(site_id,active_import_id) VALUES(:p0,'rev-active')",
                (SITE_A,),
            )
            old_res = ha.chattering(db, ha.Filter(SITE_A, revision_id="rev-old"))
            active_res = ha.chattering(db, ha.Filter(SITE_A, revision_id="rev-active"))

        assert old_res["retrospective_chb"]["available"] is False
        assert active_res["retrospective_chb"]["available"] is True
        assert active_res["retrospective_chb"]["counts"][0]["count"] == 1


def test_webhook_url_blocks_trailing_dot_and_private_dns(monkeypatch) -> None:
    monkeypatch.delenv("DRISHYA_NOTIFICATION_WEBHOOK_ALLOWLIST", raising=False)
    monkeypatch.setattr(settings, "ENVIRONMENT", "PRODUCTION")

    with pytest.raises(ValueError, match="loopback"):
        validate_webhook_url("https://localhost./hook")
    with pytest.raises(ValueError, match="loopback"):
        validate_webhook_url("https://internal.local/hook")

    def fake_getaddrinfo(host, port, type=0):
        if host == "rebind.example.com":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 443))]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(ValueError, match="private"):
        validate_webhook_url("https://rebind.example.com/hook")
    assert (
        validate_webhook_url("https://public.example.com/hook")
        == "https://public.example.com/hook"
    )
