"""Add PostgreSQL Row Level Security policies, notification outbox, and cursor pagination index.

Revision ID: 0008_rls_outbox_and_indexes
Revises: 0007_alarm_lifecycle_timestamps
Create Date: 2026-12-17
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = "0008_rls_outbox_and_indexes"
down_revision = "0007_alarm_lifecycle_timestamps"
branch_labels = None
depends_on = None

SITE_SCOPED_TABLES = (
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


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "notifications" in existing_tables:
        notif_cols = {c["name"] for c in inspector.get_columns("notifications")}
        if "instance_id" not in notif_cols:
            op.add_column(
                "notifications", sa.Column("instance_id", sa.Text(), nullable=True)
            )
        if "dedup_key" not in notif_cols:
            op.add_column(
                "notifications", sa.Column("dedup_key", sa.Text(), nullable=True)
            )

        notif_indexes = {idx["name"] for idx in inspector.get_indexes("notifications")}
        if "ix_notifications_dedup" not in notif_indexes:
            op.create_index(
                "ix_notifications_dedup",
                "notifications",
                ["site_id", "dedup_key"],
                unique=True,
                sqlite_where=text("dedup_key IS NOT NULL"),
                postgresql_where=text("dedup_key IS NOT NULL"),
            )

    if "notification_outbox" not in existing_tables:
        op.create_table(
            "notification_outbox",
            sa.Column("outbox_id", sa.Text(), primary_key=True),
            sa.Column(
                "notification_id",
                sa.Text(),
                sa.ForeignKey("notifications.notification_id"),
                nullable=False,
            ),
            sa.Column(
                "site_id", sa.Text(), sa.ForeignKey("sites.site_id"), nullable=False
            ),
            sa.Column("channel", sa.Text(), nullable=False, server_default="IN_APP"),
            sa.Column("payload", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("status", sa.Text(), nullable=False, server_default="PENDING"),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="5"),
            sa.Column("next_attempt_at", sa.Text(), nullable=False),
            sa.Column("lease_owner", sa.Text(), nullable=True),
            sa.Column("lease_expires_at", sa.Text(), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.Text(), nullable=False),
            sa.Column("delivered_at", sa.Text(), nullable=True),
        )
        op.create_index(
            "ix_outbox_status_next",
            "notification_outbox",
            ["status", "next_attempt_at"],
        )

    if "alarm_events" in existing_tables:
        ev_indexes = {idx["name"] for idx in inspector.get_indexes("alarm_events")}
        if "ix_events_site_time_id" not in ev_indexes:
            op.create_index(
                "ix_events_site_time_id",
                "alarm_events",
                ["site_id", sa.text("occurred_at DESC"), sa.text("event_id DESC")],
            )

    if bind.dialect.name == "postgresql":
        for tbl in SITE_SCOPED_TABLES:
            if tbl in existing_tables or tbl == "notification_outbox":
                bind.execute(text(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY"))
                bind.execute(text(f"DROP POLICY IF EXISTS {tbl}_site_scope ON {tbl}"))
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


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in SITE_SCOPED_TABLES:
            bind.execute(text(f"DROP POLICY IF EXISTS {tbl}_site_scope ON {tbl}"))
            bind.execute(text(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY"))
    op.drop_index("ix_outbox_status_next", table_name="notification_outbox")
    op.drop_table("notification_outbox")
    op.drop_index("ix_notifications_dedup", table_name="notifications")
