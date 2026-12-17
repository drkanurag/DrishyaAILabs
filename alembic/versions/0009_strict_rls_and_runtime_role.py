"""Enforce fail-closed PostgreSQL Row Level Security across site-scoped and child tables.

Revision ID: 0009_strict_rls_and_runtime_role
Revises: 0008_rls_outbox_and_indexes
Create Date: 2026-12-18
"""

from __future__ import annotations

import os

from alembic import op
from sqlalchemy import inspect, text

revision = "0009_strict_rls_and_runtime_role"
down_revision = "0008_rls_outbox_and_indexes"
branch_labels = None
depends_on = None

O008_SITE_SCOPED_TABLES = (
    "alarm_events",
    "alarm_instances",
    "alarm_instance_events",
    "incidents",
    "notifications",
    "notification_outbox",
    "investigations",
    "shift_reports",
    "rationalization_requests",
    "operator_feedback",
)

DIRECT_SITE_TABLES = (
    "process_units",
    "assets",
    "asset_relationships",
    "alarm_tags",
    "alarm_events",
    "alarm_instances",
    "alarm_instance_events",
    "quarantined_events",
    "event_stream",
    "policies",
    "site_controls",
    "incidents",
    "notifications",
    "notification_outbox",
    "investigations",
    "shift_reports",
    "rationalization_requests",
    "operator_feedback",
    "model_registry",
    "model_choices",
    "saved_dashboards",
    "document_sources",
    "refresh_jobs",
)

CHILD_SITE_TABLES = (
    ("incident_events", "incidents", "incident_id"),
    ("notification_reads", "notifications", "notification_id"),
    ("document_chunks", "document_sources", "document_id"),
    ("investigation_evidence", "investigations", "investigation_id"),
    ("model_evaluations", "model_registry", "model_id"),
)


