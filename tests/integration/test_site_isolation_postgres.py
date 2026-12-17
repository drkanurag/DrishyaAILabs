"""Site-isolation row-level security tests with real restricted roles.

Set ``DRISHYA_TEST_POSTGRES_URL`` to a PostgreSQL URL that points at a throwaway
test database, for example the local address ``127.0.0.1:5432`` with database
``drishya_test``.

The module drops and recreates the ``public`` schema in that database. Never
point it at a database that holds records you want to keep.

The tests connect with two login roles that are members of the restricted roles
created by migration ``0008_site_isolation_rls``. Neither role can bypass row
level security, so every result proves that PostgreSQL itself filtered the rows.
"""

from __future__ import annotations

import os
import secrets
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from backend.app.config import settings
from backend.app.main import app
from backend.core.database import Database, database_engine
from backend.services.alarm_lifecycle import derive_instance

URL = os.getenv("DRISHYA_TEST_POSTGRES_URL")
PASSWORD = secrets.token_hex(16)
SETTING = "drishya.site_id"
SITE = "sagd-demo-01"
OTHER_SITE = "site-b"
APP_ROLE = "drishya_app_test"
READONLY_ROLE = "drishya_readonly_test"

pytestmark = pytest.mark.skipif(
    not URL,
    reason="Set DRISHYA_TEST_POSTGRES_URL to run PostgreSQL site-isolation tests",
)


def _clear_schema() -> None:
    engine = database_engine(URL)
    with engine.begin() as conn:
        conn.execute(sa.text("DROP SCHEMA public CASCADE"))
        conn.execute(sa.text("CREATE SCHEMA public"))
    engine.dispose()


def _seed_second_site() -> None:
    with database_engine(URL).begin() as conn:
        conn.execute(
            sa.text(
                """INSERT INTO sites (site_id, name, created_at)
                   VALUES (:site_id, 'Second Site', :created_at)"""
            ),
            {"site_id": OTHER_SITE, "created_at": datetime.now(timezone.utc)},
        )
        conn.execute(
            sa.text(
                """INSERT INTO alarm_events (event_id, source_event_id, site_id, tag_name,
                       alarm_type, state, priority, occurred_at, received_at,
                       provenance, raw_payload)
                   VALUES (:event_id, 'other-1', :site_id, 'B-ONLY', 'Pressure',
                       'ACTIVE', 'HIGH', :occurred_at, :occurred_at, 'TEST', '{}')"""
            ),
            {
                "event_id": "event-site-b",
                "site_id": OTHER_SITE,
                "occurred_at": datetime.now(timezone.utc),
            },
        )
        conn.execute(
            sa.text(
                """INSERT INTO alarm_instances (instance_id, canonical_alarm_id,
                       site_id, tag_name, activation_event_id, activated_at)
                   VALUES (:instance_id, :identity, :site_id, 'B-ONLY',
                       'event-site-b', :activated_at)"""
            ),
            {
                "instance_id": "instance-site-b",
                "identity": f"{OTHER_SITE}|-|-|B-ONLY|Pressure",
                "site_id": OTHER_SITE,
                "activated_at": datetime.now(timezone.utc),
            },
        )
        conn.execute(
            sa.text(
                """INSERT INTO alarm_instance_events (site_id, event_id, instance_id)
                   VALUES (:site_id, 'event-site-b', 'instance-site-b')"""
            ),
            {"site_id": OTHER_SITE},
        )


def _create_login_role(role: str, parent: str) -> None:
    password = secrets.token_hex(16)
    with database_engine(URL).begin() as conn:
        conn.execute(sa.text(f'DROP ROLE IF EXISTS "{role}"'))
        conn.execute(
            sa.text(
                f"""CREATE ROLE "{role}" LOGIN PASSWORD '{password}' IN ROLE {parent}"""
            )
        )
    url = sa.make_url(URL).set(username=role, password=password)
    engine = sa.create_engine(url.render_as_string(hide_password=False))
    return engine, password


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
    # The lifespan runs Alembic to head (including 0008) and seeds one site.
    with TestClient(app):
        pass
    _seed_second_site()
    yield
    for key, value in saved.items():
        setattr(settings, key, value)
    database_engine(URL).dispose()


