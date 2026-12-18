"""Key alarm_tags metadata by canonical_alarm_id instead of global tag_name.

Revision ID: 0014_canonical_alarm_metadata
Revises: 0013_alarm_identity_v2
Create Date: 2026-12-18
"""

from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text

revision = "0014_canonical_alarm_metadata"
down_revision = "0013_alarm_identity_v2"
branch_labels = None
depends_on = None


def _identity(site_id, asset_id, console_id, tag_name, alarm_type) -> str:
    return json.dumps(
        [site_id, asset_id, console_id, tag_name, alarm_type],
        ensure_ascii=False,
        separators=(",", ":"),
    )


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if "alarm_tags" not in set(inspector.get_table_names()):
        return

    cols = {c["name"] for c in inspector.get_columns("alarm_tags")}
    if "canonical_alarm_id" in cols:
        return

    postgres = bind.dialect.name == "postgresql"
    if postgres:
        bind.execute(text("ALTER TABLE alarm_tags NO FORCE ROW LEVEL SECURITY"))

    op.add_column(
        "alarm_tags", sa.Column("canonical_alarm_id", sa.Text(), nullable=True)
    )
    rows = bind.execute(
        text(
            "SELECT site_id, asset_id, console_id, tag_name, alarm_type FROM alarm_tags"
        )
    ).mappings()
    for row in rows:
        cid = _identity(
            row["site_id"],
            row["asset_id"],
            row["console_id"],
            row["tag_name"],
            row["alarm_type"],
        )
        bind.execute(
            text(
                "UPDATE alarm_tags SET canonical_alarm_id = :cid "
                "WHERE site_id = :site_id AND tag_name = :tag_name"
            ),
            {"cid": cid, "site_id": row["site_id"], "tag_name": row["tag_name"]},
        )

    if postgres:
        pk = inspector.get_pk_constraint("alarm_tags")
        if pk and pk.get("name"):
            op.drop_constraint(pk["name"], "alarm_tags", type_="primary")
        op.alter_column(
            "alarm_tags",
            "canonical_alarm_id",
            existing_type=sa.Text(),
            nullable=False,
        )
        op.create_primary_key("pk_alarm_tags", "alarm_tags", ["canonical_alarm_id"])
        op.create_index("ix_alarm_tags_site_tag", "alarm_tags", ["site_id", "tag_name"])
        bind.execute(text("ALTER TABLE alarm_tags FORCE ROW LEVEL SECURITY"))
    else:
        with op.batch_alter_table("alarm_tags", recreate="always") as batch_op:
            batch_op.alter_column(
                "canonical_alarm_id",
                existing_type=sa.Text(),
                nullable=False,
            )
            batch_op.create_primary_key("pk_alarm_tags", ["canonical_alarm_id"])
            batch_op.create_index("ix_alarm_tags_site_tag", ["site_id", "tag_name"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if "alarm_tags" not in set(inspector.get_table_names()):
        return
    cols = {c["name"] for c in inspector.get_columns("alarm_tags")}
    if "canonical_alarm_id" not in cols:
        return

    postgres = bind.dialect.name == "postgresql"
    if postgres:
        bind.execute(text("ALTER TABLE alarm_tags NO FORCE ROW LEVEL SECURITY"))
        dups = bind.execute(
            text(
                "SELECT tag_name FROM alarm_tags GROUP BY tag_name HAVING COUNT(*) > 1"
            )
        ).fetchall()
        if dups:
            raise RuntimeError(
                "Refusing to downgrade alarm_tags with duplicate tag_name rows."
            )
        op.drop_index("ix_alarm_tags_site_tag", table_name="alarm_tags")
        op.drop_constraint("pk_alarm_tags", "alarm_tags", type_="primary")
        op.drop_column("alarm_tags", "canonical_alarm_id")
        op.create_primary_key("alarm_tags_pkey", "alarm_tags", ["tag_name"])
        bind.execute(text("ALTER TABLE alarm_tags FORCE ROW LEVEL SECURITY"))
    else:
        dups = bind.execute(
            text(
                "SELECT tag_name FROM alarm_tags GROUP BY tag_name HAVING COUNT(*) > 1"
            )
        ).fetchall()
        if dups:
            raise RuntimeError(
                "Refusing to downgrade alarm_tags with duplicate tag_name rows."
            )
        with op.batch_alter_table("alarm_tags", recreate="always") as batch_op:
            batch_op.drop_index("ix_alarm_tags_site_tag")
            batch_op.drop_column("canonical_alarm_id")
            batch_op.create_primary_key("pk_alarm_tags", ["tag_name"])
