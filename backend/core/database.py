"""SQLAlchemy 2.0 database engine, session management, schema initialization, and seeding."""

from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.config import settings
from backend.core.models import (
    AlarmEvent,
    AlarmTag,
    Asset,
    AssetRelationship,
    AuditLog,
    Base,
    DocumentChunk,
    DocumentSource,
    Incident,
    ModelEvaluation,
    ModelRegistry,
    Notification,
    ProcessUnit,
    RationalizationRequest,
    Role,
    Site,
    User,
    UserSiteAccess,
)

ROOT_DIR = Path(__file__).resolve().parents[2]


def build_database_url(url: str) -> str:
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


def _create_sa_engine(raw_url: str) -> Engine:
    db_url = build_database_url(raw_url)
    engine_options: dict[str, Any] = {"pool_pre_ping": True}
    if db_url.startswith("sqlite"):
        if db_url.startswith("sqlite:///"):
            sqlite_path = Path(db_url.replace("sqlite:///", "", 1))
            sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        engine_options["connect_args"] = {"check_same_thread": False}
    else:
        engine_options.update(
            {
                "pool_size": 10,
                "max_overflow": 20,
                "pool_recycle": 1800,
            }
        )
    eng = create_engine(db_url, **engine_options)
    if db_url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return eng


DATABASE_URL = build_database_url(settings.DATABASE_URL)
engine: Engine = _create_sa_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def ensure_engine() -> Engine:
    """Ensure engine matches the current settings.DATABASE_URL (useful across isolated tests)."""
    global DATABASE_URL, engine, SessionLocal
    current_url = build_database_url(settings.DATABASE_URL)
    if current_url != DATABASE_URL:
        engine.dispose()
        DATABASE_URL = current_url
        engine = _create_sa_engine(DATABASE_URL)
        SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    return engine


def get_db() -> Iterator[Session]:
    ensure_engine()
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    ensure_engine()
    db: Session = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _install_postgres_audit_immutability(db: Session) -> None:
    """Install database-level trigger preventing UPDATE/DELETE on audit_logs in PostgreSQL."""
    if db.bind is None or db.bind.dialect.name != "postgresql":
        return
    db.execute(
        text(
            """
            CREATE OR REPLACE FUNCTION prevent_audit_log_mutation()
            RETURNS TRIGGER AS $$
            BEGIN
                RAISE EXCEPTION 'audit_logs is append-only; % is not permitted', TG_OP;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
    )
    db.execute(
        text(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_trigger WHERE tgname = 'trg_audit_logs_immutable'
                ) THEN
                    CREATE TRIGGER trg_audit_logs_immutable
                    BEFORE UPDATE OR DELETE ON audit_logs
                    FOR EACH ROW EXECUTE FUNCTION prevent_audit_log_mutation();
                END IF;
            END $$;
            """
        )
    )


def record_audit(
    db: Session,
    actor: str,
    role_name: str,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    details: dict[str, Any] | None = None,
    site_id: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        audit_id=str(uuid.uuid4()),
        site_id=site_id,
        actor=actor,
        role_name=role_name,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        details=details or {},
        created_at=datetime.now(timezone.utc),
    )
    db.add(entry)
    return entry


def next_stream_seq(db: Session) -> int:
    current = db.execute(select(func.max(AlarmEvent.stream_seq))).scalar()
    return int(current or 0) + 1


def _chunk_text(text_value: str, chunk_size: int = 400) -> list[str]:
    words = text_value.split()
    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0
    for w in words:
        if cur_len + len(w) + 1 > chunk_size and cur:
            chunks.append(" ".join(cur))
            cur = [w]
            cur_len = len(w)
        else:
            cur.append(w)
            cur_len += len(w) + 1
    if cur:
        chunks.append(" ".join(cur))
    return chunks or [text_value]


def _seed_roles_and_users(db: Session) -> None:
    from backend.core.security import ROLE_PERMISSIONS, hash_password

    for role_name, perms in ROLE_PERMISSIONS.items():
        if db.get(Role, f"role-{role_name}") is None:
            db.add(
                Role(
                    role_id=f"role-{role_name}",
                    role_name=role_name,
                    description=f"Standard {role_name} role",
                    permissions=sorted(perms),
                )
            )
    db.flush()

    if not settings.SEED_DEMO_ACCOUNTS:
        return

    demo_users = [
        ("u-op-1", "operator", "Control Room Operator", "operator@drishya.local", "operator", "operator123", ["sagd-demo-01"]),
        ("u-eng-1", "engineer", "Lead Alarm Engineer", "engineer@drishya.local", "engineer", "engineer123", ["sagd-demo-01", "refinery-west-02"]),
        ("u-adm-1", "admin", "Plant Reliability Admin", "admin@drishya.local", "admin", "admin123", ["sagd-demo-01", "refinery-west-02"]),
    ]
    for uid, uname, fname, email, rname, pw, sites in demo_users:
        existing = db.execute(select(User).where(User.username == uname)).scalar_one_or_none()
        if existing is None:
            db.add(
                User(
                    user_id=uid,
                    username=uname,
                    full_name=fname,
                    email=email,
                    role_id=f"role-{rname}",
                    role_name=rname,
                    password_hash=hash_password(pw),
                    is_active=True,
                    token_version=1,
                )
            )
            db.flush()
            for sid in sites:
                if db.get(Site, sid) is not None:
                    db.add(UserSiteAccess(user_id=uid, site_id=sid, access_level="READ_WRITE"))