@pytest.fixture(scope="module")
def app_engine():
    engine, _ = _create_login_role(APP_ROLE, "drishya_app")
    yield engine
    engine.dispose()


@pytest.fixture(scope="module")
def readonly_engine():
    engine, _ = _create_login_role(READONLY_ROLE, "drishya_readonly")
    yield engine
    engine.dispose()


@contextmanager
def _as(engine, site: str | None = None):
    """Open a restricted-role transaction, optionally bound to one site."""
    with engine.begin() as conn:
        if site is not None:
            conn.execute(
                sa.text("SELECT set_config(:name, :site, true)"),
                {"name": SETTING, "site": site},
            )
        yield conn


def _owner_count(table: str, site: str) -> int:
    with database_engine(URL).begin() as conn:
        return conn.execute(
            sa.text(f"SELECT COUNT(*) FROM {table} WHERE site_id = :site"),
            {"site": site},
        ).scalar_one()


def _actor() -> dict:
    return {"username": "admin", "role": "admin", "site_id": SITE}


def test_restricted_roles_cannot_bypass_row_level_security(app_engine, readonly_engine):
    assert app_engine is not None and readonly_engine is not None
    with database_engine(URL).begin() as conn:
        rows = conn.execute(
            sa.text(
                """SELECT rolname, rolsuper, rolbypassrls FROM pg_roles
                   WHERE rolname = ANY(:names)"""
            ),
            {"names": ["drishya_app", "drishya_readonly", APP_ROLE, READONLY_ROLE]},
        ).all()
    assert len(rows) == 4
    for name, is_super, bypasses in rows:
        assert is_super is False, name
        assert bypasses is False, name


def test_every_site_owned_table_has_a_policy():
    with database_engine(URL).begin() as conn:
        covered = set(
            conn.execute(
                sa.text(
                    """SELECT tablename FROM pg_policies
                       WHERE schemaname = 'public'
                         AND policyname = 'site_isolation' AND cmd = 'ALL'"""
                )
            ).scalars()
        )
        forced = set(
            conn.execute(
                sa.text(
                    """SELECT tablename FROM pg_tables
                       WHERE schemaname = 'public' AND rowsecurity"""
                )
            ).scalars()
        )
    for table in (
        "sites",
        "alarm_events",
        "alarm_instances",
        "alarm_instance_events",
        "notifications",
    ):
        assert table in covered, table
        assert table in forced, table


def test_reads_are_limited_to_the_session_site(app_engine):
    expected = _owner_count("alarm_instances", SITE)
    assert expected > 0
    with _as(app_engine, SITE) as conn:
        rows = conn.execute(sa.text("SELECT site_id FROM alarm_instances")).scalars()
        assert set(rows) == {SITE}
        count = conn.execute(
            sa.text("SELECT COUNT(*) FROM alarm_instances")
        ).scalar_one()
        members = conn.execute(
            sa.text("SELECT site_id FROM alarm_instance_events")
        ).scalars()
        assert set(members) <= {SITE}
    assert count == expected

    with _as(app_engine, OTHER_SITE) as conn:
        rows = conn.execute(
            sa.text("SELECT site_id, instance_id FROM alarm_instances")
        ).all()
    assert [row.site_id for row in rows] == [OTHER_SITE]
    assert [row.instance_id for row in rows] == ["instance-site-b"]


def test_without_a_site_setting_no_site_rows_are_visible(app_engine):
    with _as(app_engine) as conn:
        for table in ("alarm_instances", "alarm_instance_events", "sites"):
            assert (
                conn.execute(sa.text(f"SELECT COUNT(*) FROM {table}")).scalar_one() == 0
            ), table


