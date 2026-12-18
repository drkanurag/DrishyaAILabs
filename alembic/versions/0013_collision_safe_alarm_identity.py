"""Use an unambiguous structured identity for alarm lifecycle records.

Revision ID: 0013_alarm_identity_v2
Revises: 0012_sagd_historical_datasets
"""

from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text

revision = "0013_alarm_identity_v2"
down_revision = "0012_sagd_historical_datasets"
branch_labels = None
depends_on = None


def _identity(site_id, asset_id, console_id, tag_name, alarm_type) -> str:
    return json.dumps(
        [site_id, asset_id, console_id, tag_name, alarm_type],
        ensure_ascii=False,
        separators=(",", ":"),
    )


def _legacy_identity(row) -> str:
    parts = (
        row["site_id"],
        row["asset_id"] or "-",
        row["console_id"] or "-",
        row["tag_name"],
        row["alarm_type"] or "-",
    )
    if any("|" in str(part) for part in parts):
        raise RuntimeError(
            "Refusing to downgrade alarm identities containing the legacy separator."
        )
    return "|".join(str(part) for part in parts)


def upgrade() -> None:
    bind = op.get_bind()
    if "alarm_instances" not in set(inspect(bind).get_table_names()):
        return
    postgres = bind.dialect.name == "postgresql"
    if postgres:
        bind.execute(text("ALTER TABLE alarm_instances NO FORCE ROW LEVEL SECURITY"))
    rows = bind.execute(
        text(
            """SELECT instance_id, site_id, asset_id, console_id, tag_name, alarm_type
               FROM alarm_instances ORDER BY site_id, instance_id"""
        )
    ).mappings()
    updates = [
        {
            "identity": _identity(
                row["site_id"],
                row["asset_id"],
                row["console_id"],
                row["tag_name"],
                row["alarm_type"],
            ),
            "instance_id": row["instance_id"],
            "site_id": row["site_id"],
        }
        for row in rows
    ]
    for row in updates:
        bind.execute(
            text(
                """UPDATE alarm_instances SET canonical_alarm_id=:identity
                   WHERE site_id=:site_id AND instance_id=:instance_id"""
            ),
            row,
        )
    if postgres:
        bind.execute(
            text(
                "ALTER TABLE alarm_instances ALTER COLUMN canonical_alarm_id TYPE TEXT"
            )
        )
        bind.execute(text("ALTER TABLE alarm_instances FORCE ROW LEVEL SECURITY"))


def downgrade() -> None:
    bind = op.get_bind()
    if "alarm_instances" not in set(inspect(bind).get_table_names()):
        return
    postgres = bind.dialect.name == "postgresql"
    if postgres:
        bind.execute(text("ALTER TABLE alarm_instances NO FORCE ROW LEVEL SECURITY"))
    rows = bind.execute(
        text(
            """SELECT instance_id, site_id, asset_id, console_id, tag_name, alarm_type
               FROM alarm_instances ORDER BY site_id, instance_id"""
        )
    ).mappings()
    updates = []
    identities: dict[str, tuple] = {}
    for row in rows:
        fields = (
            row["site_id"],
            row["asset_id"],
            row["console_id"],
            row["tag_name"],
            row["alarm_type"],
        )
        identity = _legacy_identity(row)
        previous = identities.get(identity)
        if previous is not None and previous != fields:
            raise RuntimeError(
                "Refusing to downgrade alarm identities that collide in the legacy format."
            )
        identities[identity] = fields
        updates.append(
            {
                "identity": identity,
                "instance_id": row["instance_id"],
                "site_id": row["site_id"],
            }
        )
    for row in updates:
        bind.execute(
            text(
                """UPDATE alarm_instances SET canonical_alarm_id=:identity
                   WHERE site_id=:site_id AND instance_id=:instance_id"""
            ),
            row,
        )
    if postgres:
        op.alter_column(
            "alarm_instances",
            "canonical_alarm_id",
            existing_type=sa.Text(),
            type_=sa.String(length=512),
        )
        bind.execute(text("ALTER TABLE alarm_instances FORCE ROW LEVEL SECURITY"))
