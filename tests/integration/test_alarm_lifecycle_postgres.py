"""Lifecycle concurrency and schema tests against a real PostgreSQL database.

Set ``DRISHYA_TEST_POSTGRES_URL`` to a disposable PostgreSQL SQLAlchemy URL.

The module drops and recreates the ``public`` schema in that database. Never
point it at a database that holds records you want to keep.
"""

from __future__ import annotations

import importlib.util
import os
import secrets
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient

from backend.app.config import settings
from backend.app.main import app
from backend.api.routes.alarms import acknowledge_alarm
from backend.core.database import current_site, database_engine, get_conn
from backend.services.alarm_lifecycle import canonical_alarm_id, derive_instance

URL = os.getenv("DRISHYA_TEST_POSTGRES_URL")
PASSWORD = secrets.token_urlsafe(24)
SITE = "sagd-demo-01"
HISTORICAL_MIGRATION_PATH = (
    Path(__file__).resolve().parents[2]
    / "alembic"
    / "versions"
    / "0012_sagd_historical_datasets.py"
)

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
        "ALLOW_EPHEMERAL_SECRET": settings.ALLOW_EPHEMERAL_SECRET,
        "SEED": settings.SEED,
        "DEMO_PASSWORD": settings.DEMO_PASSWORD,
    }
    _clear_schema()
    settings.DATABASE_URL = URL
    settings.ENVIRONMENT = "SIMULATION"
    settings.ALLOW_EPHEMERAL_SECRET = True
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


