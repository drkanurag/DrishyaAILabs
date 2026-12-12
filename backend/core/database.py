"""Relational database manager with SQLite local fallback and PostgreSQL DDL alignment."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from backend.app.config import settings
from backend.core.security import hash_password

ROOT_DIR = Path(__file__).resolve().parents[2]


def _sqlite_path() -> Path:
    url = settings.DATABASE_URL
    if url.startswith("sqlite:///"):
        return Path(url.replace("sqlite:///", "", 1))
    return ROOT_DIR / "database" / "drishya_local.db"


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    db_path = _sqlite_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_database() -> None:
    """Create tables and seed demonstration plant data if empty."""
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sites (
                site_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                region TEXT,
                timezone TEXT NOT NULL DEFAULT 'UTC',
                environment TEXT NOT NULL DEFAULT 'SIMULATION',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS process_units (
                unit_id TEXT PRIMARY KEY,
                site_id TEXT NOT NULL,
                name TEXT NOT NULL,
                console_id TEXT NOT NULL,
                description TEXT
            );
            CREATE TABLE IF NOT EXISTS assets (
                asset_id TEXT PRIMARY KEY,
                site_id TEXT NOT NULL,
                unit_id TEXT,
                name TEXT NOT NULL,
                asset_type TEXT NOT NULL,
                criticality TEXT NOT NULL DEFAULT 'STANDARD',
                metadata TEXT NOT NULL DEFAULT '{}'
            );
            CREATE TABLE IF NOT EXISTS asset_relationships (
                relationship_id TEXT PRIMARY KEY,
                site_id TEXT NOT NULL,
                source_asset_id TEXT NOT NULL,
                target_asset_id TEXT NOT NULL,
                relationship_type TEXT NOT NULL,
                direction TEXT NOT NULL DEFAULT 'DOWNSTREAM',
                provenance TEXT NOT NULL DEFAULT 'AUTHORIZED_REGISTRY'
            );
            CREATE TABLE IF NOT EXISTS alarm_tags (
                tag_name TEXT PRIMARY KEY,
                site_id TEXT NOT NULL,
                asset_id TEXT,
                console_id TEXT,
                alarm_type TEXT NOT NULL,
                default_priority TEXT NOT NULL DEFAULT 'MEDIUM',
                description TEXT,
                sop_reference TEXT
            );
            CREATE TABLE IF NOT EXISTS alarm_events (
                event_id TEXT PRIMARY KEY,
                source_event_id TEXT NOT NULL,
                site_id TEXT NOT NULL,
                asset_id TEXT,
                console_id TEXT,
                tag_name TEXT NOT NULL,
                alarm_type TEXT NOT NULL,
                state TEXT NOT NULL,
                priority TEXT,
                message TEXT,
                acknowledged_by TEXT,
                acknowledged_at TEXT,
                occurred_at TEXT NOT NULL,
                received_at TEXT NOT NULL,
                provenance TEXT NOT NULL DEFAULT 'SIMULATION',
                raw_payload TEXT NOT NULL DEFAULT '{}',
                UNIQUE(site_id, source_event_id)
            );
            CREATE INDEX IF NOT EXISTS idx_alarm_events_time ON alarm_events(site_id, occurred_at DESC);
            CREATE INDEX IF NOT EXISTS idx_alarm_events_tag_time ON alarm_events(site_id, tag_name, occurred_at DESC);
            CREATE TABLE IF NOT EXISTS quarantined_events (
                quarantine_id TEXT PRIMARY KEY,
                site_id TEXT,
                reason TEXT NOT NULL,
                raw_payload TEXT NOT NULL,
                received_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS incidents (
                incident_id TEXT PRIMARY KEY,
                site_id TEXT NOT NULL,
                title TEXT NOT NULL,
                summary TEXT,
                severity TEXT NOT NULL DEFAULT 'MEDIUM',
                status TEXT NOT NULL DEFAULT 'OPEN',
                asset_id TEXT,
                assigned_to TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS incident_events (
                incident_id TEXT NOT NULL,
                event_id TEXT NOT NULL,
                PRIMARY KEY (incident_id, event_id)
            );
            CREATE TABLE IF NOT EXISTS operator_feedback (
                feedback_id TEXT PRIMARY KEY,
                site_id TEXT NOT NULL,
                target_type TEXT NOT NULL,
                target_id TEXT NOT NULL,
                feedback_category TEXT NOT NULL,
                notes TEXT,
                verified_outcome INTEGER NOT NULL DEFAULT 0,
                submitted_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS investigations (
                investigation_id TEXT PRIMARY KEY,
                site_id TEXT NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                citations TEXT NOT NULL DEFAULT '[]',
                confidence TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS shift_reports (
                report_id TEXT PRIMARY KEY,
                site_id TEXT NOT NULL,
                shift_name TEXT NOT NULL,
                period_start TEXT NOT NULL,
                period_end TEXT NOT NULL,
                summary TEXT NOT NULL,
                generated_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS rationalization_requests (
                request_id TEXT PRIMARY KEY,
                site_id TEXT NOT NULL,
                tag_name TEXT NOT NULL,
                current_priority TEXT NOT NULL,
                proposed_priority TEXT NOT NULL,
                justification TEXT NOT NULL,
                impact_analysis TEXT,
                engineer TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING_REVIEW',
                revision_history TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                role_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_logs (
                audit_id TEXT PRIMARY KEY,
                actor TEXT NOT NULL,
                role_name TEXT NOT NULL,
                action TEXT NOT NULL,
                resource_type TEXT NOT NULL,
                resource_id TEXT,
                details TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );
            """
        )
        _seed_demo_data(conn)


