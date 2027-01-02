from __future__ import annotations

import os
import secrets
import uuid
from typing import NamedTuple

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

APP_ROLE = "drishya_app"


class DbUrls(NamedTuple):
    runtime: str
    migration: str


def pytest_configure(config) -> None:
    config.addinivalue_line(
        "markers", "postgres: runs against a disposable PostgreSQL database"
    )


@pytest.fixture(
    params=["sqlite", pytest.param("postgres", marks=pytest.mark.postgres)]
)
def db_urls(request, tmp_path, monkeypatch):
    if request.param == "sqlite":
        url = "sqlite:///" + str(tmp_path / "isolated.db")
        yield DbUrls(url, url)
        return

    admin_url = os.getenv("DRISHYA_TEST_POSTGRES_URL")
    if not admin_url:
        pytest.skip("DRISHYA_TEST_POSTGRES_URL is not set")
    name = "t_" + uuid.uuid4().hex[:12]
    password = secrets.token_urlsafe(24)
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    base = make_url(admin_url).set(database=name)
    migration = base.render_as_string(hide_password=False)
    runtime = base.set(username=APP_ROLE, password=password).render_as_string(
        hide_password=False
    )
    monkeypatch.setenv("DRISHYA_APP_DB_USER", APP_ROLE)
    monkeypatch.setenv("DRISHYA_APP_DB_PASSWORD", password)
    monkeypatch.setenv("MIGRATION_DATABASE_URL", migration)
    try:
        yield DbUrls(runtime, migration)
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
