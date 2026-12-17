"""Add effective_priority to alarm_instances so escalated open alarms stay consistent.

Revision ID: 0010_effective_priority
Revises: 0009_strict_rls_and_runtime_role
Create Date: 2026-12-18
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text

revision = "0010_effective_priority"
down_revision = "0009_strict_rls_and_runtime_role"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if "alarm_instances" not in set(inspector.get_table_names()):
        return
    cols = {c["name"] for c in inspector.get_columns("alarm_instances")}
    if "effective_priority" not in cols:
        op.add_column(
            "alarm_instances",
            sa.Column("effective_priority", sa.Text(), nullable=True),
        )
    # Backfill effective_priority from member ACTIVE events (highest severity wins).
    bind.execute(
        text(
            """
            UPDATE alarm_instances
            SET effective_priority = COALESCE(
                (
                    SELECT CASE MIN(
                        CASE UPPER(COALESCE(ae.priority, 'MEDIUM'))
                            WHEN 'CRITICAL' THEN 0
                            WHEN 'HIGH' THEN 1
                            WHEN 'MEDIUM' THEN 2
                            WHEN 'LOW' THEN 3
                            ELSE 4
                        END
                    )
                        WHEN 0 THEN 'CRITICAL'
                        WHEN 1 THEN 'HIGH'
                        WHEN 2 THEN 'MEDIUM'
                        WHEN 3 THEN 'LOW'
                        ELSE 'MEDIUM'
                    END
                    FROM alarm_instance_events aie
                    JOIN alarm_events ae
                      ON ae.event_id = aie.event_id AND ae.site_id = aie.site_id
                    WHERE aie.instance_id = alarm_instances.instance_id
                      AND aie.site_id = alarm_instances.site_id
                      AND ae.state = 'ACTIVE'
                ),
                (
                    SELECT ae.priority
                    FROM alarm_events ae
                    WHERE ae.event_id = alarm_instances.activation_event_id
                      AND ae.site_id = alarm_instances.site_id
                ),
                'MEDIUM'
            )
            WHERE effective_priority IS NULL
            """
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if "alarm_instances" not in set(inspector.get_table_names()):
        return
    cols = {c["name"] for c in inspector.get_columns("alarm_instances")}
    if "effective_priority" in cols:
        op.drop_column("alarm_instances", "effective_priority")
