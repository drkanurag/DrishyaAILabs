"""Shared SQLAlchemy Core transactions. All SQL values are bound parameters."""

from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any

from sqlalchemy import create_engine, event, text
from sqlalchemy.pool import StaticPool

from backend.app.config import ROOT_DIR, settings
from alembic import command
from alembic.config import Config

current_site = ContextVar("site", default=None)


def build_database_url(url):
    if url.startswith(("postgres://", "postgresql://")):
        return "postgresql+psycopg://" + url.split("://", 1)[1]
    if not url.startswith(("sqlite:///", "postgresql+psycopg://")):
        raise RuntimeError("Unsupported database URL")
    return url


@lru_cache(maxsize=8)
def database_engine(url):
    url = build_database_url(url)
    opts = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        opts["connect_args"] = {"check_same_thread": False, "timeout": 15}
        if url.endswith(":memory:"):
            opts["poolclass"] = StaticPool
    else:
        opts.update(pool_size=10, max_overflow=20, pool_recycle=1800)
    engine = create_engine(url, **opts)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def foreign_keys(dbapi, _):
            dbapi.execute("PRAGMA foreign_keys=ON")

    return engine


class Database:
    def __init__(self, conn):
        self.conn = conn

    def _bind_params(self, params):
        values = {f"p{i}": value for i, value in enumerate(params)}
        if self.conn.dialect.name == "sqlite":
            return {
                key: value.isoformat(sep=" ") if isinstance(value, datetime) else value
                for key, value in values.items()
            }
        return values

    def execute(self, sql, params=()):
        query = text(sql)
        result = self.conn.execute(query, self._bind_params(params))
        return result.mappings() if result.returns_rows else result

    def stream(self, sql, params=(), *, batch_size=10000):
        """Stream PostgreSQL results; use SQLite's faster native fetch path."""
        if self.conn.dialect.name == "sqlite":
            return self.execute(sql, params).fetchall()
        connection = self.conn.execution_options(
            stream_results=True, yield_per=batch_size
        )
        result = connection.execute(
            text(sql), {f"p{i}": v for i, v in enumerate(params)}
        )
        return result.mappings() if result.returns_rows else result

    def executemany(self, sql, rows):
        return self.conn.execute(text(sql), [self._bind_params(row) for row in rows])


def set_transaction_site(db: Database, site_id: str | None) -> None:
    if db.conn.dialect.name == "postgresql":
        db.execute("SELECT set_config('drishya.site_id', :p0, true)", (site_id or "",))


def set_transaction_directory(db: Database, auth_user_id: str | None) -> None:
    if db.conn.dialect.name == "postgresql":
        db.execute(
            """SELECT set_config('drishya.auth_user_id', :p0, true),
                      set_config('drishya.site_directory', 'on', true)""",
            (auth_user_id or "",),
        )


@contextmanager
def get_conn(
    *,
    site_id: str | None = None,
    auth_user_id: str | None = None,
    site_directory: bool = False,
):
    with database_engine(settings.DATABASE_URL).begin() as conn:
        db = Database(conn)
        set_transaction_site(
            db,
            ""
            if auth_user_id or site_directory
            else (site_id if site_id is not None else current_site.get()),
        )
        if auth_user_id or site_directory:
            set_transaction_directory(db, auth_user_id)
        yield db


def verify_restricted_runtime(engine):
    # Fail closed even if a password was accidentally issued for an owner or a
    # role which can assume a privileged role. Also reject an unmigrated schema.
    with engine.begin() as conn:
        allowed = conn.execute(
            text("""
            SELECT pg_has_role(current_user, 'drishya_app', 'USAGE')
              AND NOT EXISTS (
                SELECT 1 FROM pg_roles r
                WHERE (r.rolsuper OR r.rolbypassrls OR r.rolcreaterole
                       OR r.oid = (SELECT datdba FROM pg_database WHERE datname=current_database()))
                  AND pg_has_role(current_user, r.oid, 'MEMBER'))
              AND NOT EXISTS (
                SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                WHERE n.nspname='public' AND c.relkind IN ('r','p')
                  AND pg_has_role(current_user, c.relowner, 'MEMBER'))
              AND EXISTS (SELECT 1 FROM pg_policies
                          WHERE schemaname='public' AND policyname='runtime_membership_lookup')
        """)
        ).scalar_one()
    if not allowed:
        raise RuntimeError(
            "PostgreSQL runtime must use a restricted drishya_app login and a migrated schema"
        )


