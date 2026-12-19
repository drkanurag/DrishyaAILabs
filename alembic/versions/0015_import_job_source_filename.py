"""Record the uploaded workbook's safe filename on import jobs.

Revision ID: 0015_import_job_source_filename
Revises: 0014_canonical_alarm_metadata
Create Date: 2026-12-20
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0015_import_job_source_filename"
down_revision = "0014_canonical_alarm_metadata"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("dataset_import_jobs") as batch:
        batch.add_column(sa.Column("source_filename", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("dataset_import_jobs") as batch:
        batch.drop_column("source_filename")
