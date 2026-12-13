"""Store the authorized SAGD historical alarm workbook in its own tables.

Revision ID: 0009_sagd_historical
Revises: 0008_site_isolation_rls

The historical workbook is a timestamp-only event log. It has no ACTIVE or
CLEARED transitions, no asset ids and no console ids, so it does not belong in
``alarm_events``. These tables keep it separate and keep the original
timezone-naive timestamps.

Three tables:

- ``sagd_imports``: one row per imported workbook, keyed by site and file hash.
- ``sagd_historical_alarm_records``: one row per workbook alarm record.
- ``sagd_markov_transitions``: the 5x5 next-alarm-type matrix of one import.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009_sagd_historical"
down_revision = "0008_site_isolation_rls"
branch_labels = None
depends_on = None

RECORDS = "sagd_historical_alarm_records"


def _protect() -> None:
    """Apply the site-isolation policy of revision 0008 to the new tables."""
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    for table in ("sagd_imports", RECORDS):
        op.execute(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS site_isolation ON {table}')
        op.execute(
            f"""CREATE POLICY site_isolation ON {table} FOR ALL TO PUBLIC
                USING (site_id = drishya_current_site())
                WITH CHECK (site_id = drishya_current_site())"""
        )
    op.execute(
        "ALTER TABLE sagd_markov_transitions ENABLE ROW LEVEL SECURITY"
    )
    op.execute(
        "DROP POLICY IF EXISTS site_isolation ON sagd_markov_transitions"
    )
    op.execute(
        """CREATE POLICY site_isolation ON sagd_markov_transitions FOR ALL TO PUBLIC
           USING (EXISTS (SELECT 1 FROM sagd_imports AS i
                          WHERE i.import_id = sagd_markov_transitions.import_id
                            AND i.site_id = drishya_current_site()))"""
    )


def upgrade() -> None:
    op.create_table(
        "sagd_imports",
        sa.Column("import_id", sa.Text, primary_key=True),
        sa.Column(
            "site_id", sa.Text, sa.ForeignKey("sites.site_id"), nullable=False
        ),
        sa.Column("dataset_name", sa.Text, nullable=False),
        sa.Column("dataset_version", sa.Text, nullable=False),
        sa.Column("file_sha256", sa.String(64), nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("source_rows", sa.Integer, nullable=False, server_default="0"),
        sa.Column("imported_rows", sa.Integer, nullable=False, server_default="0"),
        sa.Column("rejected_rows", sa.Integer, nullable=False, server_default="0"),
        sa.Column("duplicate_rows", sa.Integer, nullable=False, server_default="0"),
        sa.Column("coverage_start", sa.DateTime(timezone=False), nullable=True),
        sa.Column("coverage_end", sa.DateTime(timezone=False), nullable=True),
        sa.Column("imported_by", sa.String(128), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "site_id",
            "file_sha256",
            "dataset_version",
            name="uq_sagd_imports_site_file_version",
        ),
        sa.UniqueConstraint(
            "site_id", "dataset_version", name="uq_sagd_imports_site_version"
        ),
    )
    op.create_index("ix_sagd_imports_site_status", "sagd_imports", ["site_id", "status"])

    op.create_table(
        RECORDS,
        sa.Column("record_id", sa.Text, primary_key=True),
        sa.Column(
            "site_id", sa.Text, sa.ForeignKey("sites.site_id"), nullable=False
        ),
        sa.Column(
            "import_id",
            sa.Text,
            sa.ForeignKey("sagd_imports.import_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_row_id", sa.Integer, nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=False), nullable=False),
        sa.Column("source_timezone", sa.String(64), nullable=True),
        sa.Column("tag_name", sa.String(128), nullable=False),
        sa.Column("severity", sa.Integer, nullable=False),
        sa.Column("alarm_group", sa.String(64), nullable=False),
        sa.Column("alarm_type", sa.String(32), nullable=False),
        sa.Column("plant_area", sa.String(32), nullable=False),
        sa.Column("is_evaporator", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("is_3k_series", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("source_order", sa.Integer, nullable=False),
        sa.Column("row_hash", sa.String(64), nullable=False),
        sa.UniqueConstraint("import_id", "source_order", name="uq_sagd_row_order"),
    )
    op.create_index(
        "idx_sagd_site_timestamp", RECORDS, ["site_id", "occurred_at"]
    )
    op.create_index(
        "idx_sagd_site_tag_timestamp", RECORDS, ["site_id", "tag_name", "occurred_at"]
    )
    op.create_index(
        "idx_sagd_site_group_timestamp",
        RECORDS,
        ["site_id", "alarm_group", "occurred_at"],
    )
    op.create_index("idx_sagd_site_alarm_type", RECORDS, ["site_id", "alarm_type"])
    op.create_index("idx_sagd_site_severity", RECORDS, ["site_id", "severity"])
    op.create_index("idx_sagd_import_id", RECORDS, ["import_id"])
    op.create_index(
        "idx_sagd_site_plant_area", RECORDS, ["site_id", "plant_area"]
    )

    op.create_table(
        "sagd_markov_transitions",
        sa.Column(
            "import_id",
            sa.Text,
            sa.ForeignKey("sagd_imports.import_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("current_type", sa.String(32), primary_key=True),
        sa.Column("next_type", sa.String(32), primary_key=True),
        sa.Column("alarm_count", sa.Integer, nullable=False),
        sa.Column("probability", sa.Float, nullable=False),
    )
    _protect()


def downgrade() -> None:
    op.drop_table("sagd_markov_transitions")
    op.drop_table(RECORDS)
    op.drop_table("sagd_imports")
