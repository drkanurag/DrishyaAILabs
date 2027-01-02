"""Regression tests for async upload offloading, job auth revalidation, revision rollback, and webhook URL policy."""

from __future__ import annotations

import asyncio
import secrets
import time
import zipfile
from datetime import datetime, timezone
from io import BytesIO

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.config import settings
from backend.app.main import app
from backend.core.database import database_engine, get_conn
from backend.services.dataset_jobs import enqueue, process_next
from backend.services.notifications import validate_webhook_url

SITE = "sagd-demo-01"
PASSWORD = secrets.token_urlsafe(24)


def _tiny_xlsx_bytes() -> bytes:
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/workbook.xml", "<workbook/>")
        zf.writestr("xl/worksheets/sheet1.xml", "<worksheet/>")
    return buf.getvalue()


def _login(c: TestClient, username: str = "admin") -> dict:
    c.get("/api/v1/auth/csrf")
    c.headers["X-CSRF-Token"] = c.cookies["drishya_csrf"]
    resp = c.post(
        "/api/v1/auth/login", json={"username": username, "password": PASSWORD}
    )
    assert resp.status_code == 200
    c.headers["X-CSRF-Token"] = c.cookies["drishya_csrf"]
    return resp.json()["user"]


@pytest.fixture
def isolated_app(tmp_path, monkeypatch):
    url = "sqlite:///" + str(tmp_path / "batch4.db")
    for key, val in dict(
        DATABASE_URL=url,
        MIGRATION_DATABASE_URL=None,
        ENVIRONMENT="SIMULATION",
        ALLOW_EPHEMERAL_SECRET=True,
        SEED=True,
        DEMO_PASSWORD=PASSWORD,
        REDIS_URL=None,
    ).items():
        monkeypatch.setattr(settings, key, val)
    with TestClient(app) as client:
        yield client
    database_engine(url).dispose()


def test_upload_queue_does_not_block_event_loop(isolated_app, monkeypatch) -> None:
    import backend.api.routes.datasets as datasets_route

    _login(isolated_app)
    orig_queue = datasets_route.queue_import

    def slow_queue(*args, **kwargs):
        time.sleep(0.35)
        return orig_queue(*args, **kwargs)

    monkeypatch.setattr(datasets_route, "queue_import", slow_queue)
    xlsx = _tiny_xlsx_bytes()
    cookies = dict(isolated_app.cookies)
    csrf = isolated_app.headers["X-CSRF-Token"]

    async def run_concurrent():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver", cookies=cookies
        ) as ac:
            upload_task = asyncio.create_task(
                ac.post(
                    "/api/v1/datasets/imports?mode=dry_run&filename=test.xlsx",
                    content=xlsx,
                    headers={
                        "X-CSRF-Token": csrf,
                        "Content-Type": "application/octet-stream",
                    },
                )
            )
            await asyncio.sleep(0.05)
            started = time.perf_counter()
            ping = await ac.get("/health/live")
            ping_elapsed = time.perf_counter() - started
            upload_resp = await upload_task
            return ping, ping_elapsed, upload_resp

    ping, ping_elapsed, upload_resp = asyncio.run(run_concurrent())
    assert ping.status_code == 200
    assert ping_elapsed < 0.25
    assert upload_resp.status_code == 202


@pytest.mark.parametrize("revocation", ["deactivate", "delete_membership", "demote"])
def test_queued_job_revalidates_user_authorization(
    isolated_app, revocation: str
) -> None:
    admin = _login(isolated_app)
    with get_conn(site_id=SITE) as db:
        job = enqueue(
            db,
            site_id=SITE,
            user_id=admin["user_id"],
            mode="dry_run",
            version="v1",
            replace_existing=False,
            payload=_tiny_xlsx_bytes(),
            source_filename="queued.xlsx",
        )
        if revocation == "deactivate":
            db.execute(
                "UPDATE users SET is_active=0 WHERE user_id=:p0", (admin["user_id"],)
            )
        elif revocation == "delete_membership":
            db.execute(
                "DELETE FROM memberships WHERE site_id=:p0 AND user_id=:p1",
                (SITE, admin["user_id"]),
            )
        else:
            db.execute(
                "UPDATE memberships SET role_name='operator' WHERE site_id=:p0 AND user_id=:p1",
                (SITE, admin["user_id"]),
            )

    assert process_next(SITE, "worker-test") is True

    with get_conn(site_id=SITE) as db:
        row = db.execute(
            "SELECT status, attempts, payload FROM dataset_import_jobs WHERE job_id=:p0",
            (job["job_id"],),
        ).fetchone()
        err = db.execute(
            "SELECT error_code FROM dataset_import_errors WHERE job_id=:p0",
            (job["job_id"],),
        ).fetchone()
        audit = db.execute(
            "SELECT action FROM audit_logs WHERE action='REJECT_SAGD_DATASET_IMPORT_UNAUTHORIZED' AND resource_id=:p0",
            (job["job_id"],),
        ).fetchone()
    assert row["status"] == "FAILED"
    assert row["attempts"] == 1
    assert row["payload"] is None
    assert err["error_code"] == "WORKBOOK_IMPORT_UNAUTHORIZED"
    assert audit is not None