def test_strict_rls_isolates_sites_and_denies_missing_context(monkeypatch, request):
    from sqlalchemy.engine import make_url

    parsed = make_url(URL)
    runtime_pw = secrets.token_urlsafe(16)
    runtime_role = "drishya_runtime_rls_test"

    admin_engine = database_engine(URL)

    def cleanup_historical_test_rows():
        with admin_engine.begin() as conn:
            conn.execute(
                sa.text(
                    "DELETE FROM historical_alarm_observations WHERE import_id LIKE 'rls-%'"
                )
            )
            conn.execute(
                sa.text("DELETE FROM dataset_revisions WHERE import_id LIKE 'rls-%'")
            )

    request.addfinalizer(cleanup_historical_test_rows)

    with admin_engine.begin() as conn:
        exists = conn.execute(
            sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"),
            {"r": runtime_role},
        ).fetchone()
        pw_literal = runtime_pw.replace("'", "''")
        if not exists:
            conn.execute(
                sa.text(
                    f"CREATE ROLE {runtime_role} LOGIN PASSWORD '{pw_literal}' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS"
                )
            )
        else:
            conn.execute(
                sa.text(
                    f"ALTER ROLE {runtime_role} WITH PASSWORD '{pw_literal}' NOBYPASSRLS"
                )
            )
        conn.execute(sa.text(f"GRANT USAGE ON SCHEMA public TO {runtime_role}"))
        conn.execute(
            sa.text(
                f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {runtime_role}"
            )
        )
        conn.execute(
            sa.text(
                f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {runtime_role}"
            )
        )
        # Seed a second site under admin connection
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            sa.text(
                "INSERT INTO sites(site_id,name,region,timezone,environment,created_at) VALUES ('west-rls','West RLS','West','UTC','SIMULATION',:ts) ON CONFLICT DO NOTHING"
            ),
            {"ts": now_iso},
        )
        conn.execute(
            sa.text(
                "INSERT INTO alarm_events(event_id,source_event_id,site_id,tag_name,alarm_type,state,priority,occurred_at,received_at,provenance,raw_payload) "
                "VALUES (:eid,'rls-west-1','west-rls','WEST-1','Pressure','ACTIVE','HIGH',:ts,:ts,'TEST','{}') ON CONFLICT DO NOTHING"
            ),
            {"eid": str(uuid.uuid4()), "ts": now_iso},
        )
        occurred_at = datetime.now(timezone.utc).replace(tzinfo=None)
        for site_id in (SITE, "west-rls"):
            import_id = f"rls-{site_id}"
            conn.execute(
                sa.text(
                    """INSERT INTO dataset_revisions
                       (site_id, import_id, dataset_name, dataset_version,
                        source_filename, file_sha256, parser_version, status,
                        imported_by, created_at)
                       VALUES (:site, :import_id, 'RLS test', 'v1', 'test.xlsx',
                               :digest, 'test', 'STAGING', 'admin', :created_at)
                       ON CONFLICT (site_id, import_id) DO NOTHING"""
                ),
                {
                    "site": site_id,
                    "import_id": import_id,
                    "digest": (site_id.encode().hex() * 32)[:64],
                    "created_at": now_iso,
                },
            )
            conn.execute(
                sa.text(
                    """INSERT INTO historical_alarm_observations
                       (record_id, site_id, import_id, source_sheet, source_row_id,
                        occurred_at, tag_name, severity, alarm_group, alarm_type,
                        plant_area, is_evaporator, is_3k_series, source_order,
                        row_hash, duplicate_fingerprint, original_values,
                        normalized_values)
                       VALUES (:record_id, :site, :import_id, 'RLS test', 1,
                               :occurred_at, 'RLS-TAG', 3, 'Evap 1', 'Level',
                               'Evap', TRUE, FALSE, 1, :digest, :digest, '{}', '{}')
                       ON CONFLICT (site_id, record_id) DO NOTHING"""
                ),
                {
                    "record_id": f"rls-record-{site_id}",
                    "site": site_id,
                    "import_id": import_id,
                    "occurred_at": occurred_at,
                    "digest": (site_id.encode().hex() * 32)[:64],
                },
            )

    runtime_url = parsed.set(
        username=runtime_role, password=runtime_pw
    ).render_as_string(hide_password=False)
    monkeypatch.setattr(settings, "DATABASE_URL", runtime_url)
    monkeypatch.setattr(settings, "MIGRATION_DATABASE_URL", URL)

    # 1. Missing site context returns 0 rows and denies writes
    tok_none = current_site.set(None)
    try:
        with get_conn() as db:
            assert (
                db.execute("SELECT COUNT(*) AS n FROM alarm_events").fetchone()["n"]
                == 0
            )
            assert (
                db.execute(
                    "SELECT COUNT(*) AS n FROM historical_alarm_observations"
                ).fetchone()["n"]
                == 0
            )
        with pytest.raises(sa.exc.DBAPIError):
            with get_conn() as db:
                db.execute(
                    "INSERT INTO alarm_events(event_id,source_event_id,site_id,tag_name,alarm_type,state,priority,occurred_at,received_at,provenance,raw_payload) "
                    "VALUES (:p0,'rls-deny-1','sagd-demo-01','T1','Pressure','ACTIVE','HIGH',:p1,:p1,'TEST','{}')",
                    (str(uuid.uuid4()), datetime.now(timezone.utc).isoformat()),
                )
    finally:
        current_site.reset(tok_none)

    # 2. Pooled connection reuse across site A -> site B -> None never leaks
    with get_conn(site_id=SITE) as db:
        rows_a = db.execute("SELECT DISTINCT site_id FROM alarm_events").fetchall()
        assert {r["site_id"] for r in rows_a} <= {SITE}
    with get_conn(site_id="west-rls") as db:
        rows_b = db.execute("SELECT DISTINCT site_id FROM alarm_events").fetchall()
        assert {r["site_id"] for r in rows_b} == {"west-rls"}
        history_b = db.execute(
            "SELECT DISTINCT site_id FROM historical_alarm_observations"
        ).fetchall()
        assert {r["site_id"] for r in history_b} == {"west-rls"}
    with get_conn(site_id=SITE) as db:
        history_a = db.execute(
            "SELECT DISTINCT site_id FROM historical_alarm_observations"
        ).fetchall()
        assert {r["site_id"] for r in history_a} == {SITE}
    with get_conn() as db:
        assert db.execute("SELECT COUNT(*) AS n FROM alarm_events").fetchone()["n"] == 0

    # 3. Login + authorized reads still work under restricted runtime role
    with TestClient(app) as client:
        client.get("/api/v1/auth/csrf")
        client.headers["X-CSRF-Token"] = client.cookies["drishya_csrf"]
        res = client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": PASSWORD}
        )
        assert res.status_code == 200
        ev = client.get(f"/api/v1/events?site_id={SITE}&limit=5")
        assert ev.status_code == 200


