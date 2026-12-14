"""Keep immutable workbook revisions and a site-scoped active pointer."""

import sqlalchemy as sa
from alembic import op

revision = "rev_sagd_revisions"
down_revision = "0010_industrial_governance"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sagd_imports", sa.Column("revision_version", sa.Text, nullable=True))
    op.execute("UPDATE sagd_imports SET revision_version=dataset_version")
    op.create_index(
        "uq_sagd_site_import", "sagd_imports", ["site_id", "import_id"], unique=True
    )
    op.create_table(
        "sagd_active_revisions",
        sa.Column("site_id", sa.Text, primary_key=True),
        sa.Column("active_import_id", sa.Text, nullable=False),
        sa.ForeignKeyConstraint(
            ["site_id", "active_import_id"],
            ["sagd_imports.site_id", "sagd_imports.import_id"],
        ),
    )
    op.execute(
        """INSERT INTO sagd_active_revisions(site_id, active_import_id)
        SELECT site_id, import_id FROM (
            SELECT site_id, import_id, ROW_NUMBER() OVER (
              PARTITION BY site_id ORDER BY completed_at DESC, import_id DESC
            ) AS pos FROM sagd_imports WHERE status='COMPLETED'
        ) AS ranked WHERE pos=1"""
    )
    op.create_table(
        "sagd_import_jobs",
        sa.Column("job_id", sa.Text, primary_key=True),
        sa.Column("site_id", sa.Text, sa.ForeignKey("sites.site_id"), nullable=False),
        sa.Column("user_id", sa.Text, nullable=False),
        sa.Column("mode", sa.Text, nullable=False),
        sa.Column("version", sa.Text, nullable=False),
        sa.Column("replace_existing", sa.Boolean, nullable=False),
        sa.Column("payload", sa.LargeBinary, nullable=True),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("available_at", sa.BigInteger, nullable=False),
        sa.Column("lease_until", sa.BigInteger, nullable=True),
        sa.Column("claim", sa.Text, nullable=True),
        sa.Column("result", sa.Text, nullable=True),
        sa.Column("last_error", sa.Text, nullable=True),
        sa.Column("error_history", sa.Text, nullable=False, server_default="[]"),
    )
    op.create_index(
        "ix_sagd_jobs_claim", "sagd_import_jobs", ["site_id", "status", "available_at"]
    )
    if op.get_bind().dialect.name == "postgresql":
        for table in ("sagd_active_revisions", "sagd_import_jobs"):
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(
                f"""CREATE POLICY site_isolation ON {table}
                   USING (site_id = drishya_current_site())
                   WITH CHECK (site_id = drishya_current_site())"""
            )

    _lock_revisions()


def _lock_revisions():
    """A completed revision is append-only even for direct runtime SQL."""
    tables = (
        "sagd_imports",
        "sagd_historical_alarm_records",
        "sagd_markov_transitions",
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """CREATE FUNCTION sagd_reject_sealed_write() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                IF TG_OP <> 'INSERT' THEN
                    IF EXISTS (SELECT 1 FROM sagd_imports WHERE import_id=OLD.import_id
                               AND status IN ('COMPLETED','REPLACED')) THEN
                        RAISE EXCEPTION 'Sealed dataset revisions are immutable' USING ERRCODE='23514';
                    END IF;
                END IF;
                IF TG_TABLE_NAME <> 'sagd_imports' AND TG_OP <> 'DELETE' THEN
                    IF EXISTS (SELECT 1 FROM sagd_imports WHERE import_id=NEW.import_id
                               AND status IN ('COMPLETED','REPLACED')) THEN
                        RAISE EXCEPTION 'Sealed dataset revisions are immutable' USING ERRCODE='23514';
                    END IF;
                END IF;
                IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
                RETURN NEW;
            END $$"""
        )
        for table in tables:
            actions = (
                "UPDATE OR DELETE"
                if table == "sagd_imports"
                else "INSERT OR UPDATE OR DELETE"
            )
            op.execute(
                f"CREATE TRIGGER sagd_immutable BEFORE {actions} ON {table} "
                "FOR EACH ROW EXECUTE FUNCTION sagd_reject_sealed_write()"
            )
    else:
        for table in tables:
            for action in ("insert", "update", "delete"):
                if table == "sagd_imports" and action == "insert":
                    continue
                refs = []
                if action != "insert":
                    refs.append("OLD.import_id")
                if table != "sagd_imports" and action != "delete":
                    refs.append("NEW.import_id")
                op.execute(
                    f"""CREATE TRIGGER sagd_immutable_{table}_{action}
                    BEFORE {action} ON {table}
                    WHEN EXISTS (SELECT 1 FROM sagd_imports WHERE import_id IN ({",".join(refs)})
                                 AND status IN ('COMPLETED','REPLACED'))
                    BEGIN SELECT RAISE(ABORT,'Sealed dataset revisions are immutable'); END"""
                )


def _unlock_revisions():
    for table in (
        "sagd_imports",
        "sagd_historical_alarm_records",
        "sagd_markov_transitions",
    ):
        if op.get_bind().dialect.name == "postgresql":
            op.execute(f"DROP TRIGGER sagd_immutable ON {table}")
        else:
            for action in ("insert", "update", "delete"):
                op.execute(f"DROP TRIGGER IF EXISTS sagd_immutable_{table}_{action}")
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP FUNCTION sagd_reject_sealed_write()")


def downgrade():
    replacements = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT 1 FROM sagd_imports WHERE revision_version <> dataset_version LIMIT 1"
            )
        )
        .first()
    )
    if replacements:
        raise RuntimeError(
            "Refusing to discard the public version labels of immutable revisions"
        )
    _unlock_revisions()
    op.drop_table("sagd_import_jobs")
    op.drop_table("sagd_active_revisions")
    op.drop_index("uq_sagd_site_import", table_name="sagd_imports")
    op.drop_column("sagd_imports", "revision_version")
