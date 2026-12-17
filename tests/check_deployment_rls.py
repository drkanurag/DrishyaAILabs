"""Verify restricted runtime DB role, strict RLS, login, and pool isolation in deployment."""

from __future__ import annotations

import os

import httpx
from sqlalchemy import text

from backend.app.config import settings
from backend.core.database import database_engine, get_conn


def check() -> None:
    if os.environ.get("DRISHYA_ENV") != "SIMULATION":
        raise RuntimeError("Requires isolated simulation")
    if settings.MIGRATION_DATABASE_URL:
        raise RuntimeError("Running API container must not hold MIGRATION_DATABASE_URL")

    engine = database_engine(settings.DATABASE_URL)
    with engine.connect() as conn:
        role = (
            conn.execute(
                text(
                    "SELECT current_user AS u, rolsuper, rolbypassrls "
                    "FROM pg_roles WHERE rolname = current_user"
                )
            )
            .mappings()
            .one()
        )
        assert role["u"] != "drishya", f"Expected restricted role, got {role['u']}"
        assert not role["rolsuper"], "Runtime role must be NOSUPERUSER"
        assert not role["rolbypassrls"], "Runtime role must be NOBYPASSRLS"

        owner = conn.execute(
            text("SELECT tableowner FROM pg_tables WHERE tablename = 'alarm_events'")
        ).scalar_one()
        assert owner != role["u"], "Runtime role must not own application tables"

    # Missing site context must return 0 rows on protected tables.
    with get_conn() as db:
        for tbl in (
            "alarm_events",
            "alarm_instances",
            "audit_logs",
            "quarantined_events",
            "saved_dashboards",
            "model_registry",
        ):
            count = db.execute(f"SELECT COUNT(*) AS n FROM {tbl}").fetchone()["n"]
            assert count == 0, (
                f"Expected 0 rows on {tbl} without site context, got {count}"
            )

    # Verify login, authorized read, denied cross-site access, and pool reuse via HTTP.
    with httpx.Client(base_url="http://127.0.0.1:8000/api/v1/", timeout=10) as client:
        client.get("auth/csrf").raise_for_status()
        csrf = client.cookies["drishya_csrf"]
        login_res = client.post(
            "auth/login",
            headers={"X-CSRF-Token": csrf},
            json={
                "username": "engineer",
                "password": os.environ["DRISHYA_DEMO_PASSWORD"],
            },
        )
        login_res.raise_for_status()
        site_id = login_res.json()["user"]["site_id"]

        for _ in range(3):
            ov = client.get(f"metrics/overview?site_id={site_id}")
            ov.raise_for_status()
            assert ov.json()["site_id"] == site_id

        cross = client.get(
            "metrics/overview", headers={"X-Site-Id": "unauthorized-site-check"}
        )
        assert cross.status_code == 403, (
            f"Expected 403 for cross-site read, got {cross.status_code}"
        )

        client.post(
            "auth/logout", headers={"X-CSRF-Token": client.cookies["drishya_csrf"]}
        ).raise_for_status()

    # Pooled connection reuse after HTTP requests must not leak app.site_id.
    with get_conn() as db:
        ctx = db.execute(
            "SELECT NULLIF(current_setting('app.site_id', true), '') AS s"
        ).fetchone()["s"]
        assert ctx is None, f"Leaked app.site_id on pooled connection: {ctx}"

    print("Deployment restricted-role and strict-RLS checks passed")


if __name__ == "__main__":
    check()