def test_completed_historical_observation_cannot_move_to_staging_revision():
    engine = database_engine(URL)
    with engine.connect() as conn:
        transaction = conn.begin()
        try:
            now = datetime.now(timezone.utc)
            completed_id = f"completed-{uuid.uuid4()}"
            staging_id = f"staging-{uuid.uuid4()}"
            for import_id in (completed_id, staging_id):
                conn.execute(
                    sa.text(
                        """INSERT INTO dataset_revisions
                           (site_id, import_id, dataset_name, dataset_version,
                            source_filename, file_sha256, parser_version, status,
                            imported_by, created_at)
                           VALUES (:site, :import_id, 'immutability test', :version,
                                   'test.xlsx', :digest, 'test', 'STAGING',
                                   'admin', :created_at)"""
                    ),
                    {
                        "site": SITE,
                        "import_id": import_id,
                        "version": import_id,
                        "digest": uuid.uuid4().hex * 2,
                        "created_at": now,
                    },
                )
            conn.execute(
                sa.text(
                    """INSERT INTO historical_alarm_observations
                       (record_id, site_id, import_id, source_sheet, source_row_id,
                        occurred_at, tag_name, severity, alarm_group, alarm_type,
                        plant_area, is_evaporator, is_3k_series, source_order,
                        row_hash, duplicate_fingerprint, original_values,
                        normalized_values)
                       VALUES (:record_id, :site, :import_id, 'test', 1, :occurred_at,
                               'IMMUTABLE-TAG', 3, 'Evap 1', 'Level', 'Evap',
                               TRUE, FALSE, 1, :digest, :digest, '{}', '{}')"""
                ),
                {
                    "record_id": str(uuid.uuid4()),
                    "site": SITE,
                    "import_id": completed_id,
                    "occurred_at": now.replace(tzinfo=None),
                    "digest": uuid.uuid4().hex * 2,
                },
            )
            conn.execute(
                sa.text(
                    """UPDATE dataset_revisions SET status='COMPLETED'
                       WHERE site_id=:site AND import_id=:import_id"""
                ),
                {"site": SITE, "import_id": completed_id},
            )

            with pytest.raises(sa.exc.DBAPIError):
                with conn.begin_nested():
                    conn.execute(
                        sa.text(
                            """UPDATE historical_alarm_observations
                               SET import_id=:new_import
                               WHERE site_id=:site AND import_id=:old_import"""
                        ),
                        {
                            "new_import": staging_id,
                            "site": SITE,
                            "old_import": completed_id,
                        },
                    )

            current_import_id = conn.execute(
                sa.text(
                    """SELECT import_id FROM historical_alarm_observations
                       WHERE site_id=:site"""
                ),
                {"site": SITE},
            ).scalar_one()
            assert current_import_id == completed_id
        finally:
            transaction.rollback()


def test_historical_downgrade_guard_sees_rows_under_forced_rls():
    spec = importlib.util.spec_from_file_location(
        "sagd_historical_migration", HISTORICAL_MIGRATION_PATH
    )
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = database_engine(URL)
    migration_role = f"drishya_migration_guard_{uuid.uuid4().hex[:12]}"
    with engine.connect() as conn:
        transaction = conn.begin()
        try:
            conn.execute(sa.text(f"CREATE ROLE {migration_role} NOLOGIN NOBYPASSRLS"))
            conn.execute(
                sa.text("GRANT USAGE, CREATE ON SCHEMA public TO " + migration_role)
            )
            now = datetime.now(timezone.utc)
            import_id = f"guard-{uuid.uuid4()}"
            conn.execute(
                sa.text(
                    """INSERT INTO dataset_revisions
                       (site_id, import_id, dataset_name, dataset_version,
                        source_filename, file_sha256, parser_version, status,
                        imported_by, created_at)
                       VALUES (:site, :import_id, 'downgrade guard', :version,
                               'test.xlsx', :digest, 'test', 'STAGING',
                               'admin', :created_at)"""
                ),
                {
                    "site": SITE,
                    "import_id": import_id,
                    "version": import_id,
                    "digest": uuid.uuid4().hex * 2,
                    "created_at": now,
                },
            )
            for table in migration.SITE_TABLES:
                conn.execute(sa.text(f"ALTER TABLE {table} OWNER TO {migration_role}"))
            conn.execute(
                sa.text(
                    f"ALTER FUNCTION reject_sealed_dataset_write() OWNER TO {migration_role}"
                )
            )
            conn.execute(sa.text(f"SET ROLE {migration_role}"))

            with Operations.context(MigrationContext.configure(conn)):
                with pytest.raises(
                    RuntimeError, match="Refusing to drop imported dataset revisions"
                ):
                    migration.downgrade()

            assert (
                conn.execute(
                    sa.text("SELECT COUNT(*) FROM dataset_revisions")
                ).scalar_one()
                == 1
            )
        finally:
            conn.execute(sa.text("RESET ROLE"))
            transaction.rollback()


