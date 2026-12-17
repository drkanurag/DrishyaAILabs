"""Enforce fail-closed PostgreSQL Row Level Security across site-scoped and child tables.

Revision ID: 0009_strict_rls_and_runtime_role
Revises: 0008_rls_outbox_and_indexes
Create Date: 2026-12-18
"""
from __future__ import annotations

from alembic import op
from sqlalchemy import inspect, text

revision = "0009_strict_rls_and_runtime_role"
down_revision = "0008_rls_outbox_and_indexes"
branch_labels = None
depends_on = None

DIRECT_SITE_TABLES = (
    "process_units",
    "assets",
    "asset_relationships",
    "alarm_tags",
    "alarm_events",
    "alarm_instances",
    "alarm_instance_events",
    "event_stream",
    "policies",
    "incidents",
    "notifications",
    "notification_outbox",
    "investigations",
    "shift_reports",
    "rationalization_requests",
    "operator_feedback",
    "document_sources",
    "refresh_jobs",
)

CHILD_SITE_TABLES = (
    ("incident_events", "incidents", "incident_id"),
    ("notification_reads", "notifications", "notification_id"),
    ("document_chunks", "document_sources", "document_id"),
    ("investigation_evidence", "investigations", "investigation_id"),
)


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
    for tbl in DIRECT_SITE_TABLES:
        if tbl in existing_tables:
            bind.execute(text(f"DROP POLICY IF EXISTS {tbl}_site_scope ON {tbl}"))
            bind.execute(text(f"ALTER TABLE {tbl} NO FORCE ROW LEVEL SECURITY"))
            bind.execute(text(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY"))
