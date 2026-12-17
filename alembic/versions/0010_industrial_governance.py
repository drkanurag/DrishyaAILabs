"""Industrial governance: master alarm DB, philosophy, shelving, SOP registry, change proposals, notification routes, deliveries, connectors, correlation reviews.

Revision ID: 0010_industrial_governance
Revises: 0009_sagd_historical
"""

from __future__ import annotations

from alembic import op

from backend.core.models import (
    AlarmChangeProposal,
    AlarmPhilosophyVersion,
    AlarmShelving,
    ConnectorConfig,
    CorrelationReview,
    MasterAlarm,
    MasterAlarmVersion,
    NotificationDelivery,
    NotificationRoute,
    SopDocument,
)

revision = "0010_industrial_governance"
down_revision = "0009_sagd_historical"
branch_labels = None
depends_on = None

NEW_TABLES = [
    MasterAlarm.__table__,
    MasterAlarmVersion.__table__,
    AlarmPhilosophyVersion.__table__,
    AlarmShelving.__table__,
    SopDocument.__table__,
    AlarmChangeProposal.__table__,
    NotificationRoute.__table__,
    NotificationDelivery.__table__,
    ConnectorConfig.__table__,
    CorrelationReview.__table__,
]

RLS_TABLES = [
    "master_alarms",
    "master_alarm_versions",
    "alarm_philosophy_versions",
    "alarm_shelvings",
    "sop_documents",
    "alarm_change_proposals",
    "notification_routes",
    "notification_deliveries",
    "connector_configs",
    "correlation_reviews",
]


def upgrade() -> None:
    bind = op.get_bind()
    for table in NEW_TABLES:
        table.create(bind=bind, checkfirst=True)

    if bind.dialect.name != "postgresql":
        return
    for table in RLS_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS site_isolation ON {table}")
        op.execute(
            f"""CREATE POLICY site_isolation ON {table} FOR ALL TO PUBLIC
                USING (site_id = drishya_current_site())
                WITH CHECK (site_id = drishya_current_site())"""
        )


def downgrade() -> None:
    for table in reversed(NEW_TABLES):
        table.drop(bind=op.get_bind(), checkfirst=True)
