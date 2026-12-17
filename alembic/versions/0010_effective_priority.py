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


_BACKFILL_SQL = """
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
        END
        FROM alarm_instance_events aie
        JOIN alarm_events ae
          ON ae.event_id = aie.event_id AND ae.site_id = aie.site_id
        WHERE aie.instance_id = alarm_instances.instance_id
          AND aie.site_id = alarm_instances.site_id
          AND ae.state = 'ACTIVE'
    ),
    (
        SELECT UPPER(ae.priority)
        FROM alarm_events ae
        WHERE ae.event_id = alarm_instances.activation_event_id
          AND ae.site_id = alarm_instances.site_id
    ),
    'MEDIUM'
)
WHERE effective_priority IS NULL
"""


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
    if bind.dialect.name == "postgresql":
        sites = [
            r[0]
            for r in bind.execute(
                text("SELECT site_id FROM sites ORDER BY site_id")
            ).fetchall()
        ]
        try:
            for site_id in sites:
                bind.execute(
                    text("SELECT set_config('app.site_id', :s, true)"),
                    {"s": site_id},
                )
                bind.execute(
                    text(_BACKFILL_SQL + " AND site_id = :s"),
                    {"s": site_id},
                )
                remaining = bind.execute(
                    text(
                        "SELECT COUNT(*) FROM alarm_instances "
                        "WHERE site_id = :s AND effective_priority IS NULL"
                    ),
                    {"s": site_id},
                ).scalar_one()
                if remaining:
                    raise RuntimeError(
                        f"Incomplete effective_priority backfill for site {site_id}: {remaining} NULL rows"
                    )
        finally:
            bind.execute(text("SELECT set_config('app.site_id', '', true)"))
    else:
        bind.execute(text(_BACKFILL_SQL))
        remaining = bind.execute(
            text(
                "SELECT COUNT(*) FROM alarm_instances WHERE effective_priority IS NULL"
            )
        ).scalar_one()
        if remaining:
            raise RuntimeError(
                f"Incomplete effective_priority backfill: {remaining} NULL rows"
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if "alarm_instances" not in set(inspector.get_table_names()):
        return
    cols = {c["name"] for c in inspector.get_columns("alarm_instances")}
    if "effective_priority" in cols:
        op.drop_column("alarm_instances", "effective_priority")
