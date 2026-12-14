"""Lifecycle concurrency and schema tests against a real PostgreSQL database.

Set ``DRISHYA_TEST_POSTGRES_URL`` to run them, for example:

    postgresql+psycopg://postgres:test@127.0.0.1:5432/drishya_test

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
PASSWORD = secrets.token_hex(16)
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
    assert head == "0013_canonical_alarm_identity"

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


def _seed_legacy_identity(conn, site, *, ordering_tie=False, transition_tie=None):
    def stamp(minute):
        return datetime(2026, 1, 1, 0, minute, tzinfo=timezone.utc)

    conn.execute(
        sa.text(
            "INSERT INTO sites (site_id,name,created_at) VALUES (:site,:site,:created)"
        ),
        {"site": site, "created": stamp(0)},
    )
    base = [
        ("activate", None, "ACTIVE", 2, 2, True),
        ("repeat", None, "ACTIVE", 3, 2 if ordering_tie else 3, False),
        ("alias", "-", "ACTIVE", 3, 3, False),
        ("late-clear", None, "CLEARED", 1, 4, True),
        ("clear", None, "CLEARED", 8, 8, True),
    ]
    if transition_tie:
        base.append(("tied-clear", None, "CLEARED", 3, 3, False))
    for name, console, state, occurred, received, streamed in base:
        event = site + "-" + name
        params = dict(
            site=site,
            event=event,
            console=console,
            state=state,
            occurred=stamp(occurred),
            received=stamp(received),
        )
        conn.execute(
            sa.text(
                """INSERT INTO alarm_events
                   (event_id, source_event_id, site_id, console_id, tag_name, alarm_type,
                    state, priority, occurred_at, received_at, provenance, raw_payload)
                   VALUES (:event,:event,:site,:console,'PRESSURE','Pressure',
                    :state,'HIGH',:occurred,:received,'TEST','{}')"""
            ),
            params,
        )
        if streamed and transition_tie != "historical":
            conn.execute(
                sa.text(
                    "INSERT INTO event_stream (site_id,event_id) VALUES (:site,:event)"
                ),
                params,
            )
    p = dict(
        site=site,
        inst=site + "-instance",
        oldkey=site + "|-|-|PRESSURE|Pressure",
        activate=site + "-activate",
        clear=site + "-clear",
        activated=stamp(2),
        cleared=stamp(8),
        ack=stamp(5),
    )
    conn.execute(
        sa.text(
            """INSERT INTO alarm_instances
               (instance_id,canonical_alarm_id,site_id,tag_name,alarm_type,
                activation_event_id,clearance_event_id,activated_at,cleared_at,
                acknowledged_at,acknowledged_by)
               VALUES (:inst,:oldkey,:site,'PRESSURE','Pressure',:activate,:clear,
                :activated,:cleared,:ack,'operator')"""
        ),
        p,
    )
    for name in ("activate", "repeat", "alias", "clear"):
        conn.execute(
            sa.text(
                "INSERT INTO alarm_instance_events (site_id,event_id,instance_id) VALUES (:site,:event,:inst)"
            ),
            {**p, "event": site + "-" + name},
        )
    conn.execute(
        sa.text(
            """INSERT INTO audit_logs (audit_id,site_id,actor,role_name,action,resource_type,
                resource_id,details,created_at)
               VALUES (:inst,:site,'operator','operator','ACKNOWLEDGE_ALARM','alarm_instance',
                :inst,'{}',:ack)"""
        ),
        p,
    )
    return p


def _run_canonical_migration(conn):
    from alembic import command
    from alembic.config import Config

    conn.execute(
        sa.text("UPDATE alembic_version SET version_num='0012_drishya_fix_merge'")
    )
    config = Config()
    config.set_main_option("script_location", "alembic")
    config.attributes["connection"] = conn
    command.upgrade(config, "0013_canonical_alarm_identity")


def test_upgrade_reconstructs_mixed_stream_and_historical_memberships():
    with database_engine(URL).connect() as conn, conn.begin():
        site = "migration-mixed"
        p = _seed_legacy_identity(conn, site)
        assert (
            conn.execute(
                sa.text("SELECT COUNT(*) FROM alarm_events WHERE site_id=:site"), p
            ).scalar_one()
            == 5
        )
        with conn.begin_nested() as txn:
            _run_canonical_migration(conn)
            rows = {
                row["activation_event_id"]: row
                for row in conn.execute(
                    sa.text("SELECT * FROM alarm_instances WHERE site_id=:site"), p
                ).mappings()
            }
            initial = rows[p["activate"]]
            alias = rows[site + "-alias"]
            assert initial["instance_id"] == p["inst"]
            assert initial["canonical_alarm_id"] == canonical_alarm_id(
                site, None, None, "PRESSURE", "Pressure"
            )
            assert alias["canonical_alarm_id"] == canonical_alarm_id(
                site, None, "-", "PRESSURE", "Pressure"
            )
            assert alias["cleared_at"] is None
            assert initial["clearance_event_id"] == p["clear"]
            assert initial["acknowledged_at"] == p["ack"]
            assert initial["acknowledged_by"] == "operator"
            memberships = dict(
                conn.execute(
                    sa.text(
                        "SELECT event_id,instance_id FROM alarm_instance_events WHERE site_id=:site"
                    ),
                    p,
                ).all()
            )
            assert memberships == {
                p["activate"]: p["inst"],
                p["clear"]: p["inst"],
                site + "-repeat": p["inst"],
                site + "-alias": alias["instance_id"],
            }
            assert (
                conn.execute(
                    sa.text("SELECT COUNT(*) FROM alarm_events WHERE site_id=:site"), p
                ).scalar_one()
                == 5
            )
            assert (
                conn.execute(
                    sa.text("SELECT resource_id FROM audit_logs WHERE site_id=:site"), p
                ).scalar_one()
                == p["inst"]
            )
            txn.rollback()
        conn.rollback()


def test_upgrade_rolls_back_earlier_site_when_mixed_order_is_ambiguous():
    with database_engine(URL).connect() as conn, conn.begin():
        earlier = _seed_legacy_identity(conn, "migration-a-valid")
        later = _seed_legacy_identity(conn, "migration-z-tie", ordering_tie=True)
        with (
            pytest.raises(RuntimeError, match="Ambiguous mixed alarm event ordering"),
            conn.begin_nested(),
        ):
            _run_canonical_migration(conn)
        for p in [earlier, later]:
            assert (
                conn.execute(
                    sa.text(
                        "SELECT canonical_alarm_id FROM alarm_instances WHERE instance_id=:inst"
                    ),
                    p,
                ).scalar_one()
                == p["oldkey"]
            )
            assert (
                conn.execute(
                    sa.text("SELECT resource_id FROM audit_logs WHERE site_id=:site"), p
                ).scalar_one()
                == p["inst"]
            )
            assert (
                conn.execute(
                    sa.text(
                        "SELECT COUNT(*) FROM alarm_instance_events WHERE site_id=:site"
                    ),
                    p,
                ).scalar_one()
                == 4
            )
        assert (
            conn.execute(
                sa.text("SELECT version_num FROM alembic_version")
            ).scalar_one()
            == "0013_canonical_alarm_identity"
        )
        conn.rollback()


@pytest.mark.parametrize("history", ["historical", "mixed"])
def test_upgrade_rejects_tied_conflicting_unsequenced_transitions(history):
    with database_engine(URL).connect() as conn, conn.begin():
        p = _seed_legacy_identity(
            conn, "migration-tied-transitions", transition_tie=history
        )
        with (
            pytest.raises(RuntimeError, match="Ambiguous historical alarm transitions"),
            conn.begin_nested(),
        ):
            _run_canonical_migration(conn)
        assert (
            conn.execute(
                sa.text(
                    "SELECT canonical_alarm_id FROM alarm_instances WHERE instance_id=:inst"
                ),
                p,
            ).scalar_one()
            == p["oldkey"]
        )
        assert (
            conn.execute(
                sa.text("SELECT COUNT(*) FROM alarm_events WHERE site_id=:site"),
                p,
            ).scalar_one()
            == 6
        )
        conn.rollback()
