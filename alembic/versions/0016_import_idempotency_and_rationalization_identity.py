"""Add import job idempotency keys and canonical identity columns to rationalization requests.

Revision ID: 0016_import_idempotency_and_rationalization_identity
Revises: 0015_import_job_source_filename
Create Date: 2026-12-29
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0016_import_idempotency_and_rationalization_identity"
down_revision = "0015_import_job_source_filename"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("dataset_import_jobs") as batch:
        batch.add_column(sa.Column("idempotency_key", sa.String(128), nullable=True))
        batch.add_column(sa.Column("request_fingerprint", sa.String(64), nullable=True))
        batch.create_unique_constraint(
            "uq_dataset_jobs_site_user_idempotency",
            ["site_id", "user_id", "idempotency_key"],
        )

    with op.batch_alter_table("rationalization_requests") as batch:
        batch.add_column(sa.Column("canonical_alarm_id", sa.String(128), nullable=True))
        batch.add_column(sa.Column("asset_id", sa.String(64), nullable=True))
        batch.add_column(sa.Column("console_id", sa.String(64), nullable=True))
        batch.add_column(sa.Column("alarm_type", sa.String(64), nullable=True))
        batch.add_column(
            sa.Column(
                "identity_status",
                sa.String(32),
                nullable=False,
                server_default="LEGACY_UNRESOLVED",
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("rationalization_requests") as batch:
        batch.drop_column("identity_status")
        batch.drop_column("alarm_type")
        batch.drop_column("console_id")
        batch.drop_column("asset_id")
        batch.drop_column("canonical_alarm_id")

    with op.batch_alter_table("dataset_import_jobs") as batch:
        batch.drop_constraint(
            "uq_dataset_jobs_site_user_idempotency", type_="unique"
        )
        batch.drop_column("request_fingerprint")
        batch.drop_column("idempotency_key")
