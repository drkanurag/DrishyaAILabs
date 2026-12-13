"""Normalize alarm_instances timestamps so every install has one schema.

Revision ID: 0007_alarm_lifecycle_timestamps
Revises: 0006_alarm_lifecycle_repair

Databases upgraded from a pre-lifecycle revision created the table through
revision 0004, which declared ``activated_at``, ``cleared_at`` and
``acknowledged_at`` as ``Text``. Fresh installs create the table from the ORM
model, which uses timezone-aware timestamps. This migration makes both paths
end in the same shape on PostgreSQL:

- text values must parse to a timezone-aware datetime before conversion;
- columns become ``TIMESTAMPTZ``;
- a clearance can no longer precede its activation.

SQLite keeps text timestamps, so the migration validates and rewrites them in
one canonical UTC format instead.
"""

from __future__ import annotations

from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0007_alarm_lifecycle_timestamps"
down_revision = "0006_alarm_lifecycle_repair"
branch_labels = None
depends_on = None

FIELDS = ("activated_at", "cleared_at", "acknowledged_at")
CONSTRAINT = "ck_alarm_instances_clearance_after_activation"
# Revision 0004 declared these as TEXT; the ORM model uses bounded strings.
STRING_FIELDS = {
    "instance_id": 64,
    "canonical_alarm_id": 512,
    "site_id": 64,
    "asset_id": 64,
    "console_id": 64,
    "tag_name": 128,
    "alarm_type": 64,
    "activation_event_id": 64,
    "clearance_event_id": 64,
    "acknowledged_by": 128,
}


def _parse(value) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(str(value))
    if parsed.tzinfo is None:
        raise RuntimeError(f"Timestamp without timezone: {value!r}")
    return parsed.astimezone(timezone.utc)


def _invalid_clearances(bind) -> list:
    rows = bind.execute(
        sa.text(
            """SELECT instance_id, activated_at, cleared_at
               FROM alarm_instances WHERE cleared_at IS NOT NULL"""
        )
    ).all()
    bad = []
    for instance_id, activated_at, cleared_at in rows:
        if _parse(cleared_at) < _parse(activated_at):
            bad.append(instance_id)
    return bad


def _postgres(bind) -> None:
    columns = {c["name"]: c for c in sa.inspect(bind).get_columns("alarm_instances")}
    as_text = [name for name in FIELDS if isinstance(columns[name]["type"], sa.Text)]
    if as_text:
        # Validate before changing any type so a failure leaves the table intact.
        for name in as_text:
            rows = bind.execute(
                sa.text(f"SELECT {name} FROM alarm_instances WHERE {name} IS NOT NULL")
            ).scalars()
            for value in rows:
                _parse(value)
        for name in as_text:
            op.execute(
                f"ALTER TABLE alarm_instances ALTER COLUMN {name} "
                f"TYPE TIMESTAMPTZ USING {name}::timestamptz"
            )
        print(f"0007: converted {', '.join(as_text)} to TIMESTAMPTZ")

    columns = {c["name"]: c for c in sa.inspect(bind).get_columns("alarm_instances")}
    for name, length in STRING_FIELDS.items():
        column = columns[name]
        if not isinstance(column["type"], sa.Text):
            continue
        too_long = bind.execute(
            sa.text(f"SELECT COUNT(*) FROM alarm_instances WHERE LENGTH({name}) > :n"),
            {"n": length},
        ).scalar_one()
        if too_long:
            raise RuntimeError(f"{too_long} rows have {name} longer than {length}")
        op.execute(
            f"ALTER TABLE alarm_instances ALTER COLUMN {name} "
            f"TYPE VARCHAR({length}) USING {name}::varchar({length})"
        )

    # Fresh installs get these indexes from the ORM model. Add them to upgrades
    # so both paths expose the same schema.
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_alarm_instances_site_id "
        "ON alarm_instances (site_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_alarm_instances_activated_at "
        "ON alarm_instances (activated_at)"
    )

    bad = _invalid_clearances(bind)
    if bad:
        raise RuntimeError(
            "Refusing to add the clearance constraint; clearance before "
            f"activation for instances: {bad[:5]}"
        )
    exists = bind.execute(
        sa.text("SELECT 1 FROM pg_constraint WHERE conname=:name"), {"name": CONSTRAINT}
    ).scalar_one_or_none()
    if not exists:
        op.execute(
            f"ALTER TABLE alarm_instances ADD CONSTRAINT {CONSTRAINT} "
            "CHECK (cleared_at IS NULL OR cleared_at >= activated_at)"
        )


def _sqlite(bind) -> None:
    for name in FIELDS:
        rows = bind.execute(
            sa.text(
                f"SELECT instance_id, {name} FROM alarm_instances "
                f"WHERE {name} IS NOT NULL"
            )
        ).all()
        updates = []
        for instance_id, value in rows:
            normalized = _parse(value).isoformat()
            if normalized != str(value):
                updates.append({"instance_id": instance_id, "value": normalized})
        if updates:
            bind.execute(
                sa.text(
                    f"UPDATE alarm_instances SET {name}=:value "
                    "WHERE instance_id=:instance_id"
                ),
                updates,
            )
    bad = _invalid_clearances(bind)
    if bad:
        raise RuntimeError(
            "SQLite data has a clearance before its activation for instances: "
            f"{bad[:5]}"
        )
    print("0007: normalized SQLite lifecycle timestamps to UTC text")


def upgrade() -> None:
    bind = op.get_bind()
    if "alarm_instances" not in set(sa.inspect(bind).get_table_names()):
        return
    if bind.dialect.name == "postgresql":
        _postgres(bind)
    elif bind.dialect.name == "sqlite":
        _sqlite(bind)
    else:
        raise RuntimeError(f"Unsupported database dialect: {bind.dialect.name}")


def downgrade() -> None:
    raise RuntimeError(
        "Use the verified database recovery procedure to roll back this migration."
    )