def _seed_model_registry(db: Session) -> None:
    reg_path = ROOT_DIR / "models" / "registry" / "registry.json"
    if not reg_path.exists():
        return
    try:
        data = json.loads(reg_path.read_text(encoding="utf-8"))
    except Exception:
        return
    for idx, item in enumerate(data.get("models", [])):
        mname = str(item.get("model_name", f"model_{idx}"))
        mver = str(item.get("model_version", "1.0.0"))
        existing = db.execute(
            select(ModelRegistry).where(ModelRegistry.model_name == mname, ModelRegistry.model_version == mver)
        ).scalar_one_or_none()
        if existing is not None:
            continue
        reg_id = f"reg-{mname}-{mver}".replace(".", "_")
        db.add(
            ModelRegistry(
                registry_id=reg_id,
                model_name=mname,
                model_version=mver,
                algorithm=str(item.get("algorithm", "unknown")),
                artifact_path=str(item.get("artifact_path", "")),
                dataset_name=item.get("training_dataset"),
                dataset_hash=item.get("dataset_hash"),
                deployment_status=str(item.get("deployment_status", "EXPERIMENTAL")),
                threshold=float(item.get("threshold", 0.5) or 0.5),
                feature_schema=list(item.get("feature_schema", [])),
                metadata_json=item,
            )
        )
        db.flush()
        for split_key in ("validation_metrics", "test_metrics", "metrics"):
            if isinstance(item.get(split_key), dict):
                db.add(
                    ModelEvaluation(
                        evaluation_id=str(uuid.uuid4()),
                        registry_id=reg_id,
                        site_id="sagd-demo-01",
                        split_name=split_key.replace("_metrics", ""),
                        metrics=item[split_key],
                        calibration=item.get("calibration") or {},
                    )
                )