def init_database(*, administration: bool = False):
    settings.validate()
    engine = database_engine(settings.DATABASE_URL)
    if (
        engine.dialect.name == "postgresql"
        and not administration
        and (settings.production or settings.REQUIRE_RESTRICTED_POSTGRES)
    ):
        verify_restricted_runtime(engine)
        return
    config = Config()
    config.set_main_option("script_location", str(ROOT_DIR / "alembic"))
    if engine.dialect.name == "postgresql":
        # Hold a session lock while allowing Alembic to commit each revision.
        # The notification migration creates a PostgreSQL index concurrently,
        # which cannot run inside init_database's previous outer transaction.
        with engine.connect() as conn:
            conn.execute(text("SELECT pg_advisory_lock(725195)"))
            conn.commit()
            try:
                config.attributes["connection"] = conn
                command.upgrade(config, "head")
            finally:
                conn.execute(text("SELECT pg_advisory_unlock(725195)"))
    else:
        with engine.begin() as conn:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            config.attributes["connection"] = conn
            command.upgrade(config, "head")
    if settings.SEED:
        with get_conn() as conn:
            if engine.dialect.name == "postgresql":
                conn.execute("SELECT pg_advisory_xact_lock(725196)")
            _seed_demo_data(conn)


def _seed_demo_data(conn: Database) -> None:
    from backend.core.security import hash_password

    now = datetime.now(timezone.utc)
    if (
        conn.execute("SELECT COUNT(*) AS n FROM sites").fetchone()["n"]
        or conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
    ):
        return
    if not settings.DEMO_PASSWORD:
        raise RuntimeError("Set DRISHYA_DEMO_PASSWORD")
    conn.execute(
        "INSERT INTO sites (site_id, name, region, timezone, environment, created_at) VALUES (:p0, :p1, :p2, :p3, :p4, :p5)",
        (
            "sagd-demo-01",
            "SAGD Demo Plant",
            "North Operations",
            "UTC",
            "SIMULATION",
            now.isoformat(),
        ),
    )

    if conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 0:
        demo_users = [
            ("operator", "Control Room Operator", "operator", settings.DEMO_PASSWORD),
            (
                "engineer",
                "Process Control Engineer",
                "engineer",
                settings.DEMO_PASSWORD,
            ),
            ("admin", "Plant Systems Admin", "admin", settings.DEMO_PASSWORD),
        ]
        for uname, fname, role, pwd in demo_users:
            conn.execute(
                "INSERT INTO users (user_id, username, full_name, role_name, password_hash, is_active, created_at) VALUES (:p0, :p1, :p2, :p3, :p4, 1, :p5)",
                (
                    str(uuid.uuid4()),
                    uname,
                    fname,
                    role,
                    hash_password(pwd),
                    now.isoformat(),
                ),
            )

    if conn.execute("SELECT COUNT(*) AS n FROM process_units").fetchone()["n"] == 0:
        units = [
            (
                "unit-evap",
                "sagd-demo-01",
                "Evaporator Train A",
                "CONSOLE-EVAP",
                "Produced water evaporation and steam recovery",
            ),
            (
                "unit-sep",
                "sagd-demo-01",
                "Separator & Treating",
                "CONSOLE-SEP",
                "Oil-water separation and emulsion treating",
            ),
            (
                "unit-util",
                "sagd-demo-01",
                "Utilities & Boilers",
                "CONSOLE-UTIL",
                "Steam generation and cooling water circulation",
            ),
        ]
        conn.executemany(
            "INSERT INTO process_units VALUES (:p0, :p1, :p2, :p3, :p4)", units
        )

    if conn.execute("SELECT COUNT(*) AS n FROM assets").fetchone()["n"] == 0:
        assets = [
            (
                "P-204",
                "sagd-demo-01",
                "unit-evap",
                "Centrifugal Pump P-204",
                "Pump",
                "HIGH",
                '{"rated_pressure_bar": 48}',
            ),
            (
                "HX-03",
                "sagd-demo-01",
                "unit-evap",
                "Heat Exchanger HX-03",
                "Heat Exchanger",
                "HIGH",
                '{"design_temp_c": 185}',
            ),
            (
                "V-110",
                "sagd-demo-01",
                "unit-sep",
                "Control Valve V-110",
                "Valve",
                "MEDIUM",
                '{"fail_position": "CLOSED"}',
            ),
            (
                "T-301",
                "sagd-demo-01",
                "unit-sep",
                "Surge Tank T-301",
                "Tank",
                "MEDIUM",
                '{"capacity_m3": 420}',
            ),
            (
                "B-102",
                "sagd-demo-01",
                "unit-util",
                "Steam Boiler B-102",
                "Boiler",
                "HIGH",
                '{"steam_tph": 65}',
            ),
        ]
        conn.executemany(
            "INSERT INTO assets VALUES (:p0, :p1, :p2, :p3, :p4, :p5, :p6)", assets
        )

    if (
        conn.execute("SELECT COUNT(*) AS n FROM asset_relationships").fetchone()["n"]
        == 0
    ):
        rels = [
            (
                "rel-1",
                "sagd-demo-01",
                "T-301",
                "P-204",
                "FEEDS",
                "DOWNSTREAM",
                "DEMO_FIXTURE",
            ),
            (
                "rel-2",
                "sagd-demo-01",
                "P-204",
                "HX-03",
                "DISCHARGES_TO",
                "DOWNSTREAM",
                "DEMO_FIXTURE",
            ),
            (
                "rel-3",
                "sagd-demo-01",
                "HX-03",
                "V-110",
                "REGULATED_BY",
                "DOWNSTREAM",
                "DEMO_FIXTURE",
            ),
            (
                "rel-4",
                "sagd-demo-01",
                "B-102",
                "HX-03",
                "SUPPLIES_STEAM_TO",
                "DOWNSTREAM",
                "DEMO_FIXTURE",
            ),
        ]
        conn.executemany(
            "INSERT INTO asset_relationships VALUES (:p0, :p1, :p2, :p3, :p4, :p5, :p6)",
            rels,
        )

    if conn.execute("SELECT COUNT(*) AS n FROM alarm_tags").fetchone()["n"] == 0:
        tags = [
            (
                "PI-204A",
                "sagd-demo-01",
                "P-204",
                "CONSOLE-EVAP",
                "Pressure",
                "HIGH",
                "Pump P-204 discharge pressure high",
                "SOP-EVAP-204: Verify suction valve alignment and check strainer differential pressure.",
            ),
            (
                "TI-303",
                "sagd-demo-01",
                "HX-03",
                "CONSOLE-EVAP",
                "Temperature",
                "MEDIUM",
                "Heat Exchanger HX-03 outlet temperature high",
                "SOP-EVAP-303: Inspect steam inlet control valve and cooling flow.",
            ),
            (
                "FIC-207",
                "sagd-demo-01",
                "V-110",
                "CONSOLE-SEP",
                "Flow",
                "LOW",
                "Control Valve V-110 flow deviation",
                "SOP-SEP-110: Check valve positioner feedback and upstream pressure.",
            ),
            (
                "LI-301",
                "sagd-demo-01",
                "T-301",
                "CONSOLE-SEP",
                "Level",
                "MEDIUM",
                "Surge Tank T-301 level high",
                "SOP-SEP-301: Confirm transfer pump P-204 run status and level transmitter calibration.",
            ),
            (
                "PI-102",
                "sagd-demo-01",
                "B-102",
                "CONSOLE-UTIL",
                "Pressure",
                "HIGH",
                "Steam Boiler B-102 header pressure high",
                "SOP-UTIL-102: Check fuel gas regulator and steam vent relief setpoint.",
            ),
        ]
        conn.executemany(
            "INSERT INTO alarm_tags VALUES (:p0, :p1, :p2, :p3, :p4, :p5, :p6, :p7)",
            tags,
        )

    if conn.execute("SELECT COUNT(*) AS n FROM alarm_events").fetchone()["n"] == 0:
        # Seed realistic 24-hour simulated sequence with a localized chattering burst on PI-204A
        demo_stream = [
            (
                "PI-204A",
                "P-204",
                "CONSOLE-EVAP",
                "Pressure",
                "ACTIVE",
                "HIGH",
                "Discharge pressure high (simulated)",
                18,
            ),
            (
                "PI-204A",
                "P-204",
                "CONSOLE-EVAP",
                "Pressure",
                "CLEARED",
                "HIGH",
                "Discharge pressure cleared (simulated)",
                17,
            ),
            (
                "PI-204A",
                "P-204",
                "CONSOLE-EVAP",
                "Pressure",
                "ACTIVE",
                "HIGH",
                "Discharge pressure high (simulated)",
                15,
            ),
            (
                "PI-204A",
                "P-204",
                "CONSOLE-EVAP",
                "Pressure",
                "CLEARED",
                "HIGH",
                "Discharge pressure cleared (simulated)",
                14,
            ),
            (
                "PI-204A",
                "P-204",
                "CONSOLE-EVAP",
                "Pressure",
                "ACTIVE",
                "HIGH",
                "Discharge pressure high (simulated)",
                12,
            ),
            (
                "LI-301",
                "T-301",
                "CONSOLE-SEP",
                "Level",
                "ACTIVE",
                "MEDIUM",
                "Surge tank level high (simulated)",
                45,
            ),
            (
                "LI-301",
                "T-301",
                "CONSOLE-SEP",
                "Level",
                "ACKNOWLEDGED",
                "MEDIUM",
                "Level high acknowledged (simulated)",
                40,
            ),
            (
                "TI-303",
                "HX-03",
                "CONSOLE-EVAP",
                "Temperature",
                "ACTIVE",
                "MEDIUM",
                "Outlet temperature high (simulated)",
                32,
            ),
            (
                "FIC-207",
                "V-110",
                "CONSOLE-SEP",
                "Flow",
                "ACTIVE",
                "LOW",
                "Flow deviation low (simulated)",
                28,
            ),
            (
                "PI-102",
                "B-102",
                "CONSOLE-UTIL",
                "Pressure",
                "ACTIVE",
                "HIGH",
                "Boiler header pressure high (simulated)",
                24,
            ),
            (
                "PI-204A",
                "P-204",
                "CONSOLE-EVAP",
                "Pressure",
                "ACTIVE",
                "HIGH",
                "Discharge pressure high (simulated)",
                8,
            ),
            (
                "TI-303",
                "HX-03",
                "CONSOLE-EVAP",
                "Temperature",
                "ACTIVE",
                "MEDIUM",
                "Outlet temperature high (simulated)",
                6,
            ),
            (
                "FIC-207",
                "V-110",
                "CONSOLE-SEP",
                "Flow",
                "ACTIVE",
                "MEDIUM",
                "Valve position deviation (simulated)",
                5,
            ),
            (
                "PI-204A",
                "P-204",
                "CONSOLE-EVAP",
                "Pressure",
                "ACTIVE",
                "HIGH",
                "Discharge pressure high (simulated)",
                3,
            ),
        ]
        # Add 18 earlier background events over the past 18 hours for trend charts
        for h in range(1, 19):
            ts = now - timedelta(hours=h)
            tag, asset, console, atype, state, prio, msg = (
                (
                    "LI-301",
                    "T-301",
                    "CONSOLE-SEP",
                    "Level",
                    "CLEARED",
                    "LOW",
                    "Routine level fluctuation (simulated)",
                )
                if h % 2 == 0
                else (
                    "TI-303",
                    "HX-03",
                    "CONSOLE-EVAP",
                    "Temperature",
                    "CLEARED",
                    "MEDIUM",
                    "Exchanger temp drift (simulated)",
                )
            )
            conn.execute(
                """INSERT INTO alarm_events
                   (event_id, source_event_id, site_id, asset_id, console_id, tag_name, alarm_type, state, priority, message, occurred_at, received_at, provenance, raw_payload)
                   VALUES (:p0, :p1, :p2, :p3, :p4, :p5, :p6, :p7, :p8, :p9, :p10, :p11, :p12, :p13)""",
                (
                    str(uuid.uuid4()),
                    f"sim-bg-{h}",
                    "sagd-demo-01",
                    asset,
                    console,
                    tag,
                    atype,
                    state,
                    prio,
                    msg,
                    ts.isoformat(),
                    now.isoformat(),
                    "SIMULATION",
                    "{}",
                ),
            )

        for idx, (tag, asset, console, atype, state, prio, msg, mins_ago) in enumerate(
            demo_stream
        ):
            ts = now - timedelta(minutes=mins_ago)
            conn.execute(
                """INSERT INTO alarm_events
                   (event_id, source_event_id, site_id, asset_id, console_id, tag_name, alarm_type, state, priority, message, occurred_at, received_at, provenance, raw_payload)
                   VALUES (:p0, :p1, :p2, :p3, :p4, :p5, :p6, :p7, :p8, :p9, :p10, :p11, :p12, :p13)""",
                (
                    str(uuid.uuid4()),
                    f"sim-init-{idx}",
                    "sagd-demo-01",
                    asset,
                    console,
                    tag,
                    atype,
                    state,
                    prio,
                    msg,
                    ts.isoformat(),
                    now.isoformat(),
                    "SIMULATION",
                    "{}",
                ),
            )

    if conn.execute("SELECT COUNT(*) AS n FROM incidents").fetchone()["n"] == 0:
        incidents = [
            (
                str(uuid.uuid4()),
                "sagd-demo-01",
                "Pump P-204 Repeated Discharge Pressure Chattering",
                "PI-204A triggered 6+ rapid transitions in 20 minutes on CONSOLE-EVAP.",
                "HIGH",
                "INVESTIGATING",
                "P-204",
                "Control Room Operator",
                (now - timedelta(minutes=15)).isoformat(),
                now.isoformat(),
            ),
            (
                str(uuid.uuid4()),
                "sagd-demo-01",
                "Evaporator Train A Thermal Drift",
                "HX-03 outlet temperature trending upward alongside P-204 instability.",
                "MEDIUM",
                "OPEN",
                "HX-03",
                "Process Control Engineer",
                (now - timedelta(hours=2)).isoformat(),
                now.isoformat(),
            ),
            (
                str(uuid.uuid4()),
                "sagd-demo-01",
                "Boiler B-102 Header Pressure Excursion",
                "Transient pressure spike during steam load shift.",
                "MEDIUM",
                "MITIGATED",
                "B-102",
                "Control Room Operator",
                (now - timedelta(hours=5)).isoformat(),
                now.isoformat(),
            ),
        ]
        conn.executemany(
            "INSERT INTO incidents VALUES (:p0, :p1, :p2, :p3, :p4, :p5, :p6, :p7, :p8, :p9)",
            incidents,
        )

    if (
        conn.execute("SELECT COUNT(*) AS n FROM rationalization_requests").fetchone()[
            "n"
        ]
        == 0
    ):
        conn.execute(
            "INSERT INTO rationalization_requests VALUES (:p0, :p1, :p2, :p3, :p4, :p5, :p6, :p7, :p8, :p9, :p10)",
            (
                str(uuid.uuid4()),
                "sagd-demo-01",
                "PI-204A",
                "HIGH",
                "HIGH (Add 10s On-Delay + Deadband)",
                "Review the repeated PI-204A events in this simulation.",
                "Impact has not been measured.",
                "Process Control Engineer",
                "PENDING_REVIEW",
                json.dumps(
                    [
                        {
                            "timestamp": now.isoformat(),
                            "actor": "engineer",
                            "action": "CREATED",
                        }
                    ]
                ),
                now.isoformat(),
            ),
        )

    conn.execute(
        "INSERT INTO memberships (user_id,site_id,role_name) SELECT user_id,'sagd-demo-01',role_name FROM users WHERE username IN ('operator','engineer','admin')"
    )
    conn.execute(
        "INSERT INTO event_stream(site_id,event_id) SELECT site_id,event_id FROM alarm_events ORDER BY occurred_at,event_id"
    )
    from backend.services.alarm_lifecycle import rebuild_site_instances

    rebuild_site_instances(conn, "sagd-demo-01")


def record_audit(
    conn: Database,
    actor: str,
    role_name: str,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    details: dict[str, Any] | None = None,
    site_id: str | None = None,
) -> None:
    conn.execute(
        "INSERT INTO audit_logs (audit_id, site_id, actor, role_name, action, resource_type, resource_id, details, created_at) VALUES (:p0, :p1, :p2, :p3, :p4, :p5, :p6, :p7, :p8)",
        (
            str(uuid.uuid4()),
            site_id or current_site.get(),
            actor,
            role_name,
            action,
            resource_type,
            resource_id,
            json.dumps(details or {}),
            datetime.now(timezone.utc).isoformat(),
        ),
    )