def test_worker_handover_recovery_two_sites_with_restricted_role(monkeypatch):
    from sqlalchemy.engine import make_url
    from backend import worker

    parsed = make_url(URL)
    runtime_pw = secrets.token_urlsafe(16)
    runtime_role = "drishya_runtime_rls_test"
    pw_literal = runtime_pw.replace("'", "''")

    admin_engine = database_engine(URL)
    with admin_engine.begin() as conn:
        exists = conn.execute(
            sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"),
            {"r": runtime_role},
        ).fetchone()
        if not exists:
            conn.execute(
                sa.text(
                    f"CREATE ROLE {runtime_role} LOGIN PASSWORD '{pw_literal}' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS"
                )
            )
        else:
            conn.execute(
                sa.text(
                    f"ALTER ROLE {runtime_role} WITH PASSWORD '{pw_literal}' NOBYPASSRLS"
                )
            )
        conn.execute(sa.text(f"GRANT USAGE ON SCHEMA public TO {runtime_role}"))
        conn.execute(
            sa.text(
                f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {runtime_role}"
            )
        )
        conn.execute(
            sa.text(
                f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {runtime_role}"
            )
        )
        conn.execute(
            sa.text(f"REVOKE UPDATE, DELETE ON audit_logs FROM {runtime_role}")
        )
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            sa.text(
                "INSERT INTO sites(site_id,name,region,timezone,environment,created_at) "
                "VALUES ('west-rls','West RLS','West','UTC','SIMULATION',:ts) ON CONFLICT DO NOTHING"
            ),
            {"ts": now_iso},
        )
        admin_user = conn.execute(
            sa.text("SELECT user_id FROM users ORDER BY created_at LIMIT 1")
        ).fetchone()
        assert admin_user is not None
        uid = admin_user[0]
        conn.execute(
            sa.text(
                "INSERT INTO memberships(user_id,site_id,role_name) "
                "VALUES (:u,'west-rls','admin') ON CONFLICT DO NOTHING"
            ),
            {"u": uid},
        )
        job_a = str(uuid.uuid4())
        job_b = str(uuid.uuid4())
        conn.execute(
            sa.text(
                "INSERT INTO refresh_jobs(job_id,site_id,status,created_at,user_id,hours) "
                "VALUES (:j1,:s1,'QUEUED',:ts,:u,8), (:j2,'west-rls','QUEUED',:ts,:u,8)"
            ),
            {"j1": job_a, "s1": SITE, "j2": job_b, "ts": now_iso, "u": uid},
        )

    runtime_url = parsed.set(
        username=runtime_role, password=runtime_pw
    ).render_as_string(hide_password=False)
    monkeypatch.setattr(settings, "DATABASE_URL", runtime_url)
    monkeypatch.setattr(settings, "MIGRATION_DATABASE_URL", URL)
    monkeypatch.setenv("DRISHYA_WORKER_SITES", f"{SITE},west-rls")

    # Simulate worker restart/sweep under restricted NOBYPASSRLS credentials.
    worker.sweep_reports()

    with get_conn(site_id=SITE) as db:
        r_a = db.execute(
            "SELECT status FROM refresh_jobs WHERE job_id=:p0", (job_a,)
        ).fetchone()
        rep_a = db.execute(
            "SELECT site_id FROM shift_reports WHERE report_id=:p0", (job_a,)
        ).fetchone()
        cross = db.execute(
            "SELECT status FROM refresh_jobs WHERE job_id=:p0", (job_b,)
        ).fetchone()
        assert r_a["status"] == "COMPLETED"
        assert rep_a["site_id"] == SITE
        assert cross is None

    with get_conn(site_id="west-rls") as db:
        r_b = db.execute(
            "SELECT status FROM refresh_jobs WHERE job_id=:p0", (job_b,)
        ).fetchone()
        rep_b = db.execute(
            "SELECT site_id FROM shift_reports WHERE report_id=:p0", (job_b,)
        ).fetchone()
        assert r_b["status"] == "COMPLETED"
        assert rep_b["site_id"] == "west-rls"


