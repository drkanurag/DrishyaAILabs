"""Normalize operator_feedback.verified_outcome to a real boolean.

Revision ID: 0005_feedback_boolean
Revises: 0004_alarm_instances

Legacy databases created the column as integer because the historical Core
metadata declared ``Integer``. PostgreSQL then rejects ``AND verified_outcome``
with "argument of AND must be type boolean", which made the Model Drift API
return HTTP 500. This migration converts existing 0/1 values after validation.

SQLite has no separate boolean storage class: 0/1 integers are the native
representation, so only the value check runs there.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005_feedback_boolean"
down_revision = "0004_alarm_instances"
branch_labels = None
depends_on = None


def _verified_column(bind):
    for column in sa.inspect(bind).get_columns("operator_feedback"):
        if column["name"] == "verified_outcome":
            return column
    raise RuntimeError("operator_feedback.verified_outcome is missing")


def _invalid_values(bind) -> int:
    return bind.execute(
        sa.text(
            """SELECT COUNT(*) FROM operator_feedback
               WHERE verified_outcome IS NULL
                  OR verified_outcome NOT IN (0, 1)"""
        )
    ).scalar_one()


def upgrade() -> None:
    bind = op.get_bind()
    if "operator_feedback" not in set(sa.inspect(bind).get_table_names()):
        return
    column = _verified_column(bind)
    dialect = bind.dialect.name

    if dialect == "postgresql":
        if isinstance(column["type"], sa.Boolean):
            op.execute(
                "ALTER TABLE operator_feedback "
                "ALTER COLUMN verified_outcome SET DEFAULT FALSE"
            )
            return
        if not isinstance(column["type"], sa.Integer):
            raise RuntimeError(f"Unexpected verified_outcome type: {column['type']!r}")
        invalid = _invalid_values(bind)
        if invalid:
            raise RuntimeError(
                f"Refusing to convert: {invalid} rows hold values other than 0/1"
            )
        op.execute(
            "ALTER TABLE operator_feedback ALTER COLUMN verified_outcome DROP DEFAULT"
        )
        op.execute(
            "ALTER TABLE operator_feedback "
            "ALTER COLUMN verified_outcome TYPE BOOLEAN "
            "USING (verified_outcome = 1)"
        )
        op.execute(
            "ALTER TABLE operator_feedback "
            "ALTER COLUMN verified_outcome SET DEFAULT FALSE"
        )
        print("0005_feedback_boolean: converted integer verified_outcome to boolean")
    elif dialect == "sqlite":
        # SQLite stores booleans as 0/1 integers. Validate the stored range so
        # later boolean reads cannot meet an unexpected value.
        if _invalid_values(bind):
            raise RuntimeError(
                "Refusing to continue: verified_outcome holds values other than 0/1"
            )
        print("0005_feedback_boolean: verified 0/1 storage on SQLite")
    else:
        raise RuntimeError(f"Unsupported database dialect: {dialect}")


def downgrade() -> None:
    raise RuntimeError(
        "Use the verified database recovery procedure to roll back this migration."
    )
