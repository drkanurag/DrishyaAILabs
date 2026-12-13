"""Canonical alarm identity with separate activation instances.

Revision ID: 0004_alarm_instances
Revises: 0003_merge_histories
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from alembic import op

revision = "0004_alarm_instances"
down_revision = "0003_merge_histories"
branch_labels = None
depends_on = None


def _identity(row) -> str:
    return "|".join(
        [
            row["site_id"],
            row["asset_id"] or "-",
            row["console_id"] or "-",
            row["tag_name"],
            row["alarm_type"] or "-",
        ]
    )


def upgrade() -> None:
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())
    if "alarm_instances" not in existing:
        op.create_table(
            "alarm_instances",
            sa.Column("instance_id", sa.Text, primary_key=True),
            sa.Column("canonical_alarm_id", sa.Text, nullable=False),
            sa.Column(
                "site_id", sa.Text, sa.ForeignKey("sites.site_id"), nullable=False
            ),
            sa.Column("asset_id", sa.Text),
            sa.Column("console_id", sa.Text),
            sa.Column("tag_name", sa.Text, nullable=False),
            sa.Column("alarm_type", sa.Text),
            sa.Column(
                "activation_event_id",
                sa.Text,
                sa.ForeignKey("alarm_events.event_id"),
                nullable=False,
                unique=True,
            ),
            sa.Column(
                "clearance_event_id", sa.Text, sa.ForeignKey("alarm_events.event_id")
            ),
            sa.Column("activated_at", sa.Text, nullable=False),
            sa.Column("cleared_at", sa.Text),
            sa.Column("acknowledged_at", sa.Text),
            sa.Column("acknowledged_by", sa.Text),
        )
        op.create_index(
            "ix_alarm_instances_open",
            "alarm_instances",
            ["site_id", "canonical_alarm_id", "cleared_at"],
        )

    # Backfill legacy events without overwriting existing instances.
    if bind.execute(sa.text("SELECT COUNT(*) FROM alarm_instances")).scalar_one():
        return
    events = (
        bind.execute(
            sa.text(
                """SELECT event_id, site_id, asset_id, console_id, tag_name,
                          alarm_type, state, occurred_at
                   FROM alarm_events ORDER BY site_id, occurred_at, event_id"""
            )
        )
        .mappings()
        .all()
    )
    open_instances: dict[str, str] = {}
    rows = []
    for event in events:
        identity = _identity(event)
        if event["state"] == "ACTIVE":
            if identity in open_instances:
                continue
            instance_id = str(uuid.uuid4())
            rows.append(
                {
                    "instance_id": instance_id,
                    "canonical_alarm_id": identity,
                    "site_id": event["site_id"],
                    "asset_id": event["asset_id"],
                    "console_id": event["console_id"],
                    "tag_name": event["tag_name"],
                    "alarm_type": event["alarm_type"],
                    "activation_event_id": event["event_id"],
                    "activated_at": event["occurred_at"],
                }
            )
            open_instances[identity] = instance_id
        elif event["state"] == "CLEARED" and identity in open_instances:
            instance_id = open_instances.pop(identity)
            bind.execute(
                sa.text(
                    """UPDATE alarm_instances
                       SET cleared_at=:cleared_at, clearance_event_id=:event_id
                       WHERE instance_id=:instance_id"""
                ),
                {
                    "cleared_at": event["occurred_at"],
                    "event_id": event["event_id"],
                    "instance_id": instance_id,
                },
            )
    if rows:
        bind.execute(
            sa.text(
                """INSERT INTO alarm_instances
                   (instance_id, canonical_alarm_id, site_id, asset_id, console_id,
                    tag_name, alarm_type, activation_event_id, activated_at)
                   VALUES (:instance_id, :canonical_alarm_id, :site_id, :asset_id,
                           :console_id, :tag_name, :alarm_type,
                           :activation_event_id, :activated_at)"""
            ),
            rows,
        )


def downgrade() -> None:
    raise RuntimeError("Restore a pre-upgrade backup to roll back alarm instances.")