def test_0009_downgrade_restores_0008_rls_and_upgrade_reapplies_strict_rls():
    from alembic import command
    from alembic.config import Config
    from backend.app.config import ROOT_DIR

    config = Config()
    config.set_main_option("script_location", str(ROOT_DIR / "alembic"))
    engine = database_engine(URL)

    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.downgrade(config, "0008_rls_outbox_and_indexes")
        pol = conn.execute(
            sa.text(
                "SELECT qual FROM pg_policies WHERE tablename = 'alarm_events' AND policyname = 'alarm_events_site_scope'"
            )
        ).scalar_one()
        assert "IS NULL" in pol
        relforce = conn.execute(
            sa.text(
                "SELECT relforcerowsecurity FROM pg_class WHERE relname = 'alarm_events'"
            )
        ).scalar_one()
        assert not relforce

        command.upgrade(config, "head")
        pol_strict = conn.execute(
            sa.text(
                "SELECT qual FROM pg_policies WHERE tablename = 'alarm_events' AND policyname = 'alarm_events_site_scope'"
            )
        ).scalar_one()
        assert "IS NULL" not in pol_strict
        relforce_strict = conn.execute(
            sa.text(
                "SELECT relforcerowsecurity FROM pg_class WHERE relname = 'alarm_events'"
            )
        ).scalar_one()
        assert relforce_strict


def test_cross_site_membership_and_engineer_review_under_strict_rls(monkeypatch):
    from sqlalchemy.engine import make_url

    parsed = make_url(URL)
    runtime_pw = secrets.token_urlsafe(16)
    runtime_role = "drishya_runtime_rls_test"
    admin_url = URL

    monkeypatch.setattr(
        settings,
        "DATABASE_URL",
        parsed.set(username=runtime_role, password=runtime_pw).render_as_string(
            hide_password=False
        ),
    )
    monkeypatch.setattr(settings, "MIGRATION_DATABASE_URL", admin_url)

    with database_engine(admin_url).begin() as conn:
        pw_literal = runtime_pw.replace("'", "''")
        conn.execute(
            sa.text(
                f"ALTER ROLE {runtime_role} WITH PASSWORD '{pw_literal}' NOBYPASSRLS"
            )
        )
        admin_id = conn.execute(
            sa.text("SELECT user_id FROM users WHERE username = 'admin'")
        ).scalar_one()
        conn.execute(
            sa.text(
                "INSERT INTO memberships(user_id,site_id,role_name) "
                "VALUES (:u,'west-rls','admin') ON CONFLICT DO NOTHING"
            ),
            {"u": admin_id},
        )

    with TestClient(app) as client:
        client.get("/api/v1/auth/csrf")
        client.headers["X-CSRF-Token"] = client.cookies["drishya_csrf"]
        res = client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": PASSWORD}
        )
        assert res.status_code == 200
        client.headers["X-CSRF-Token"] = client.cookies["drishya_csrf"]

        # Enable engineer_review on selected site and verify resolve_actor() sees True
        rp = client.post("/api/v1/auth/review-policy", json={"engineer_review": True})
        assert rp.status_code == 200
        me = client.get("/api/v1/auth/me").json()
        assert me["engineer_review"] is True

        # Cross-site membership grant succeeds and writes audit logs at both sites
        mem = client.post(
            "/api/v1/auth/membership",
            json={
                "username": "operator",
                "target_site": "west-rls",
                "role": "engineer",
            },
        )
        assert mem.status_code == 200

    with get_conn(site_id="west-rls") as db:
        audit_row = db.execute(
            "SELECT action FROM audit_logs WHERE site_id='west-rls' AND action='MEMBERSHIP_CHANGED'"
        ).fetchone()
        assert audit_row is not None


