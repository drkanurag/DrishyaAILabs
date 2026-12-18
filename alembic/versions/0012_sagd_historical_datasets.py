"""Add site-isolated, revisioned historical workbook storage.

Revision ID: 0012_sagd_historical_datasets
Revises: 0011_repair_effective_priority
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text

revision = "0012_sagd_historical_datasets"
down_revision = "0011_repair_effective_priority"
branch_labels = None
depends_on = None

SITE_TABLES = (
    "dataset_revisions",
    "historical_alarm_observations",
    "historical_chb_samples",
    "historical_markov_matrices",
    "dataset_active",
    "dataset_import_jobs",
    "dataset_import_errors",
)


def _apply_rls(bind) -> None:
    if bind.dialect.name != "postgresql":
        return
    for table in SITE_TABLES:
        bind.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
        bind.execute(text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
        bind.execute(text(f"DROP POLICY IF EXISTS {table}_site_scope ON {table}"))
        bind.execute(
            text(
                f"""
                CREATE POLICY {table}_site_scope ON {table}
                USING (site_id = NULLIF(current_setting('app.site_id', true), ''))
                WITH CHECK (site_id = NULLIF(current_setting('app.site_id', true), ''))
                """
            )
        )


def _protect_sealed_revisions(bind) -> None:
    if bind.dialect.name == "postgresql":
        bind.execute(
            text(
                """
                CREATE FUNCTION reject_sealed_dataset_write() RETURNS trigger
                LANGUAGE plpgsql AS $$
                DECLARE revision_status TEXT;
                BEGIN
                    IF TG_TABLE_NAME = 'dataset_revisions' THEN
                        IF TG_OP = 'INSERT' THEN RETURN NEW; END IF;
                        revision_status := OLD.status;
                        IF revision_status IN ('COMPLETED', 'REPLACED') THEN
                            RAISE EXCEPTION 'Completed dataset revisions are immutable'
                                USING ERRCODE = '23514';
                        END IF;
                        IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
                        RETURN NEW;
                    END IF;
                    IF TG_OP = 'UPDATE' THEN
                        SELECT status INTO revision_status FROM dataset_revisions
                        WHERE site_id = OLD.site_id AND import_id = OLD.import_id;
                        IF revision_status IN ('COMPLETED', 'REPLACED') THEN
                            RAISE EXCEPTION 'Completed dataset revisions are immutable'
                                USING ERRCODE = '23514';
                        END IF;
                    END IF;
                    IF TG_OP = 'DELETE' THEN
                        SELECT status INTO revision_status FROM dataset_revisions
                        WHERE site_id = OLD.site_id AND import_id = OLD.import_id;
                    ELSE
                        SELECT status INTO revision_status FROM dataset_revisions
                        WHERE site_id = NEW.site_id AND import_id = NEW.import_id;
                    END IF;
                    IF revision_status IN ('COMPLETED', 'REPLACED') THEN
                        RAISE EXCEPTION 'Completed dataset revisions are immutable'
                            USING ERRCODE = '23514';
                    END IF;
                    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
                    RETURN NEW;
                END
                $$
                """
            )
        )
        for table in (
            "dataset_revisions",
            "historical_alarm_observations",
            "historical_chb_samples",
            "historical_markov_matrices",
        ):
            actions = (
                "UPDATE OR DELETE"
                if table == "dataset_revisions"
                else "INSERT OR UPDATE OR DELETE"
            )
            bind.execute(
                text(
                    f"CREATE TRIGGER {table}_immutable BEFORE {actions} ON {table} "
                    "FOR EACH ROW EXECUTE FUNCTION reject_sealed_dataset_write()"
                )
            )
        return

    for table in (
        "historical_alarm_observations",
        "historical_chb_samples",
        "historical_markov_matrices",
    ):
        for action in ("insert", "update", "delete"):
            checks = []
            if action != "insert":
                checks.append(
                    """EXISTS (SELECT 1 FROM dataset_revisions
                       WHERE site_id = OLD.site_id AND import_id = OLD.import_id
                         AND status IN ('COMPLETED', 'REPLACED'))"""
                )
            if action != "delete":
                checks.append(
                    """EXISTS (SELECT 1 FROM dataset_revisions
                       WHERE site_id = NEW.site_id AND import_id = NEW.import_id
                         AND status IN ('COMPLETED', 'REPLACED'))"""
                )
            bind.execute(
                text(
                    f"""
                    CREATE TRIGGER {table}_immutable_{action}
                    BEFORE {action} ON {table}
                    WHEN {" OR ".join(checks)}
                    BEGIN
                        SELECT RAISE(ABORT, 'Completed dataset revisions are immutable');
                    END
                    """
                )
            )
    for action in ("update", "delete"):
        bind.execute(
            text(
                f"""
                CREATE TRIGGER dataset_revisions_immutable_{action}
                BEFORE {action} ON dataset_revisions
                WHEN OLD.status IN ('COMPLETED', 'REPLACED')
                BEGIN
                    SELECT RAISE(ABORT, 'Completed dataset revisions are immutable');
                END
                """
            )
        )


def upgrade() -> None:
    op.create_table(
        "dataset_revisions",
        sa.Column("site_id", sa.String(64), nullable=False),
        sa.Column("import_id", sa.Text(), nullable=False),
        sa.Column("dataset_name", sa.Text(), nullable=False),
        sa.Column("dataset_version", sa.Text(), nullable=False),
        sa.Column("revision_version", sa.Text(), nullable=True),
        sa.Column("source_filename", sa.Text(), nullable=False),
        sa.Column("file_sha256", sa.String(64), nullable=False),
        sa.Column("parser_version", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("source_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("imported_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rejected_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duplicate_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("coverage_start", sa.DateTime(timezone=False), nullable=True),
        sa.Column("coverage_end", sa.DateTime(timezone=False), nullable=True),
        sa.Column("source_metadata", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("quality_report", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("imported_by", sa.String(128), nullable=False),
        sa.Column("previous_import_id", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("site_id", "import_id", name="pk_dataset_revisions"),
        sa.ForeignKeyConstraint(["site_id"], ["sites.site_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["site_id", "previous_import_id"],
            ["dataset_revisions.site_id", "dataset_revisions.import_id"],
            name="fk_dataset_revision_previous",
        ),
        sa.UniqueConstraint("site_id", "file_sha256", "dataset_version"),
    )
    op.create_index(
        "ix_dataset_revisions_site_status",
        "dataset_revisions",
        ["site_id", "status", "created_at"],
    )
    op.create_index(
        "ix_dataset_revisions_site_sha",
        "dataset_revisions",
        ["site_id", "file_sha256"],
    )

    op.create_table(
        "historical_alarm_observations",
        sa.Column("record_id", sa.String(64), nullable=False),
        sa.Column("site_id", sa.String(64), nullable=False),
        sa.Column("import_id", sa.Text(), nullable=False),
        sa.Column("source_sheet", sa.Text(), nullable=False),
        sa.Column("source_row_id", sa.Integer(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=False), nullable=False),
        sa.Column("source_timezone", sa.String(64), nullable=True),
        sa.Column("tag_name", sa.String(128), nullable=False),
        sa.Column("severity", sa.Integer(), nullable=False),
        sa.Column("alarm_group", sa.String(64), nullable=False),
        sa.Column("alarm_type", sa.String(32), nullable=False),
        sa.Column("plant_area", sa.String(32), nullable=False),
        sa.Column("is_evaporator", sa.Boolean(), nullable=False),
        sa.Column("is_3k_series", sa.Boolean(), nullable=False),
        sa.Column("source_order", sa.Integer(), nullable=False),
        sa.Column("row_hash", sa.String(64), nullable=False),
        sa.Column("duplicate_fingerprint", sa.String(64), nullable=False),
        sa.Column("original_values", sa.Text(), nullable=False),
        sa.Column("normalized_values", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint(
            "site_id", "record_id", name="pk_historical_alarm_observations"
        ),
        sa.ForeignKeyConstraint(
            ["site_id", "import_id"],
            ["dataset_revisions.site_id", "dataset_revisions.import_id"],
            ondelete="CASCADE",
            name="fk_historical_observation_revision",
        ),
        sa.UniqueConstraint(
            "site_id",
            "import_id",
            "source_sheet",
            "source_row_id",
            name="uq_historical_observation_source_row",
        ),
    )
    op.create_index(
        "ix_historical_time_key",
        "historical_alarm_observations",
        ["site_id", "import_id", "occurred_at", "source_row_id"],
    )
    op.create_index(
        "ix_historical_scope_time",
        "historical_alarm_observations",
        ["site_id", "import_id", "alarm_group", "occurred_at"],
    )
    op.create_index(
        "ix_historical_tag_time",
        "historical_alarm_observations",
        ["site_id", "import_id", "tag_name", "occurred_at"],
    )

    op.create_table(
        "historical_chb_samples",
        sa.Column("sample_id", sa.String(64), nullable=False),
        sa.Column("site_id", sa.String(64), nullable=False),
        sa.Column("import_id", sa.Text(), nullable=False),
        sa.Column("source_sheet", sa.Text(), nullable=False),
        sa.Column("source_row_id", sa.Integer(), nullable=False),
        sa.Column("tag_name", sa.String(128), nullable=False),
        sa.Column("chb_label", sa.SmallInteger(), nullable=False),
        sa.Column("original_values", sa.Text(), nullable=False),
        sa.Column("normalized_values", sa.Text(), nullable=False),
        sa.Column("features", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint(
            "site_id", "sample_id", name="pk_historical_chb_samples"
        ),
        sa.CheckConstraint("chb_label IN (0, 1)", name="ck_historical_chb_binary"),
        sa.ForeignKeyConstraint(
            ["site_id", "import_id"],
            ["dataset_revisions.site_id", "dataset_revisions.import_id"],
            ondelete="CASCADE",
            name="fk_historical_chb_revision",
        ),
        sa.UniqueConstraint(
            "site_id",
            "import_id",
            "source_sheet",
            "source_row_id",
            name="uq_historical_chb_source_row",
        ),
    )
    op.create_index(
        "ix_historical_chb_revision",
        "historical_chb_samples",
        ["site_id", "import_id", "source_sheet", "chb_label"],
    )

    op.create_table(
        "historical_markov_matrices",
        sa.Column("site_id", sa.String(64), nullable=False),
        sa.Column("import_id", sa.Text(), nullable=False),
        sa.Column("matrix_kind", sa.String(24), nullable=False),
        sa.Column("current_type", sa.String(32), nullable=False),
        sa.Column("next_type", sa.String(32), nullable=False),
        sa.Column("alarm_count", sa.Integer(), nullable=False),
        sa.Column("probability", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint(
            "site_id",
            "import_id",
            "matrix_kind",
            "current_type",
            "next_type",
            name="pk_historical_markov_matrices",
        ),
        sa.CheckConstraint(
            "alarm_count >= 0 AND probability >= 0 AND probability <= 1",
            name="ck_historical_markov_values",
        ),
        sa.ForeignKeyConstraint(
            ["site_id", "import_id"],
            ["dataset_revisions.site_id", "dataset_revisions.import_id"],
            ondelete="CASCADE",
            name="fk_historical_markov_revision",
        ),
    )

    op.create_table(
        "dataset_active",
        sa.Column("site_id", sa.String(64), nullable=False),
        sa.Column("active_import_id", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("site_id", name="pk_dataset_active"),
        sa.ForeignKeyConstraint(
            ["site_id", "active_import_id"],
            ["dataset_revisions.site_id", "dataset_revisions.import_id"],
            name="fk_dataset_active_revision",
        ),
    )

    op.create_table(
        "dataset_import_jobs",
        sa.Column("job_id", sa.Text(), primary_key=True),
        sa.Column("site_id", sa.String(64), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("replace_existing", sa.Boolean(), nullable=False),
        sa.Column("expected_active_revision", sa.Text(), nullable=True),
        sa.Column("payload", sa.LargeBinary(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("progress", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("available_at", sa.BigInteger(), nullable=False),
        sa.Column("lease_until", sa.BigInteger(), nullable=True),
        sa.Column("claim", sa.Text(), nullable=True),
        sa.Column("result", sa.Text(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("error_history", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["site_id"], ["sites.site_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.user_id"]),
        sa.CheckConstraint(
            "progress >= 0 AND progress <= 100", name="ck_dataset_job_progress"
        ),
        sa.UniqueConstraint("site_id", "job_id", name="uq_dataset_job_site_id"),
    )
    op.create_index(
        "ix_dataset_jobs_claim",
        "dataset_import_jobs",
        ["site_id", "status", "available_at", "job_id"],
    )

    op.create_table(
        "dataset_import_errors",
        sa.Column("error_id", sa.Text(), primary_key=True),
        sa.Column("site_id", sa.String(64), nullable=False),
        sa.Column("import_id", sa.Text(), nullable=True),
        sa.Column("job_id", sa.Text(), nullable=True),
        sa.Column("source_sheet", sa.Text(), nullable=True),
        sa.Column("source_row_id", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(64), nullable=False),
        sa.Column("safe_message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["site_id"], ["sites.site_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["site_id", "import_id"],
            ["dataset_revisions.site_id", "dataset_revisions.import_id"],
        ),
        sa.ForeignKeyConstraint(
            ["site_id", "job_id"],
            ["dataset_import_jobs.site_id", "dataset_import_jobs.job_id"],
        ),
    )
    op.create_index(
        "ix_dataset_import_errors_site_created",
        "dataset_import_errors",
        ["site_id", "created_at"],
    )

    _protect_sealed_revisions(op.get_bind())
    _apply_rls(op.get_bind())


def downgrade() -> None:
    bind = op.get_bind()
    if "dataset_revisions" in set(inspect(bind).get_table_names()):
        if bind.dialect.name == "postgresql":
            bind.execute(
                text("ALTER TABLE dataset_revisions NO FORCE ROW LEVEL SECURITY")
            )
        count = bind.execute(
            text("SELECT COUNT(*) FROM dataset_revisions")
        ).scalar_one()
        if count:
            raise RuntimeError(
                "Refusing to drop imported dataset revisions during downgrade"
            )
    if bind.dialect.name == "postgresql":
        for table in (
            "dataset_revisions",
            "historical_alarm_observations",
            "historical_chb_samples",
            "historical_markov_matrices",
        ):
            bind.execute(text(f"DROP TRIGGER IF EXISTS {table}_immutable ON {table}"))
        bind.execute(text("DROP FUNCTION IF EXISTS reject_sealed_dataset_write()"))
    op.drop_table("dataset_import_errors")
    op.drop_table("dataset_import_jobs")
    op.drop_table("dataset_active")
    op.drop_table("historical_markov_matrices")
    op.drop_table("historical_chb_samples")
    op.drop_table("historical_alarm_observations")
    op.drop_table("dataset_revisions")