def test_cross_site_insert_is_rejected(app_engine):
    with pytest.raises(Exception) as rejected:
        with _as(app_engine, SITE) as conn:
            conn.execute(
                sa.text(
                    """INSERT INTO notifications (notification_id, site_id, category,
                           priority, message, created_at)
                       VALUES (:id, :site_id, 'TEST', 'LOW', 'cross site', :now)"""
                ),
                {
                    "id": str(uuid.uuid4()),
                    "site_id": OTHER_SITE,
                    "now": datetime.now(timezone.utc),
                },
            )
    assert "row-level security" in str(rejected.value).lower()

    own_id = str(uuid.uuid4())
    with _as(app_engine, SITE) as conn:
        conn.execute(
            sa.text(
                """INSERT INTO notifications (notification_id, site_id, category,
                       priority, message, created_at)
                   VALUES (:id, :site_id, 'TEST', 'LOW', 'own site', :now)"""
            ),
            {"id": own_id, "site_id": SITE, "now": datetime.now(timezone.utc)},
        )
        visible = conn.execute(
            sa.text("SELECT COUNT(*) FROM notifications WHERE notification_id = :id"),
            {"id": own_id},
        ).scalar_one()
    assert visible == 1


def test_cross_site_update_and_delete_affect_no_rows(app_engine):
    instances_before = _owner_count("alarm_instances", OTHER_SITE)
    members_before = _owner_count("alarm_instance_events", OTHER_SITE)

    with _as(app_engine, SITE) as conn:
        updated = conn.execute(
            sa.text(
                """UPDATE alarm_instances SET tag_name = 'TAMPERED'
                   WHERE site_id = :site"""
            ),
            {"site": OTHER_SITE},
        ).rowcount
        deleted = conn.execute(
            sa.text("DELETE FROM alarm_instance_events WHERE site_id = :site"),
            {"site": OTHER_SITE},
        ).rowcount

    assert updated == 0
    assert deleted == 0
    assert _owner_count("alarm_instances", OTHER_SITE) == instances_before
    assert _owner_count("alarm_instance_events", OTHER_SITE) == members_before


def test_readonly_role_reads_one_site_and_cannot_write(readonly_engine):
    with _as(readonly_engine, SITE) as conn:
        rows = conn.execute(sa.text("SELECT site_id FROM alarm_instances")).scalars()
        assert set(rows) <= {SITE}
    with pytest.raises(Exception) as rejected:
        with _as(readonly_engine, SITE) as conn:
            conn.execute(
                sa.text(
                    """INSERT INTO notifications (notification_id, site_id, category,
                           priority, message, created_at)
                       VALUES (:id, :site_id, 'TEST', 'LOW', 'read only', :now)"""
                ),
                {
                    "id": str(uuid.uuid4()),
                    "site_id": SITE,
                    "now": datetime.now(timezone.utc),
                },
            )
    assert "permission denied" in str(rejected.value).lower()


def test_app_role_cannot_read_migration_state(app_engine):
    with pytest.raises(Exception) as rejected:
        with _as(app_engine, SITE) as conn:
            conn.execute(sa.text("SELECT version_num FROM alembic_version")).all()
    assert "permission denied" in str(rejected.value).lower()


def test_app_role_runs_the_lifecycle_inside_its_site(app_engine):
    event = {
        "event_id": str(uuid.uuid4()),
        "source_event_id": f"rls-{uuid.uuid4()}",
        "site_id": SITE,
        "asset_id": None,
        "console_id": None,
        "tag_name": "RLS-LIFECYCLE",
        "alarm_type": "Pressure",
        "state": "ACTIVE",
        "priority": "HIGH",
        "message": "site isolation lifecycle",
        "occurred_at": datetime.now(timezone.utc),
        "received_at": datetime.now(timezone.utc),
    }
    with _as(app_engine, SITE) as conn:
        conn.execute(
            sa.text(
                """INSERT INTO alarm_events (event_id, source_event_id, site_id, tag_name,
                       alarm_type, state, priority, message, occurred_at,
                       received_at, provenance, raw_payload)
                   VALUES (:event_id, :source_event_id, :site_id, :tag_name,
                       :alarm_type, :state, :priority, :message, :occurred_at,
                       :received_at, 'TEST', '{}')"""
            ),
            event,
        )
        result = derive_instance(Database(conn), event)
        assert result["status"] == "ACTIVATED"
        again = derive_instance(Database(conn), event)
        assert again["status"] == "ALREADY_ACTIVE"
        assert again["instance_id"] == result["instance_id"]
        members = conn.execute(
            sa.text(
                """SELECT COUNT(*) FROM alarm_instance_events
                   WHERE site_id = :site AND instance_id = :instance"""
            ),
            {"site": SITE, "instance": result["instance_id"]},
        ).scalar_one()
        assert members == 1