def _seed_demo_data(conn: sqlite3.Connection) -> None:
    now = datetime.now(timezone.utc)
    if conn.execute("SELECT COUNT(*) FROM sites").fetchone()[0] == 0:
        conn.execute(
            "INSERT INTO sites (site_id, name, region, timezone, environment, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            ("sagd-demo-01", "SAGD Demo Plant", "North Operations", "UTC", "SIMULATION", now.isoformat()),
        )

    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        demo_users = [
            ("operator", "Control Room Operator", "operator", "operator123"),
            ("engineer", "Process Control Engineer", "engineer", "engineer123"),
            ("admin", "Plant Systems Admin", "admin", "admin123"),
        ]
        for uname, fname, role, pwd in demo_users:
            conn.execute(
                "INSERT INTO users (user_id, username, full_name, role_name, password_hash, is_active, created_at) VALUES (?, ?, ?, ?, ?, 1, ?)",
                (str(uuid.uuid4()), uname, fname, role, hash_password(pwd), now.isoformat()),
            )

    if conn.execute("SELECT COUNT(*) FROM process_units").fetchone()[0] == 0:
        units = [
            ("unit-evap", "sagd-demo-01", "Evaporator Train A", "CONSOLE-EVAP", "Produced water evaporation and steam recovery"),
            ("unit-sep", "sagd-demo-01", "Separator & Treating", "CONSOLE-SEP", "Oil-water separation and emulsion treating"),
            ("unit-util", "sagd-demo-01", "Utilities & Boilers", "CONSOLE-UTIL", "Steam generation and cooling water circulation"),
        ]
        conn.executemany("INSERT INTO process_units VALUES (?, ?, ?, ?, ?)", units)

    if conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0] == 0:
        assets = [
            ("P-204", "sagd-demo-01", "unit-evap", "Centrifugal Pump P-204", "Pump", "HIGH", '{"rated_pressure_bar": 48}'),
            ("HX-03", "sagd-demo-01", "unit-evap", "Heat Exchanger HX-03", "Heat Exchanger", "HIGH", '{"design_temp_c": 185}'),
            ("V-110", "sagd-demo-01", "unit-sep", "Control Valve V-110", "Valve", "MEDIUM", '{"fail_position": "CLOSED"}'),
            ("T-301", "sagd-demo-01", "unit-sep", "Surge Tank T-301", "Tank", "MEDIUM", '{"capacity_m3": 420}'),
            ("B-102", "sagd-demo-01", "unit-util", "Steam Boiler B-102", "Boiler", "HIGH", '{"steam_tph": 65}'),
        ]
        conn.executemany("INSERT INTO assets VALUES (?, ?, ?, ?, ?, ?, ?)", assets)

    if conn.execute("SELECT COUNT(*) FROM asset_relationships").fetchone()[0] == 0:
        rels = [
            ("rel-1", "sagd-demo-01", "T-301", "P-204", "FEEDS", "DOWNSTREAM", "DEMO_FIXTURE"),
            ("rel-2", "sagd-demo-01", "P-204", "HX-03", "DISCHARGES_TO", "DOWNSTREAM", "DEMO_FIXTURE"),
            ("rel-3", "sagd-demo-01", "HX-03", "V-110", "REGULATED_BY", "DOWNSTREAM", "DEMO_FIXTURE"),
            ("rel-4", "sagd-demo-01", "B-102", "HX-03", "SUPPLIES_STEAM_TO", "DOWNSTREAM", "DEMO_FIXTURE"),
        ]
        conn.executemany("INSERT INTO asset_relationships VALUES (?, ?, ?, ?, ?, ?, ?)", rels)

    if conn.execute("SELECT COUNT(*) FROM alarm_tags").fetchone()[0] == 0:
        tags = [
            ("PI-204A", "sagd-demo-01", "P-204", "CONSOLE-EVAP", "Pressure", "HIGH", "Pump P-204 discharge pressure high", "SOP-EVAP-204: Verify suction valve alignment and check strainer differential pressure."),
            ("TI-303", "sagd-demo-01", "HX-03", "CONSOLE-EVAP", "Temperature", "MEDIUM", "Heat Exchanger HX-03 outlet temperature high", "SOP-EVAP-303: Inspect steam inlet control valve and cooling flow."),
            ("FIC-207", "sagd-demo-01", "V-110", "CONSOLE-SEP", "Flow", "LOW", "Control Valve V-110 flow deviation", "SOP-SEP-110: Check valve positioner feedback and upstream pressure."),
            ("LI-301", "sagd-demo-01", "T-301", "CONSOLE-SEP", "Level", "MEDIUM", "Surge Tank T-301 level high", "SOP-SEP-301: Confirm transfer pump P-204 run status and level transmitter calibration."),
            ("PI-102", "sagd-demo-01", "B-102", "CONSOLE-UTIL", "Pressure", "HIGH", "Steam Boiler B-102 header pressure high", "SOP-UTIL-102: Check fuel gas regulator and steam vent relief setpoint."),
        ]
        conn.executemany("INSERT INTO alarm_tags VALUES (?, ?, ?, ?, ?, ?, ?, ?)", tags)

    if conn.execute("SELECT COUNT(*) FROM alarm_events").fetchone()[0] == 0:
        # Seed realistic 24-hour simulated sequence with a localized chattering burst on PI-204A
        demo_stream = [
            ("PI-204A", "P-204", "CONSOLE-EVAP", "Pressure", "ACTIVE", "HIGH", "Discharge pressure high (simulated)", 18),
            ("PI-204A", "P-204", "CONSOLE-EVAP", "Pressure", "CLEARED", "HIGH", "Discharge pressure cleared (simulated)", 17),
            ("PI-204A", "P-204", "CONSOLE-EVAP", "Pressure", "ACTIVE", "HIGH", "Discharge pressure high (simulated)", 15),
            ("PI-204A", "P-204", "CONSOLE-EVAP", "Pressure", "CLEARED", "HIGH", "Discharge pressure cleared (simulated)", 14),
            ("PI-204A", "P-204", "CONSOLE-EVAP", "Pressure", "ACTIVE", "HIGH", "Discharge pressure high (simulated)", 12),
            ("LI-301", "T-301", "CONSOLE-SEP", "Level", "ACTIVE", "MEDIUM", "Surge tank level high (simulated)", 45),
            ("LI-301", "T-301", "CONSOLE-SEP", "Level", "ACKNOWLEDGED", "MEDIUM", "Level high acknowledged (simulated)", 40),
            ("TI-303", "HX-03", "CONSOLE-EVAP", "Temperature", "ACTIVE", "MEDIUM", "Outlet temperature high (simulated)", 32),
            ("FIC-207", "V-110", "CONSOLE-SEP", "Flow", "ACTIVE", "LOW", "Flow deviation low (simulated)", 28),
            ("PI-102", "B-102", "CONSOLE-UTIL", "Pressure", "ACTIVE", "HIGH", "Boiler header pressure high (simulated)", 24),
            ("PI-204A", "P-204", "CONSOLE-EVAP", "Pressure", "ACTIVE", "HIGH", "Discharge pressure high (simulated)", 8),
            ("TI-303", "HX-03", "CONSOLE-EVAP", "Temperature", "ACTIVE", "MEDIUM", "Outlet temperature high (simulated)", 6),
            ("FIC-207", "V-110", "CONSOLE-SEP", "Flow", "ACTIVE", "MEDIUM", "Valve position deviation (simulated)", 5),
            ("PI-204A", "P-204", "CONSOLE-EVAP", "Pressure", "ACTIVE", "HIGH", "Discharge pressure high (simulated)", 3),
        ]
        # Add 18 earlier background events over the past 18 hours for trend charts
        for h in range(1, 19):
            ts = now - timedelta(hours=h)
            tag, asset, console, atype, state, prio, msg = (
                ("LI-301", "T-301", "CONSOLE-SEP", "Level", "CLEARED", "LOW", "Routine level fluctuation (simulated)")
                if h % 2 == 0
                else ("TI-303", "HX-03", "CONSOLE-EVAP", "Temperature", "CLEARED", "MEDIUM", "Exchanger temp drift (simulated)")
            )
            conn.execute(
                """INSERT INTO alarm_events
                   (event_id, source_event_id, site_id, asset_id, console_id, tag_name, alarm_type, state, priority, message, occurred_at, received_at, provenance, raw_payload)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (str(uuid.uuid4()), f"sim-bg-{h}", "sagd-demo-01", asset, console, tag, atype, state, prio, msg, ts.isoformat(), now.isoformat(), "SIMULATION", "{}"),
            )

        for idx, (tag, asset, console, atype, state, prio, msg, mins_ago) in enumerate(demo_stream):
            ts = now - timedelta(minutes=mins_ago)
            conn.execute(
                """INSERT INTO alarm_events
                   (event_id, source_event_id, site_id, asset_id, console_id, tag_name, alarm_type, state, priority, message, occurred_at, received_at, provenance, raw_payload)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (str(uuid.uuid4()), f"sim-init-{idx}", "sagd-demo-01", asset, console, tag, atype, state, prio, msg, ts.isoformat(), now.isoformat(), "SIMULATION", "{}"),
            )

    if conn.execute("SELECT COUNT(*) FROM incidents").fetchone()[0] == 0:
        incidents = [
            (str(uuid.uuid4()), "sagd-demo-01", "Pump P-204 Repeated Discharge Pressure Chattering", "PI-204A triggered 6+ rapid transitions in 20 minutes on CONSOLE-EVAP.", "HIGH", "INVESTIGATING", "P-204", "Control Room Operator", (now - timedelta(minutes=15)).isoformat(), now.isoformat()),
            (str(uuid.uuid4()), "sagd-demo-01", "Evaporator Train A Thermal Drift", "HX-03 outlet temperature trending upward alongside P-204 instability.", "MEDIUM", "OPEN", "HX-03", "Process Control Engineer", (now - timedelta(hours=2)).isoformat(), now.isoformat()),
            (str(uuid.uuid4()), "sagd-demo-01", "Boiler B-102 Header Pressure Excursion", "Transient pressure spike during steam load shift.", "MEDIUM", "MITIGATED", "B-102", "Control Room Operator", (now - timedelta(hours=5)).isoformat(), now.isoformat()),
        ]
        conn.executemany("INSERT INTO incidents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", incidents)

    if conn.execute("SELECT COUNT(*) FROM rationalization_requests").fetchone()[0] == 0:
        conn.execute(
            "INSERT INTO rationalization_requests VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(uuid.uuid4()),
                "sagd-demo-01",
                "PI-204A",
                "HIGH",
                "HIGH (Add 10s On-Delay + Deadband)",
                "PI-204A accounts for >35% of recent chattering transitions without process trip.",
                "Estimated 42% reduction in nuisance operator alerts on CONSOLE-EVAP (simulation).",
                "Process Control Engineer",
                "PENDING_REVIEW",
                json.dumps([{"timestamp": now.isoformat(), "actor": "engineer", "action": "CREATED"}]),
                now.isoformat(),
            ),
        )


def record_audit(
    conn: sqlite3.Connection,
    actor: str,
    role_name: str,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    conn.execute(
        "INSERT INTO audit_logs (audit_id, actor, role_name, action, resource_type, resource_id, details, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            str(uuid.uuid4()),
            actor,
            role_name,
            action,
            resource_type,
            resource_id,
            json.dumps(details or {}),
            datetime.now(timezone.utc).isoformat(),
        ),
    )
