"""Lifecycle concurrency and schema tests against a real PostgreSQL database.

Set ``DRISHYA_TEST_POSTGRES_URL`` to a disposable PostgreSQL SQLAlchemy URL.

The module drops and recreates the ``public`` schema in that database. Never
point it at a database that holds records you want to keep.
"""

from __future__ import annotations

import os
import secrets
import threading
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from backend.app.config import settings
from backend.app.main import app
from backend.api.routes.alarms import acknowledge_alarm
from backend.core.database import current_site, database_engine, get_conn
from backend.services.alarm_lifecycle import canonical_alarm_id, derive_instance

URL = os.getenv("DRISHYA_TEST_POSTGRES_URL")
PASSWORD = secrets.token_urlsafe(24)
SITE = "sagd-demo-01"

pytestmark = pytest.mark.skipif(
    not URL,
    reason="Set DRISHYA_TEST_POSTGRES_URL to run PostgreSQL lifecycle tests",
)


def _clear_schema() -> None:
    engine = database_engine(URL)
    with engine.begin() as conn:
        conn.execute(sa.text("DROP SCHEMA public CASCADE"))
        conn.execute(sa.text("CREATE SCHEMA public"))
    engine.dispose()


@pytest.fixture(scope="module", autouse=True)
def postgres_database():
    saved = {
        "DATABASE_URL": settings.DATABASE_URL,
        "ENVIRONMENT": settings.ENVIRONMENT,
        "SEED": settings.SEED,
        "DEMO_PASSWORD": settings.DEMO_PASSWORD,
    }
    _clear_schema()
    settings.DATABASE_URL = URL
    settings.ENVIRONMENT = "SIMULATION"
    settings.SEED = True
    settings.DEMO_PASSWORD = PASSWORD
    # The lifespan runs Alembic to head and seeds the demo site.
    with TestClient(app):
        pass
    yield
    for key, value in saved.items():
        setattr(settings, key, value)
    database_engine(URL).dispose()


def _iso(minutes_ago: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)


def _insert_event(state: str, occurred_at: datetime, tag: str) -> dict:
    event = {
        "event_id": str(uuid.uuid4()),
        "source_event_id": f"pg-{uuid.uuid4()}",
        "site_id": SITE,
        "asset_id": "PG-ASSET",
        "console_id": "CONSOLE-PG",
        "tag_name": tag,
        "alarm_type": "Pressure",
        "state": state,
        "priority": "HIGH",
        "message": "postgres lifecycle test",
        "occurred_at": occurred_at.isoformat(),
        "received_at": datetime.now(timezone.utc).isoformat(),
    }
    with get_conn() as db:
        db.execute(
            """INSERT INTO alarm_events
               (event_id, source_event_id, site_id, asset_id, console_id, tag_name,
                alarm_type, state, priority, message, occurred_at, received_at,
                provenance, raw_payload)
               VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,:p7,:p8,:p9,:p10,:p11,'TEST','{}')""",
            tuple(
                event[key]
                for key in (
                    "event_id",
                    "source_event_id",
                    "site_id",
                    "asset_id",
                    "console_id",
                    "tag_name",
                    "alarm_type",
                    "state",
                    "priority",
                    "message",
                    "occurred_at",
                    "received_at",
                )
            ),
        )
    return event


def _derive(event: dict):
    with get_conn() as db:
        return derive_instance(db, event)


