"""Persist approved SOP evidence and retryable notification leases."""

import sqlalchemy as sa
from alembic import op

revision = "gov001"
down_revision = "0010_industrial_governance"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    for table, columns in (
        ("sop_documents", [sa.Column("evidence_text", sa.Text())]),
        ("notifications", [sa.Column("recipient_username", sa.String(128))]),
        (
            "notification_deliveries",
            [
                sa.Column("next_attempt_at", sa.DateTime(timezone=True)),
                sa.Column("lease_until", sa.DateTime(timezone=True)),
                sa.Column("lease_token", sa.String(64)),
            ],
        ),
    ):
        existing = {column["name"] for column in inspector.get_columns(table)}
        for column in columns:
            if column.name not in existing:
                op.add_column(table, column)


def downgrade():
    for column in ("lease_token", "lease_until", "next_attempt_at"):
        op.drop_column("notification_deliveries", column)
    op.drop_column("sop_documents", "evidence_text")
    op.drop_column("notifications", "recipient_username")