def _provision_runtime_role(bind, existing_tables: set[str]) -> None:
    app_user = os.getenv("DRISHYA_APP_DB_USER", "drishya_app").strip() or "drishya_app"
    app_password = os.getenv("DRISHYA_APP_DB_PASSWORD", "").strip()
    if not app_password:
        return
    if not app_user.replace("_", "").isalnum():
        raise ValueError("Invalid DRISHYA_APP_DB_USER identifier")
    pw_literal = app_password.replace("'", "''")
    exists = bind.execute(
        text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": app_user}
    ).fetchone()
    if not exists:
        bind.execute(
            text(
                f"CREATE ROLE {app_user} LOGIN PASSWORD '{pw_literal}' "
                "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS"
            )
        )
    else:
        bind.execute(
            text(
                f"ALTER ROLE {app_user} WITH LOGIN PASSWORD '{pw_literal}' "
                "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS"
            )
        )
    bind.execute(text(f"GRANT USAGE ON SCHEMA public TO {app_user}"))
    bind.execute(
        text(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {app_user}"
        )
    )
    bind.execute(
        text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {app_user}")
    )
    if "audit_logs" in existing_tables:
        bind.execute(text(f"REVOKE UPDATE, DELETE ON audit_logs FROM {app_user}"))
        bind.execute(text(f"GRANT SELECT, INSERT ON audit_logs TO {app_user}"))
    if "alembic_version" in existing_tables:
        bind.execute(
            text(f"REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM {app_user}")
        )
        bind.execute(text(f"GRANT SELECT ON alembic_version TO {app_user}"))


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    existing_tables = set(inspect(bind).get_table_names())

    for tbl in DIRECT_SITE_TABLES:
        if tbl not in existing_tables:
            continue
        bind.execute(text(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY"))
        bind.execute(text(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY"))
        bind.execute(text(f"DROP POLICY IF EXISTS {tbl}_site_scope ON {tbl}"))
        bind.execute(
            text(
                f"""
                CREATE POLICY {tbl}_site_scope ON {tbl}
                USING (site_id = NULLIF(current_setting('app.site_id', true), ''))
                WITH CHECK (site_id = NULLIF(current_setting('app.site_id', true), ''))
                """
            )
        )

    if "audit_logs" in existing_tables:
        bind.execute(text("ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY"))
        bind.execute(text("ALTER TABLE audit_logs FORCE ROW LEVEL SECURITY"))
        bind.execute(text("DROP POLICY IF EXISTS audit_logs_site_scope ON audit_logs"))
        bind.execute(text("DROP POLICY IF EXISTS audit_logs_site_select ON audit_logs"))
        bind.execute(text("DROP POLICY IF EXISTS audit_logs_site_insert ON audit_logs"))
        bind.execute(
            text(
                """
                CREATE POLICY audit_logs_site_select ON audit_logs
                FOR SELECT
                USING (site_id = NULLIF(current_setting('app.site_id', true), ''))
                """
            )
        )
        bind.execute(
            text(
                """
                CREATE POLICY audit_logs_site_insert ON audit_logs
                FOR INSERT
                WITH CHECK (
                    site_id = NULLIF(current_setting('app.site_id', true), '')
                    OR (
                        site_id IS NULL
                        AND NULLIF(current_setting('app.site_id', true), '') IS NULL
                    )
                )
                """
            )
        )

    for child, parent, fk_col in CHILD_SITE_TABLES:
        if child not in existing_tables or parent not in existing_tables:
            continue
        bind.execute(text(f"ALTER TABLE {child} ENABLE ROW LEVEL SECURITY"))
        bind.execute(text(f"ALTER TABLE {child} FORCE ROW LEVEL SECURITY"))
        bind.execute(text(f"DROP POLICY IF EXISTS {child}_site_scope ON {child}"))
        bind.execute(
            text(
                f"""
                CREATE POLICY {child}_site_scope ON {child}
                USING (
                    EXISTS (
                        SELECT 1 FROM {parent} p
                        WHERE p.{fk_col} = {child}.{fk_col}
                          AND p.site_id = NULLIF(current_setting('app.site_id', true), '')
                    )
                )
                WITH CHECK (
                    EXISTS (
                        SELECT 1 FROM {parent} p
                        WHERE p.{fk_col} = {child}.{fk_col}
                          AND p.site_id = NULLIF(current_setting('app.site_id', true), '')
                    )
                )
                """
            )
        )

    _provision_runtime_role(bind, existing_tables)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    existing_tables = set(inspect(bind).get_table_names())
    for child, _parent, _fk_col in CHILD_SITE_TABLES:
        if child in existing_tables:
            bind.execute(text(f"DROP POLICY IF EXISTS {child}_site_scope ON {child}"))
            bind.execute(text(f"ALTER TABLE {child} NO FORCE ROW LEVEL SECURITY"))
            bind.execute(text(f"ALTER TABLE {child} DISABLE ROW LEVEL SECURITY"))
    if "audit_logs" in existing_tables:
        bind.execute(text("DROP POLICY IF EXISTS audit_logs_site_select ON audit_logs"))
        bind.execute(text("DROP POLICY IF EXISTS audit_logs_site_insert ON audit_logs"))
        bind.execute(text("DROP POLICY IF EXISTS audit_logs_site_scope ON audit_logs"))
        bind.execute(text("ALTER TABLE audit_logs NO FORCE ROW LEVEL SECURITY"))
        bind.execute(text("ALTER TABLE audit_logs DISABLE ROW LEVEL SECURITY"))
    for tbl in DIRECT_SITE_TABLES:
        if tbl not in existing_tables:
            continue
        bind.execute(text(f"DROP POLICY IF EXISTS {tbl}_site_scope ON {tbl}"))
        bind.execute(text(f"ALTER TABLE {tbl} NO FORCE ROW LEVEL SECURITY"))
        if tbl in O008_SITE_SCOPED_TABLES:
            bind.execute(text(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY"))
            bind.execute(
                text(
                    f"""
                    CREATE POLICY {tbl}_site_scope ON {tbl}
                    USING (
                        NULLIF(current_setting('app.site_id', true), '') IS NULL
                        OR site_id = current_setting('app.site_id', true)
                    )
                    WITH CHECK (
                        NULLIF(current_setting('app.site_id', true), '') IS NULL
                        OR site_id = current_setting('app.site_id', true)
                    )
                    """
                )
            )
        else:
            bind.execute(text(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY"))