def _run_concurrently(calls: list):
    barrier = threading.Barrier(len(calls))
    results: list = [None] * len(calls)

    def worker(index: int, call) -> None:
        token = current_site.set(SITE)
        try:
            barrier.wait(timeout=20)
            results[index] = call()
        except Exception as exc:  # kept for assertions
            results[index] = exc
        finally:
            current_site.reset(token)

    threads = [
        threading.Thread(target=worker, args=(index, call))
        for index, call in enumerate(calls)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    return results


def _open_instances(tag: str) -> list:
    with get_conn() as db:
        return [
            dict(row)
            for row in db.execute(
                """SELECT * FROM alarm_instances
                   WHERE site_id=:p0 AND tag_name=:p1 AND cleared_at IS NULL""",
                (SITE, tag),
            ).fetchall()
        ]


def _ack_count(instance_id: str) -> int:
    with get_conn() as db:
        return db.execute(
            """SELECT COUNT(*) AS n FROM audit_logs
               WHERE action='ACKNOWLEDGE_ALARM' AND resource_id=:p0""",
            (instance_id,),
        ).fetchone()["n"]


ACTOR = {"username": "admin", "role": "admin", "site_id": SITE}


def test_concurrent_activation_creates_one_open_instance():
    tag = "PG-CONC-ACT"
    events = [_insert_event("ACTIVE", _iso(20 - index), tag) for index in range(6)]
    results = _run_concurrently(
        [lambda event=event: _derive(event) for event in events]
    )

    failures = [result for result in results if isinstance(result, Exception)]
    assert failures == []
    statuses = sorted(result["status"] for result in results)
    assert statuses.count("ACTIVATED") == 1
    assert statuses.count("ALREADY_ACTIVE") == 5

    open_instances = _open_instances(tag)
    assert len(open_instances) == 1
    identity = canonical_alarm_id(SITE, "PG-ASSET", "CONSOLE-PG", tag, "Pressure")
    assert open_instances[0]["canonical_alarm_id"] == identity
    with get_conn() as db:
        members = db.execute(
            """SELECT COUNT(*) AS n FROM alarm_instance_events
               WHERE site_id=:p0 AND instance_id=:p1""",
            (SITE, open_instances[0]["instance_id"]),
        ).fetchone()["n"]
    assert members == 6


def test_concurrent_duplicate_acknowledgement_has_one_winner():
    tag = "PG-CONC-ACK"
    event = _insert_event("ACTIVE", _iso(10), tag)
    _derive(event)
    instance_id = _open_instances(tag)[0]["instance_id"]

    actors = [ACTOR, ACTOR]
    results = _run_concurrently(
        [
            lambda actor=actor: acknowledge_alarm(event["event_id"], actor=actor)
            for actor in actors
        ]
    )

    succeeded = [result for result in results if isinstance(result, dict)]
    rejected = [
        result
        for result in results
        if isinstance(result, Exception) and getattr(result, "status_code", None) == 409
    ]
    assert len(succeeded) == 1
    assert len(rejected) == 1
    assert succeeded[0]["activation_instance_id"] == instance_id
    assert _ack_count(instance_id) == 1

    with get_conn() as db:
        row = db.execute(
            "SELECT acknowledged_at, acknowledged_by FROM alarm_instances WHERE instance_id=:p0",
            (instance_id,),
        ).fetchone()
    assert row["acknowledged_at"] is not None
    assert row["acknowledged_by"] == "admin"


def test_acknowledgement_and_clearance_race_stays_consistent():
    tag = "PG-CONC-MIX"
    activation = _insert_event("ACTIVE", _iso(10), tag)
    _derive(activation)
    instance_id = _open_instances(tag)[0]["instance_id"]
    clearance = _insert_event("CLEARED", _iso(5), tag)

    results = _run_concurrently(
        [
            lambda: acknowledge_alarm(activation["event_id"], actor=ACTOR),
            lambda: _derive(clearance),
        ]
    )
    errors = [
        result
        for result in results
        if isinstance(result, Exception) and getattr(result, "status_code", None) != 409
    ]
    assert errors == []

    with get_conn() as db:
        row = db.execute(
            """SELECT cleared_at, acknowledged_at, acknowledged_by
               FROM alarm_instances WHERE instance_id=:p0""",
            (instance_id,),
        ).fetchone()
    assert row["cleared_at"] is not None
    if row["acknowledged_at"] is not None:
        assert row["acknowledged_by"] == "admin"
        assert _ack_count(instance_id) == 1

    # A cleared activation can never be acknowledged afterwards.
    token = current_site.set(SITE)
    try:
        with pytest.raises(Exception) as rejected:
            acknowledge_alarm(activation["event_id"], actor=ACTOR)
    finally:
        current_site.reset(token)
    assert getattr(rejected.value, "status_code", None) == 409


def test_timestamps_and_constraints_match_a_fresh_install():
    with get_conn() as db:
        columns = {
            row["column_name"]: row["data_type"]
            for row in db.execute(
                """SELECT column_name, data_type FROM information_schema.columns
                   WHERE table_name='alarm_instances'"""
            ).fetchall()
        }
        constraint = db.execute(
            """SELECT 1 FROM pg_constraint
               WHERE conname='ck_alarm_instances_clearance_after_activation'"""
        ).fetchone()
        head = db.execute("SELECT version_num FROM alembic_version").fetchone()[
            "version_num"
        ]
    for name in ("activated_at", "cleared_at", "acknowledged_at"):
        assert columns[name] == "timestamp with time zone"
    assert constraint is not None
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from backend.app.config import ROOT_DIR

    config = Config()
    config.set_main_option("script_location", str(ROOT_DIR / "alembic"))
    heads = ScriptDirectory.from_config(config).get_heads()
    assert len(heads) == 1
    assert head == heads[0]

    # The database rejects a clearance that precedes its activation.
    tag = "PG-CONSTRAINT"
    event = _insert_event("ACTIVE", _iso(1), tag)
    _derive(event)
    instance_id = _open_instances(tag)[0]["instance_id"]
    with pytest.raises(sa.exc.IntegrityError):
        with get_conn() as db:
            db.execute(
                """UPDATE alarm_instances SET cleared_at=:p0 WHERE instance_id=:p1""",
                (_iso(30), instance_id),
            )