def test_activate_dataset_revision_cas_and_rbac(isolated_app) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with get_conn(site_id=SITE) as db:
        for rev in ("rev-a", "rev-b"):
            db.execute(
                """INSERT INTO dataset_revisions
                   (site_id, import_id, dataset_name, dataset_version, source_filename,
                    file_sha256, parser_version, status, source_rows, imported_rows,
                    rejected_rows, duplicate_rows, coverage_start, coverage_end,
                    source_metadata, quality_report, imported_by, created_at, completed_at)
                   VALUES (:p0,:p1,'sagd',:p1,'test.xlsx',:p2,'v1','COMPLETED',10,10,0,0,:p3,:p3,'{}','{}','admin',:p3,:p3)""",
                (SITE, rev, f"sha-{rev}", now),
            )
        db.execute(
            "INSERT INTO dataset_active(site_id, active_import_id) VALUES (:p0, 'rev-a')",
            (SITE,),
        )

    _login(isolated_app, "operator")
    denied = isolated_app.post(
        "/api/v1/datasets/revisions/rev-b/activate",
        json={"expected_active_revision": "rev-a", "reason": "Unauthorized attempt"},
    )
    assert denied.status_code == 403

    _login(isolated_app, "admin")
    missing = isolated_app.post(
        "/api/v1/datasets/revisions/rev-missing/activate",
        json={"expected_active_revision": "rev-a", "reason": "Missing revision test"},
    )
    assert missing.status_code == 404

    conflict = isolated_app.post(
        "/api/v1/datasets/revisions/rev-b/activate",
        json={"expected_active_revision": "stale-rev", "reason": "Stale pointer switch"},
    )
    assert conflict.status_code == 409

    ok = isolated_app.post(
        "/api/v1/datasets/revisions/rev-b/activate",
        json={"expected_active_revision": "rev-a", "reason": "Switch to validated rev-b"},
    )
    assert ok.status_code == 200
    assert ok.json()["active_revision_id"] == "rev-b"

    with get_conn(site_id=SITE) as db:
        active = db.execute(
            "SELECT active_import_id FROM dataset_active WHERE site_id=:p0", (SITE,)
        ).fetchone()
        audit = db.execute(
            "SELECT action FROM audit_logs WHERE action='ACTIVATE_SAGD_DATASET_REVISION' AND resource_id='rev-b'"
        ).fetchone()
    assert active["active_import_id"] == "rev-b"
    assert audit is not None


def test_webhook_url_policy_production_vs_simulation(monkeypatch) -> None:
    monkeypatch.delenv("DRISHYA_NOTIFICATION_WEBHOOK_ALLOWLIST", raising=False)
    monkeypatch.setattr(settings, "ENVIRONMENT", "SIMULATION")
    assert validate_webhook_url("http://127.0.0.1:8080/hook") == "http://127.0.0.1:8080/hook"

    monkeypatch.setattr(settings, "ENVIRONMENT", "PRODUCTION")
    with pytest.raises(ValueError, match="HTTPS"):
        validate_webhook_url("http://alerts.example.com/hook")
    with pytest.raises(ValueError, match="loopback"):
        validate_webhook_url("https://localhost/hook")
    with pytest.raises(ValueError, match="private"):
        validate_webhook_url("https://10.0.0.5/hook")
    assert validate_webhook_url("https://alerts.example.com/hook") == "https://alerts.example.com/hook"

    monkeypatch.setenv("DRISHYA_NOTIFICATION_WEBHOOK_ALLOWLIST", "approved.example.com")
    with pytest.raises(ValueError, match="ALLOWLIST"):
        validate_webhook_url("https://alerts.example.com/hook")
    assert validate_webhook_url("https://approved.example.com/hook") == "https://approved.example.com/hook"
