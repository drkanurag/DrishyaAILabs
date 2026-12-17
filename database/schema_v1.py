"""Frozen revision 0001, also used for local SQLite bootstrapping."""

from sqlalchemy import (
    Column,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    Table,
    Text,
    UniqueConstraint,
    inspect,
    text,
)

metadata = MetaData()

sites = Table(
    "sites",
    metadata,
    Column("site_id", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("region", Text),
    Column("timezone", Text, nullable=False, server_default=text("'UTC'")),
    Column("environment", Text, nullable=False, server_default=text("'SIMULATION'")),
    Column("created_at", Text, nullable=False),
)

process_units = Table(
    "process_units",
    metadata,
    Column("unit_id", Text, primary_key=True),
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column("name", Text, nullable=False),
    Column("console_id", Text, nullable=False),
    Column("description", Text),
)

assets = Table(
    "assets",
    metadata,
    Column("asset_id", Text, primary_key=True),
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column("unit_id", Text, ForeignKey("process_units.unit_id")),
    Column("name", Text, nullable=False),
    Column("asset_type", Text, nullable=False),
    Column("criticality", Text, nullable=False, server_default=text("'STANDARD'")),
    Column("metadata", Text, nullable=False, server_default=text("'{}'")),
)

asset_relationships = Table(
    "asset_relationships",
    metadata,
    Column("relationship_id", Text, primary_key=True),
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column("source_asset_id", Text, ForeignKey("assets.asset_id"), nullable=False),
    Column("target_asset_id", Text, ForeignKey("assets.asset_id"), nullable=False),
    Column("relationship_type", Text, nullable=False),
    Column("direction", Text, nullable=False, server_default=text("'DOWNSTREAM'")),
    Column(
        "provenance", Text, nullable=False, server_default=text("'AUTHORIZED_REGISTRY'")
    ),
)

alarm_tags = Table(
    "alarm_tags",
    metadata,
    Column("tag_name", Text, nullable=False),
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column("asset_id", Text, ForeignKey("assets.asset_id")),
    Column("console_id", Text),
    Column("alarm_type", Text, nullable=False),
    Column("default_priority", Text, nullable=False, server_default=text("'MEDIUM'")),
    Column("description", Text),
    Column("sop_reference", Text),
    PrimaryKeyConstraint("site_id", "tag_name"),
)

alarm_events = Table(
    "alarm_events",
    metadata,
    Column("event_id", Text, primary_key=True),
    Column("source_event_id", Text, nullable=False),
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column("asset_id", Text),
    Column("console_id", Text),
    Column("tag_name", Text, nullable=False),
    Column("alarm_type", Text, nullable=False),
    Column("state", Text, nullable=False),
    Column("priority", Text),
    Column("message", Text),
    Column("acknowledged_by", Text),
    Column("acknowledged_at", Text),
    Column("occurred_at", Text, nullable=False),
    Column("received_at", Text, nullable=False),
    Column("provenance", Text, nullable=False, server_default=text("'SIMULATION'")),
    Column("raw_payload", Text, nullable=False, server_default=text("'{}'")),
    UniqueConstraint("site_id", "source_event_id"),
)

quarantined_events = Table(
    "quarantined_events",
    metadata,
    Column("quarantine_id", Text, primary_key=True),
    Column("site_id", Text, ForeignKey("sites.site_id")),
    Column("reason", Text, nullable=False),
    Column("raw_payload", Text, nullable=False),
    Column("received_at", Text, nullable=False),
)

incidents = Table(
    "incidents",
    metadata,
    Column("incident_id", Text, primary_key=True),
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column("title", Text, nullable=False),
    Column("summary", Text),
    Column("severity", Text, nullable=False, server_default=text("'MEDIUM'")),
    Column("status", Text, nullable=False, server_default=text("'OPEN'")),
    Column("asset_id", Text),
    Column("assigned_to", Text),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
)

incident_events = Table(
    "incident_events",
    metadata,
    Column("incident_id", Text, ForeignKey("incidents.incident_id"), nullable=False),
    Column("event_id", Text, ForeignKey("alarm_events.event_id"), nullable=False),
    PrimaryKeyConstraint("incident_id", "event_id"),
)

operator_feedback = Table(
    "operator_feedback",
    metadata,
    Column("feedback_id", Text, primary_key=True),
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column("target_type", Text, nullable=False),
    Column("target_id", Text, nullable=False),
    Column("feedback_category", Text, nullable=False),
    Column("notes", Text),
    Column("verified_outcome", Integer, nullable=False, server_default=text("0")),
    Column("submitted_by", Text, nullable=False),
    Column("created_at", Text, nullable=False),
)

investigations = Table(
    "investigations",
    metadata,
    Column("investigation_id", Text, primary_key=True),
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column("question", Text, nullable=False),
    Column("answer", Text, nullable=False),
    Column("citations", Text, nullable=False, server_default=text("'[]'")),
    Column("confidence", Text, nullable=False),
    Column("created_by", Text, nullable=False),
    Column("created_at", Text, nullable=False),
)

shift_reports = Table(
    "shift_reports",
    metadata,
    Column("report_id", Text, primary_key=True),
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column("shift_name", Text, nullable=False),
    Column("approved_by", Text),
    Column("approved_at", Text),
    Column("period_start", Text, nullable=False),
    Column("period_end", Text, nullable=False),
    Column("summary", Text, nullable=False),
    Column("generated_by", Text, nullable=False),
    Column("created_at", Text, nullable=False),
)

rationalization_requests = Table(
    "rationalization_requests",
    metadata,
    Column("request_id", Text, primary_key=True),
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column("tag_name", Text, nullable=False),
    Column("current_priority", Text, nullable=False),
    Column("proposed_priority", Text, nullable=False),
    Column("justification", Text, nullable=False),
    Column("impact_analysis", Text),
    Column("engineer", Text, nullable=False),
    Column("status", Text, nullable=False, server_default=text("'PENDING_REVIEW'")),
    Column("revision_history", Text, nullable=False, server_default=text("'[]'")),
    Column("created_at", Text, nullable=False),
)

users = Table(
    "users",
    metadata,
    Column("user_id", Text, primary_key=True),
    Column("username", Text, unique=True, nullable=False),
    Column("token_version", Integer, nullable=False, server_default=text("0")),
    Column("muted", Text, nullable=False, server_default=text("'[]'")),
    Column("failures", Integer, nullable=False, server_default=text("0")),
    Column("locked_until", Integer, nullable=False, server_default=text("0")),
    Column("full_name", Text, nullable=False),
    Column("role_name", Text, ForeignKey("roles.role_name"), nullable=False),
    Column("password_hash", Text, nullable=False),
    Column("is_active", Integer, nullable=False, server_default=text("1")),
    Column("created_at", Text, nullable=False),
)

audit_logs = Table(
    "audit_logs",
    metadata,
    Column("audit_id", Text, primary_key=True),
    Column("site_id", Text, ForeignKey("sites.site_id")),
    Column("actor", Text, nullable=False),
    Column("role_name", Text, nullable=False),
    Column("action", Text, nullable=False),
    Column("resource_type", Text, nullable=False),
    Column("resource_id", Text),
    Column("details", Text, nullable=False, server_default=text("'{}'")),
    Column("created_at", Text, nullable=False),
)

roles = Table(
    "roles",
    metadata,
    Column("role_name", Text, primary_key=True),
)

memberships = Table(
    "memberships",
    metadata,
    Column("user_id", Text, ForeignKey("users.user_id"), nullable=False),
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column("role_name", Text, ForeignKey("roles.role_name"), nullable=False),
    PrimaryKeyConstraint("user_id", "site_id"),
)

policies = Table(
    "policies",
    metadata,
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column("console_id", Text, nullable=False),
    Column("entry", Integer, nullable=False),
    Column("exit_count", Integer, nullable=False),
    PrimaryKeyConstraint("site_id", "console_id"),
)

event_stream = Table(
    "event_stream",
    metadata,
    Column("seq", Integer, primary_key=True),
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column(
        "event_id",
        Text,
        ForeignKey("alarm_events.event_id"),
        unique=True,
        nullable=False,
    ),
)

notifications = Table(
    "notifications",
    metadata,
    Column("notification_id", Text, primary_key=True),
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column("category", Text, nullable=False),
    Column("priority", Text, nullable=False),
    Column("message", Text, nullable=False),
    Column("instance_id", Text),
    Column("dedup_key", Text),
    Column("created_at", Text, nullable=False),
)

notification_outbox = Table(
    "notification_outbox",
    metadata,
    Column("outbox_id", Text, primary_key=True),
    Column(
        "notification_id",
        Text,
        ForeignKey("notifications.notification_id"),
        nullable=False,
    ),
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column("channel", Text, nullable=False, server_default="IN_APP"),
    Column("payload", Text, nullable=False, server_default="{}"),
    Column("status", Text, nullable=False, server_default="PENDING"),
    Column("attempts", Integer, nullable=False, server_default="0"),
    Column("max_attempts", Integer, nullable=False, server_default="5"),
    Column("next_attempt_at", Text, nullable=False),
    Column("lease_owner", Text),
    Column("lease_expires_at", Text),
    Column("last_error", Text),
    Column("created_at", Text, nullable=False),
    Column("delivered_at", Text),
)

notification_reads = Table(
    "notification_reads",
    metadata,
    Column(
        "notification_id",
        Text,
        ForeignKey("notifications.notification_id"),
        nullable=False,
    ),
    Column("user_id", Text, ForeignKey("users.user_id"), nullable=False),
    PrimaryKeyConstraint("notification_id", "user_id"),
)

document_sources = Table(
    "document_sources",
    metadata,
    Column("document_id", Text, primary_key=True),
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column("title", Text, nullable=False),
    Column("asset_id", Text),
    Column("approved_by", Text, nullable=False),
    Column("created_at", Text, nullable=False),
)

document_chunks = Table(
    "document_chunks",
    metadata,
    Column("chunk_id", Text, primary_key=True),
    Column(
        "document_id", Text, ForeignKey("document_sources.document_id"), nullable=False
    ),
    Column("excerpt", Text, nullable=False),
)

investigation_evidence = Table(
    "investigation_evidence",
    metadata,
    Column(
        "investigation_id",
        Text,
        ForeignKey("investigations.investigation_id"),
        nullable=False,
    ),
    Column("source_id", Text, nullable=False),
    Column("citation", Text, nullable=False),
    PrimaryKeyConstraint("investigation_id", "source_id"),
)

model_registry = Table(
    "model_registry",
    metadata,
    Column("model_id", Text, primary_key=True),
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column("name", Text, nullable=False),
    Column("version", Text, nullable=False),
    Column("stage", Text, nullable=False),
    UniqueConstraint("site_id", "name", "version"),
)

model_evaluations = Table(
    "model_evaluations",
    metadata,
    Column("evaluation_id", Text, primary_key=True),
    Column("model_id", Text, ForeignKey("model_registry.model_id"), nullable=False),
    Column("metrics", Text, nullable=False),
    Column("created_at", Text, nullable=False),
)

saved_dashboards = Table(
    "saved_dashboards",
    metadata,
    Column("dashboard_id", Text, primary_key=True),
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column("user_id", Text, ForeignKey("users.user_id"), nullable=False),
    Column("config", Text, nullable=False),
)

refresh_jobs = Table(
    "refresh_jobs",
    metadata,
    Column("job_id", Text, primary_key=True),
    Column("site_id", Text, ForeignKey("sites.site_id"), nullable=False),
    Column("status", Text, nullable=False),
    Column("created_at", Text, nullable=False),
)

Index("ix_event_time", alarm_events.c.site_id, alarm_events.c.occurred_at)
Index(
    "ix_event_tag",
    alarm_events.c.site_id,
    alarm_events.c.tag_name,
    alarm_events.c.occurred_at,
)
Index(
    "ix_event_asset",
    alarm_events.c.site_id,
    alarm_events.c.asset_id,
    alarm_events.c.occurred_at,
)
Index("ix_status", incidents.c.site_id, incidents.c.status)
Index("ix_stream", event_stream.c.site_id, event_stream.c.seq)
Index(
    "ix_events_site_time_id",
    alarm_events.c.site_id,
    alarm_events.c.occurred_at.desc(),
    alarm_events.c.event_id.desc(),
)
Index(
    "ix_notifications_dedup",
    notifications.c.site_id,
    notifications.c.dedup_key,
    unique=True,
    sqlite_where=notifications.c.dedup_key.isnot(None),
    postgresql_where=notifications.c.dedup_key.isnot(None),
)
Index(
    "ix_outbox_status_next",
    notification_outbox.c.status,
    notification_outbox.c.next_attempt_at,
)
for t in (
    audit_logs,
    notifications,
    investigations,
    shift_reports,
    incidents,
    rationalization_requests,
):
    Index("ix_" + t.name + "_time", t.c.site_id, t.c.created_at)


def upgrade_schema(conn):
    pg = conn.dialect.name == "postgresql"
    inspector = inspect(conn)
    existing = set(inspector.get_table_names())
    archived = {}
    if (
        pg
        and "users" in existing
        and "token_version" not in {c["name"] for c in inspector.get_columns("users")}
    ):
        # Preserve the supplied optional 001 PostgreSQL schema, including its native UUID/JSONB columns.
        conn.exec_driver_sql("CREATE SCHEMA drishya_legacy_v1")
        conn.exec_driver_sql("SET LOCAL TIME ZONE 'UTC'")
        for name in existing.intersection(metadata.tables):
            archived[name] = {
                c["name"]: str(c["type"]) for c in inspector.get_columns(name)
            }
            conn.exec_driver_sql(f"ALTER TABLE {name} SET SCHEMA drishya_legacy_v1")
        existing -= archived.keys()
    for t in metadata.sorted_tables:
        if t.name not in existing:
            t.create(conn)
        else:
            cols = {c["name"] for c in inspector.get_columns(t.name)}
            for col in t.columns:
                if col.name not in cols:
                    from sqlalchemy.schema import CreateColumn

                    spec = CreateColumn(col).compile(dialect=conn.dialect)
                    conn.exec_driver_sql(f"ALTER TABLE {t.name} ADD COLUMN {spec}")
            for index in t.indexes:
                index.create(conn, checkfirst=True)
        if t.name in archived and t.name != "model_registry":
            fields = [c.name for c in t.columns if c.name in archived[t.name]]
            values = []
            for name in fields:
                kind = archived[t.name][name]
                if kind == "BOOLEAN":
                    values.append(f"{name}::integer")
                elif kind == "TIMESTAMP":
                    values.append(
                        f"""to_char({name}, 'YYYY-MM-DD"T"HH24:MI:SS.US"+00:00"')"""
                    )
                else:
                    values.append(f"{name}::text")
            conn.exec_driver_sql(
                f"INSERT INTO {t.name} ({','.join(fields)}) SELECT {','.join(values)} FROM drishya_legacy_v1.{t.name}"
            )
        if t.name == "roles":
            role_columns = {
                column["name"] for column in inspect(conn).get_columns("roles")
            }
            if "role_id" in role_columns:
                conn.exec_driver_sql(
                    """INSERT INTO roles(role_id,role_name,description,permissions)
                    VALUES ('operator','operator',NULL,'[]'),
                           ('engineer','engineer',NULL,'[]'),
                           ('admin','admin',NULL,'[]')
                    ON CONFLICT(role_name) DO NOTHING"""
                )
            else:
                conn.exec_driver_sql(
                    "INSERT INTO roles(role_name) VALUES "
                    "('operator'),('engineer'),('admin') ON CONFLICT DO NOTHING"
                )
    if "memberships" not in existing and ("users" in existing or archived):
        # Only unambiguous single-site installations inherit the old global role.
        conn.exec_driver_sql(
            "INSERT INTO memberships(user_id,site_id,role_name) SELECT u.user_id,s.site_id,u.role_name FROM users u CROSS JOIN sites s JOIN roles r ON r.role_name=u.role_name WHERE (SELECT count(*) FROM sites)=1"
        )
    if "event_stream" not in existing:
        conn.exec_driver_sql(
            "INSERT INTO event_stream(site_id,event_id) SELECT site_id,event_id FROM alarm_events ORDER BY received_at,event_id"
        )
    if pg:
        conn.exec_driver_sql("""CREATE OR REPLACE FUNCTION drishya_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'append only'; END; $$""")
        conn.exec_driver_sql(
            "CREATE TRIGGER immutable_audit BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_logs FOR EACH STATEMENT EXECUTE FUNCTION drishya_append_only()"
        )
    else:
        for verb in ("UPDATE", "DELETE"):
            conn.exec_driver_sql(
                f"CREATE TRIGGER IF NOT EXISTS audit_{verb} BEFORE {verb} ON audit_logs BEGIN SELECT RAISE(ABORT,'append only'); END"
            )