def test_0010_backfill_preserves_critical_when_membership_row_missing():
    from alembic import command
    from alembic.config import Config
    from backend.app.config import ROOT_DIR

    config = Config()
    config.set_main_option("script_location", str(ROOT_DIR / "alembic"))
    engine = database_engine(URL)

    ev_id = str(uuid.uuid4())
    inst_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()

    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.downgrade(config, "0009_strict_rls_and_runtime_role")
        conn.execute(sa.text("SELECT set_config('app.site_id', :s, true)"), {"s": SITE})
        conn.execute(
            sa.text(
                "INSERT INTO alarm_events(event_id,site_id,source_event_id,asset_id,console_id,tag_name,alarm_type,state,priority,message,occurred_at,received_at,provenance,raw_payload) "
                "VALUES (:eid,:s,'legacy-crit-no-mem','P-204','C1','LEGACY-CRIT','Pressure','ACTIVE','CRITICAL','Legacy critical',:ts,:ts,'TEST','{}')"
            ),
            {"eid": ev_id, "s": SITE, "ts": now_iso},
        )
        conn.execute(
            sa.text(
                "INSERT INTO alarm_instances(instance_id,canonical_alarm_id,site_id,asset_id,console_id,tag_name,alarm_type,activation_event_id,activated_at) "
                "VALUES (:iid,'legacy-crit-canon',:s,'P-204','C1','LEGACY-CRIT','Pressure',:eid,:ts)"
            ),
            {"iid": inst_id, "s": SITE, "eid": ev_id, "ts": now_iso},
        )
        command.upgrade(config, "head")
        eff = conn.execute(
            sa.text(
                "SELECT effective_priority FROM alarm_instances WHERE instance_id = :iid"
            ),
            {"iid": inst_id},
        ).scalar_one()
        assert eff == "CRITICAL"