def seed_demo_data(db: Session) -> None:
    """Populate initial demonstration plant topology, tags, events, SOP docs, and demo users."""
    now = datetime.now(timezone.utc)
    if db.get(Site, "sagd-demo-01") is None:
        db.add(
            Site(
                site_id="sagd-demo-01",
                name="SAGD Thermal Processing Complex (Demo)",
                region="Alberta Oil Sands",
                timezone="UTC",
                environment="SIMULATION",
                flood_entry_threshold=10,
                flood_exit_threshold=5,
                chattering_min_repeats_30m=3,
                created_at=now,
            )
        )
    if db.get(Site, "refinery-west-02") is None:
        db.add(
            Site(
                site_id="refinery-west-02",
                name="Western Hydrocracker & Sulfur Recovery (Sim)",
                region="Gujarat Coast",
                timezone="UTC",
                environment="SIMULATION",
                flood_entry_threshold=12,
                flood_exit_threshold=6,
                chattering_min_repeats_30m=3,
                created_at=now,
            )
        )
    db.flush()

    units = [
        ("UNIT-EVAP", "sagd-demo-01", "Evaporator & Steam Generation", "CONSOLE-EVAP", "Primary thermal evaporator train"),
        ("UNIT-SEP", "sagd-demo-01", "Bitumen Separation & Treating", "CONSOLE-SEP", "High-pressure separator train"),
        ("UNIT-HYDRO", "refinery-west-02", "Hydrocracker Reactor Train", "CONSOLE-HYDRO", "High-pressure hydrocracking unit"),
    ]
    for uid, sid, name, cid, desc in units:
        if db.get(ProcessUnit, uid) is None:
            db.add(ProcessUnit(unit_id=uid, site_id=sid, name=name, console_id=cid, description=desc))
    db.flush()

    assets = [
        ("P-204", "sagd-demo-01", "UNIT-EVAP", "Boiler Feedwater Pump P-204", "Centrifugal Pump", "CRITICAL"),
        ("EV-101", "sagd-demo-01", "UNIT-EVAP", "Evaporator Vessel EV-101", "Evaporator", "CRITICAL"),
        ("HX-305", "sagd-demo-01", "UNIT-EVAP", "Steam Heat Exchanger HX-305", "Heat Exchanger", "HIGH"),
        ("V-402", "sagd-demo-01", "UNIT-SEP", "HP Separator V-402", "Separator", "CRITICAL"),
        ("C-109", "sagd-demo-01", "UNIT-SEP", "Vapor Recovery Compressor C-109", "Compressor", "HIGH"),
        ("R-501", "refinery-west-02", "UNIT-HYDRO", "Hydrocracker Reactor R-501", "Reactor", "CRITICAL"),
        ("K-502", "refinery-west-02", "UNIT-HYDRO", "Recycle Gas Compressor K-502", "Compressor", "CRITICAL"),
    ]
    for aid, sid, uid, name, atype, crit in assets:
        if db.get(Asset, aid) is None:
            db.add(
                Asset(
                    asset_id=aid,
                    site_id=sid,
                    unit_id=uid,
                    name=name,
                    asset_type=atype,
                    criticality=crit,
                    description=f"{name} ({atype}) monitored in {sid}",
                )
            )
    db.flush()

    rels = [
        ("rel-1", "sagd-demo-01", "P-204", "EV-101", "FEEDS"),
        ("rel-2", "sagd-demo-01", "EV-101", "HX-305", "SUPPLIES_STEAM"),
        ("rel-3", "sagd-demo-01", "EV-101", "V-402", "FLOWS_TO"),
        ("rel-4", "sagd-demo-01", "V-402", "C-109", "VAPOR_TO"),
        ("rel-5", "refinery-west-02", "K-502", "R-501", "RECYCLES_HYDROGEN_TO"),
    ]
    for rid, sid, src, dst, rtype in rels:
        if db.get(AssetRelationship, rid) is None:
            db.add(
                AssetRelationship(
                    relationship_id=rid,
                    site_id=sid,
                    source_asset_id=src,
                    target_asset_id=dst,
                    relationship_type=rtype,
                )
            )
    db.flush()

    tags = [
        ("PI-204A", "sagd-demo-01", "P-204", "CONSOLE-EVAP", "Pressure", "HIGH", "Pump P-204 discharge pressure high", "SOP-EVAP-12: Inspect P-204 suction strainer & discharge check valve; verify redundancy pump P-204B."),
        ("LI-101B", "sagd-demo-01", "EV-101", "CONSOLE-EVAP", "Level", "CRITICAL", "Evaporator EV-101 level deviation", "SOP-EVAP-04: Verify level transmitter LI-101B against sight glass and LCV-101 valve travel."),
        ("TI-305C", "sagd-demo-01", "HX-305", "CONSOLE-EVAP", "Temperature", "MEDIUM", "HX-305 outlet temperature drift", "SOP-HX-09: Check steam trap condensate return and fouling delta-T across HX-305."),
        ("PI-402A", "sagd-demo-01", "V-402", "CONSOLE-SEP", "Pressure", "CRITICAL", "Separator V-402 overpressure warning", "SOP-SEP-01: Verify PCV-402 pressure control loop and flare header backpressure immediately."),
        ("VI-109A", "sagd-demo-01", "C-109", "CONSOLE-SEP", "Vibration", "HIGH", "Compressor C-109 bearing vibration", "SOP-COMP-15: Inspect C-109 lube oil header pressure and bearing temperature trend."),
        ("TI-501H", "refinery-west-02", "R-501", "CONSOLE-HYDRO", "Temperature", "CRITICAL", "Reactor R-501 bed hotspot", "SOP-HYD-03: Increase quench hydrogen flow and verify catalyst bed thermocouples."),
    ]
    for tname, sid, aid, cid, atype, prio, desc, sop in tags:
        if db.get(AlarmTag, tname) is None:
            db.add(
                AlarmTag(
                    tag_name=tname,
                    site_id=sid,
                    asset_id=aid,
                    console_id=cid,
                    alarm_type=atype,
                    default_priority=prio,
                    description=desc,
                    sop_reference=sop,
                )
            )
        doc_id = f"doc-sop-{tname}"
        if db.get(DocumentSource, doc_id) is None:
            db.add(
                DocumentSource(
                    document_id=doc_id,
                    site_id=sid,
                    source_type="SOP",
                    title=f"Standard Operating Procedure: {tname}",
                    asset_id=aid,
                    tag_name=tname,
                    content=f"{desc}. {sop}",
                    approved=True,
                )
            )
            db.flush()
            for idx_c, chunk in enumerate(_chunk_text(f"{desc}. {sop}")):
                db.add(
                    DocumentChunk(
                        chunk_id=f"{doc_id}-c{idx_c}",
                        document_id=doc_id,
                        site_id=sid,
                        chunk_index=idx_c,
                        text_content=chunk,
                        keywords=sorted({w.strip(".,:;()").lower() for w in chunk.split() if len(w) > 3}),
                        embedding=[],
                    )
                )
    db.flush()

    existing_events = db.execute(select(func.count()).select_from(AlarmEvent)).scalar() or 0
    if existing_events == 0:
        sample_sequence = [
            ("PI-204A", "P-204", "CONSOLE-EVAP", "Pressure", "ACTIVE", "HIGH", 110, "sagd-demo-01"),
            ("PI-204A", "P-204", "CONSOLE-EVAP", "Pressure", "CLEARED", "HIGH", 104, "sagd-demo-01"),
            ("PI-204A", "P-204", "CONSOLE-EVAP", "Pressure", "ACTIVE", "HIGH", 98, "sagd-demo-01"),
            ("PI-204A", "P-204", "CONSOLE-EVAP", "Pressure", "ACTIVE", "HIGH", 92, "sagd-demo-01"),
            ("LI-101B", "EV-101", "CONSOLE-EVAP", "Level", "ACTIVE", "CRITICAL", 85, "sagd-demo-01"),
            ("TI-305C", "HX-305", "CONSOLE-EVAP", "Temperature", "ACTIVE", "MEDIUM", 70, "sagd-demo-01"),
            ("PI-402A", "V-402", "CONSOLE-SEP", "Pressure", "ACTIVE", "CRITICAL", 45, "sagd-demo-01"),
            ("VI-109A", "C-109", "CONSOLE-SEP", "Vibration", "ACTIVE", "HIGH", 25, "sagd-demo-01"),
            ("PI-204A", "P-204", "CONSOLE-EVAP", "Pressure", "ACTIVE", "HIGH", 12, "sagd-demo-01"),
            ("TI-501H", "R-501", "CONSOLE-HYDRO", "Temperature", "ACTIVE", "CRITICAL", 18, "refinery-west-02"),
        ]
        for idx, (tname, aid, cid, atype, st, prio, mins_ago, sid) in enumerate(sample_sequence, start=1):
            ts = now - timedelta(minutes=mins_ago)
            db.add(
                AlarmEvent(
                    event_id=str(uuid.uuid4()),
                    stream_seq=idx,
                    source_event_id=f"seed-{sid}-{idx}",
                    site_id=sid,
                    asset_id=aid,
                    console_id=cid,
                    tag_name=tname,
                    alarm_type=atype,
                    state=st,
                    priority=prio,
                    message=f"Seeded {atype} alarm on {tname} ({aid})",
                    occurred_at=ts,
                    received_at=ts,
                    provenance="SIMULATION",
                    raw_payload={"seeded": True},
                )
            )

    if db.execute(select(func.count()).select_from(Incident)).scalar() == 0:
        db.add(
            Incident(
                incident_id="inc-seed-001",
                site_id="sagd-demo-01",
                title="EV-101 Level Oscillation Following P-204 Chattering",
                summary="Repeated PI-204A discharge spikes preceded LI-101B level trip warning on Evaporator EV-101.",
                severity="HIGH",
                status="INVESTIGATING",
                asset_id="EV-101",
                assigned_to="engineer",
                root_cause_status="HYPOTHESIS",
                created_at=now - timedelta(hours=2),
                updated_at=now - timedelta(minutes=30),
            )
        )

    if db.execute(select(func.count()).select_from(RationalizationRequest)).scalar() == 0:
        db.add(
            RationalizationRequest(
                request_id="rat-seed-001",
                site_id="sagd-demo-01",
                tag_name="TI-305C",
                current_priority="MEDIUM",
                proposed_priority="LOW",
                justification="Repeated minor condensate drift without safety impact; recommend deadband tuning.",
                impact_analysis="Estimated 18% reduction in non-actionable CONSOLE-EVAP alarms.",
                status="PENDING_REVIEW",
                submitted_by="engineer",
            )
        )

    if db.execute(select(func.count()).select_from(Notification)).scalar() == 0:
        db.add(
            Notification(
                notification_id="notif-seed-001",
                site_id="sagd-demo-01",
                category="CHATTERING_WARNING",
                priority="HIGH",
                title="Chattering detected on PI-204A",
                message="PI-204A triggered repeated high-pressure alarms on Boiler Feedwater Pump P-204.",
                resource_type="ALARM_TAG",
                resource_id="PI-204A",
                is_read=False,
            )
        )

    _seed_roles_and_users(db)
    _seed_model_registry(db)


def init_database() -> None:
    """Initialize schema (via SQLAlchemy metadata for local/dev + PG triggers) and seed baseline data."""
    settings.validate_startup()
    eng = ensure_engine()
    Base.metadata.create_all(bind=eng)
    with session_scope() as db:
        _install_postgres_audit_immutability(db)
        seed_demo_data(db)
