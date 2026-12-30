"""Add user privacy, dataset context, and structured payload columns to investigations.

Revision ID: 0017_assistant_privacy_and_structured_responses
Revises: 0016_import_idempotency_and_rationalization_identity
Create Date: 2026-12-30
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0017_assistant_privacy_and_structured_responses"
down_revision = "0016_import_idempotency_and_rationalization_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("investigations") as batch:
        batch.add_column(sa.Column("user_id", sa.String(64), nullable=True))
        batch.add_column(sa.Column("dataset_revision_id", sa.Text(), nullable=True))
        batch.add_column(sa.Column("section", sa.String(64), nullable=True))
        batch.add_column(sa.Column("provider_mode", sa.String(32), nullable=True))
        batch.add_column(sa.Column("response_status", sa.String(32), nullable=True))
        batch.add_column(sa.Column("structured_payload", sa.Text(), nullable=True))
    op.create_index(
        "ix_investigations_site_user_created",
        "investigations",
        ["site_id", "user_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_investigations_site_user_created", table_name="investigations")
    with op.batch_alter_table("investigations") as batch:
        batch.drop_column("structured_payload")
        batch.drop_column("response_status")
        batch.drop_column("provider_mode")
        batch.drop_column("section")
        batch.drop_column("dataset_revision_id")
        batch.drop_column("user_id")