def test_bootstrap_succeeds_under_strict_rls(monkeypatch):
    from sqlalchemy.engine import make_url
    from backend import bootstrap

    parsed = make_url(URL)
    runtime_pw = secrets.token_urlsafe(16)
    runtime_role = "drishya_runtime_rls_test"

    with database_engine(URL).begin() as conn:
        pw_literal = runtime_pw.replace("'", "''")
        conn.execute(
            sa.text(
                f"ALTER ROLE {runtime_role} WITH PASSWORD '{pw_literal}' NOBYPASSRLS"
            )
        )
        conn.execute(sa.text("TRUNCATE memberships, users CASCADE"))

    monkeypatch.setattr(
        settings,
        "DATABASE_URL",
        parsed.set(username=runtime_role, password=runtime_pw).render_as_string(
            hide_password=False
        ),
    )
    monkeypatch.setattr(settings, "MIGRATION_DATABASE_URL", URL)

    inputs = iter(["bootadmin", "boot-site-01", "Bootstrap Plant"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(inputs))
    monkeypatch.setattr(
        bootstrap, "getpass", lambda _prompt="": "bootstrap-passphrase-16+"
    )

    bootstrap.main()

    with get_conn(site_id="boot-site-01") as db:
        row = db.execute(
            "SELECT action, site_id FROM audit_logs WHERE site_id='boot-site-01' AND action='BOOTSTRAP'"
        ).fetchone()
        assert row is not None
        assert row["site_id"] == "boot-site-01"


def test_0010_and_0011_backfill_and_repair_under_force_rls_and_multi_site():
    from alembic import command
    from alembic.config import Config
    from backend.app.config import ROOT_DIR

    config = Config()
    config.set_main_option("script_location", str(ROOT_DIR / "alembic"))
    engine = database_engine(URL)

    ev_a = str(uuid.uuid4())
    inst_a = str(uuid.uuid4())
    ev_b = str(uuid.uuid4())
    inst_b = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()

    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.downgrade(config, "0009_strict_rls_and_runtime_role")
        conn.execute(sa.text("SELECT set_config('app.site_id', :s, true)"), {"s": SITE})
        conn.execute(
            sa.text(
                "INSERT INTO alarm_events(event_id,site_id,source_event_id,asset_id,console_id,tag_name,alarm_type,state,priority,message,occurred_at,received_at,provenance,raw_payload) "
                "VALUES (:eid,:s,'mig10-a','P-204','C1','MIG10-A','Pressure','ACTIVE','CRITICAL','Crit A',:ts,:ts,'TEST','{}')"
            ),
            {"eid": ev_a, "s": SITE, "ts": now_iso},
        )
        conn.execute(
            sa.text(
                "INSERT INTO alarm_instances(instance_id,canonical_alarm_id,site_id,asset_id,console_id,tag_name,alarm_type,activation_event_id,activated_at,acknowledged_at,acknowledged_by) "
                "VALUES (:iid,'mig10-canon-a',:s,'P-204','C1','MIG10-A','Pressure',:eid,:ts,:ts,'admin')"
            ),
            {"iid": inst_a, "s": SITE, "eid": ev_a, "ts": now_iso},
        )
        conn.execute(sa.text("SELECT set_config('app.site_id', 'west-rls', true)"))
        conn.execute(
            sa.text(
                "INSERT INTO alarm_events(event_id,site_id,source_event_id,asset_id,console_id,tag_name,alarm_type,state,priority,message,occurred_at,received_at,provenance,raw_payload) "
                "VALUES (:eid,'west-rls','mig10-b','P-205','C2','MIG10-B','Temp','ACTIVE','HIGH','High B',:ts,:ts,'TEST','{}')"
            ),
            {"eid": ev_b, "ts": now_iso},
        )
        conn.execute(
            sa.text(
                "INSERT INTO alarm_instances(instance_id,canonical_alarm_id,site_id,asset_id,console_id,tag_name,alarm_type,activation_event_id,activated_at) "
                "VALUES (:iid,'mig10-canon-b','west-rls','P-205','C2','MIG10-B','Temp',:eid,:ts)"
            ),
            {"iid": inst_b, "eid": ev_b, "ts": now_iso},
        )

        # Upgrade to 0010 -> both sites backfilled with 0 NULLs
        command.upgrade(config, "0010_effective_priority")
        conn.execute(sa.text("SELECT set_config('app.site_id', :s, true)"), {"s": SITE})
        assert (
            conn.execute(
                sa.text(
                    "SELECT effective_priority FROM alarm_instances WHERE instance_id = :i"
                ),
                {"i": inst_a},
            ).scalar_one()
            == "CRITICAL"
        )
        # Simulate corrupted non-null effective_priority from earlier 0010
        conn.execute(
            sa.text(
                "UPDATE alarm_instances SET effective_priority = 'MEDIUM' WHERE instance_id = :i"
            ),
            {"i": inst_a},
        )
        # Upgrade to 0011 -> repairs to CRITICAL and preserves ACK
        command.upgrade(config, "head")
        conn.execute(sa.text("SELECT set_config('app.site_id', :s, true)"), {"s": SITE})
        row_a = (
            conn.execute(
                sa.text(
                    "SELECT effective_priority, acknowledged_by FROM alarm_instances WHERE instance_id = :i"
                ),
                {"i": inst_a},
            )
            .mappings()
            .one()
        )
        assert row_a["effective_priority"] == "CRITICAL"
        assert row_a["acknowledged_by"] == "admin"

        conn.execute(sa.text("SELECT set_config('app.site_id', 'west-rls', true)"))
        assert (
            conn.execute(
                sa.text(
                    "SELECT effective_priority FROM alarm_instances WHERE instance_id = :i"
                ),
                {"i": inst_b},
            ).scalar_one()
            == "HIGH"
        )


def test_resolve_actor_loads_per_site_engineer_review_for_multi_site_account(
    monkeypatch,
):
    from backend.core.security import create_access_token, resolve_actor

    with database_engine(URL).begin() as conn:
        conn.execute(sa.text("SELECT set_config('app.site_id', :s, true)"), {"s": SITE})
        conn.execute(
            sa.text(
                "INSERT INTO site_controls(site_id, engineer_review) VALUES (:s, 1) "
                "ON CONFLICT(site_id) DO UPDATE SET engineer_review = 1"
            ),
            {"s": SITE},
        )
        conn.execute(sa.text("SELECT set_config('app.site_id', 'west-rls', true)"))
        conn.execute(
            sa.text(
                "INSERT INTO site_controls(site_id, engineer_review) VALUES ('west-rls', 0) "
                "ON CONFLICT(site_id) DO UPDATE SET engineer_review = 0"
            )
        )
        admin_row = (
            conn.execute(
                sa.text(
                    "SELECT user_id, token_version FROM users ORDER BY created_at LIMIT 1"
                )
            )
            .mappings()
            .one()
        )
        conn.execute(
            sa.text(
                "INSERT INTO memberships(user_id, site_id, role_name) "
                "VALUES (:u, :s, 'admin'), (:u, 'west-rls', 'admin') ON CONFLICT DO NOTHING"
            ),
            {"u": admin_row["user_id"], "s": SITE},
        )

    token = create_access_token(admin_row["user_id"], admin_row["token_version"])
    actor_a = resolve_actor(token, site=SITE)
    actor_b = resolve_actor(token, site="west-rls")
    assert actor_a["engineer_review"] is True
    assert actor_b["engineer_review"] is False
    by_site = {s["site_id"]: s["engineer_review"] for s in actor_a["sites"]}
    assert by_site[SITE] is True
    assert by_site["west-rls"] is False


def test_0014_postgres_downgrade_and_schema_parity():
    from alembic import command
    from alembic.config import Config
    from backend.app.config import ROOT_DIR
    from backend.core.models import Base
    from backend.services.alarm_lifecycle import canonical_alarm_id

    config = Config()
    config.set_main_option("script_location", str(ROOT_DIR / "alembic"))
    engine = database_engine(URL)

    with engine.begin() as conn:
        config.attributes["connection"] = conn
        conn.execute(sa.text("SELECT set_config('app.site_id', :s, true)"), {"s": SITE})
        cid_a = canonical_alarm_id(SITE, None, None, "PG-0014-TAG", "Pressure")
        conn.execute(
            sa.text(
                "INSERT INTO alarm_tags(canonical_alarm_id, tag_name, site_id, alarm_type, default_priority) "
                "VALUES (:cid, 'PG-0014-TAG', :s, 'Pressure', 'HIGH') ON CONFLICT DO NOTHING"
            ),
            {"cid": cid_a, "s": SITE},
        )
        conn.execute(sa.text("SELECT set_config('app.site_id', 'west-rls', true)"))
        cid_b = canonical_alarm_id("west-rls", None, None, "PG-0014-TAG", "Pressure")
        conn.execute(
            sa.text(
                "INSERT INTO alarm_tags(canonical_alarm_id, tag_name, site_id, alarm_type, default_priority) "
                "VALUES (:cid, 'PG-0014-TAG', 'west-rls', 'Pressure', 'HIGH') ON CONFLICT DO NOTHING"
            ),
            {"cid": cid_b},
        )

        # Downgrade to 0013 succeeds with same tag_name across two sites and restores composite PK
        command.downgrade(config, "0013_alarm_identity_v2")
        insp_down = sa.inspect(conn)
        assert set(
            insp_down.get_pk_constraint("alarm_tags")["constrained_columns"]
        ) == {
            "site_id",
            "tag_name",
        }

        # Upgrade back to 0014 and verify schema parity with ORM AlarmTag
        command.upgrade(config, "head")
        insp_up = sa.inspect(conn)
        assert insp_up.get_pk_constraint("alarm_tags")["constrained_columns"] == [
            "canonical_alarm_id"
        ]
        cols_up = {c["name"]: c for c in insp_up.get_columns("alarm_tags")}
        orm_cols = {c.name: c for c in Base.metadata.tables["alarm_tags"].columns}
        assert set(cols_up.keys()) == set(orm_cols.keys())
        assert getattr(cols_up["canonical_alarm_id"]["type"], "length", None) == 512