def test_api_uses_restricted_login_and_scopes_reused_connections(
    app_engine, monkeypatch
):
    from backend.core.database import get_conn, verify_restricted_runtime

    with pytest.raises(RuntimeError, match="restricted"):
        verify_restricted_runtime(database_engine(URL))
    monkeypatch.setattr(
        settings, "DATABASE_URL", app_engine.url.render_as_string(hide_password=False)
    )
    monkeypatch.setattr(settings, "REQUIRE_RESTRICTED_POSTGRES", True)
    monkeypatch.setattr(settings, "SEED", False)
    with TestClient(app) as client:
        client.get("/api/v1/auth/csrf")
        client.headers["X-CSRF-Token"] = client.cookies["drishya_csrf"]
        assert client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": PASSWORD}
        ).is_success
        assert (
            client.get("/api/v1/alarms/unresolved?site_id=" + OTHER_SITE).status_code
            == 403
        )
        client.headers["X-CSRF-Token"] = client.cookies["drishya_csrf"]
        routed = client.post(
            "/api/v1/notification-routes/test",
            json={"category": "INFORMATIONAL", "recipient": "admin"},
        )
        assert routed.is_success, routed.text
        enqueued = client.post(
            "/api/v1/notifications/enqueue",
            json={
                "category": "INFORMATIONAL",
                "entity_id": f"pg-enqueue-{uuid.uuid4()}",
                "recipient": "admin",
                "inbox_category": "INFORMATIONAL",
                "priority": "MEDIUM",
                "message": "PostgreSQL enqueue integration",
            },
        )
        assert enqueued.is_success, enqueued.text
        simulated = client.post("/api/v1/events/simulate?count=3")
        assert simulated.is_success, simulated.text
        assert len(simulated.json()["results"]) == 3
        critical_notice = client.post(
            "/api/v1/events",
            json={
                "source_event_id": f"notification-rls-{uuid.uuid4()}",
                "site_id": SITE,
                "tag_name": "RLS-NOTIFICATION-TEST",
                "alarm_type": "Pressure",
                "state": "ACTIVE",
                "priority": "CRITICAL",
                "occurred_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        assert critical_notice.is_success, critical_notice.text
        with _as(app_engine, SITE) as conn:
            deliveries = (
                conn.execute(
                    sa.text(
                        "SELECT delivery_id FROM notification_deliveries "
                        "WHERE category='CRITICAL_ALARM' ORDER BY created_at DESC LIMIT 3"
                    )
                )
                .scalars()
                .all()
            )
            assert len(deliveries) == 3
        delivery_params = {f"id{i}": value for i, value in enumerate(deliveries)}
        delivery_slots = ",".join(f":id{i}" for i in range(len(deliveries)))
        with _as(app_engine, SITE) as conn:
            assert (
                conn.execute(
                    sa.text(
                        "SELECT COUNT(*) FROM notifications WHERE notification_id IN ("
                        + delivery_slots
                        + ")"
                    ),
                    delivery_params,
                ).scalar_one()
                == 0
            )
        with _as(app_engine, OTHER_SITE) as conn:
            assert (
                conn.execute(
                    sa.text(
                        "SELECT COUNT(*) FROM notification_deliveries "
                        "WHERE delivery_id IN (" + delivery_slots + ")"
                    ),
                    delivery_params,
                ).scalar_one()
                == 0
            )
        allowed = client.get("/api/v1/alarms/unresolved")
        assert allowed.is_success, allowed.text
        assert allowed.json()["items"]
        assert all(item["tag_name"] != "B-ONLY" for item in allowed.json()["items"])

        report_response = client.get("/api/v1/reports/shift")
        assert report_response.is_success, report_response.text
        unresolved = report_response.json()["unresolved_alarms"]
        assert unresolved
        assert all(item["tag_name"] != "B-ONLY" for item in unresolved)
        assert client.get("/api/v1/metrics/overview").json()["kpis"][
            "active_alarms"
        ] == len(unresolved)
        # Stored handovers serialize the query result, unlike the FastAPI GET response.
        saved = client.post("/api/v1/handovers")
        assert saved.is_success, saved.text

        with get_conn(site_id=OTHER_SITE) as db:
            assert (
                db.execute("SELECT COUNT(*) n FROM alarm_events").fetchone()["n"] == 1
            )
        with get_conn() as db:
            assert (
                db.execute("SELECT COUNT(*) n FROM alarm_events").fetchone()["n"] == 0
            )

    # Keep this shared PostgreSQL module's later queue-claim test independent
    # from the automatic deliveries created above.
    from backend.services.notifications import deliver_inbox_batch

    assert deliver_inbox_batch(SITE) >= 3
    with _as(app_engine, SITE) as conn:
        assert (
            conn.execute(
                sa.text(
                    "SELECT COUNT(*) FROM notifications WHERE notification_id IN ("
                    + delivery_slots
                    + ")"
                ),
                delivery_params,
            ).scalar_one()
            == 3
        )


def test_concurrent_notification_enqueue_and_claim_are_atomic(app_engine):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from backend.services.governance import notification_enqueue
    from backend.services.notifications import claim_delivery, finish_delivery

    def concurrently(operation):
        barrier = Barrier(4)

        def call():
            with _as(app_engine, SITE) as conn:
                barrier.wait(timeout=10)
                return operation(Database(conn))

        with ThreadPoolExecutor(max_workers=4) as pool:
            return [
                item.result(timeout=20)
                for item in [pool.submit(call) for _ in range(4)]
            ]

    entity = f"test-{uuid.uuid4()}"
    roles = concurrently(
        lambda db: notification_enqueue(
            db,
            SITE,
            "MAINTENANCE",
            entity,
            "admin",
            inbox_category="MAINTENANCE",
            priority="MEDIUM",
            message="Maintenance event",
        )
    )
    assert sorted(row["status"] for row in roles) == ["DEDUPED"] * 3 + ["PENDING"]
    did = next(row["delivery_id"] for row in roles if row["status"] == "PENDING")
    now = datetime.now(timezone.utc)
    with _as(app_engine, OTHER_SITE) as conn:
        assert claim_delivery(Database(conn), SITE, now) is None
    claims = [
        item for item in concurrently(lambda db: claim_delivery(db, SITE, now)) if item
    ]
    assert len(claims) == 1
    assert claims[0]["delivery_id"] == did
    with _as(app_engine, SITE) as conn:
        assert finish_delivery(Database(conn), SITE, claims[0], now, delivered=True)
    with _as(app_engine, SITE) as conn:
        actions = (
            conn.execute(
                sa.text(
                    "SELECT action FROM audit_logs WHERE resource_id=:id ORDER BY created_at"
                ),
                {"id": did},
            )
            .scalars()
            .all()
        )
    assert actions == [
        "NOTIFICATION_ENQUEUED",
        "NOTIFICATION_CLAIMED",
        "NOTIFICATION_DELIVERED",
    ]
    with _as(app_engine, OTHER_SITE) as conn:
        assert (
            conn.execute(
                sa.text("SELECT COUNT(*) FROM audit_logs WHERE resource_id=:id"),
                {"id": did},
            ).scalar_one()
            == 0
        )
