"""Per-site governance, immutable model choices and recoverable handover jobs."""

from alembic import op
import sqlalchemy as sa

revision = "0002_site_controls"
down_revision = "0001_core"


def upgrade():
    op.create_table(
        "site_controls",
        sa.Column("site_id", sa.Text, sa.ForeignKey("sites.site_id"), primary_key=True),
        sa.Column("engineer_review", sa.Integer, nullable=False, server_default="0"),
    )
    op.create_table(
        "model_choices",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("site_id", sa.Text, sa.ForeignKey("sites.site_id"), nullable=False),
        sa.Column("model_id", sa.Text, sa.ForeignKey("model_registry.model_id")),
        sa.Column("actor", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("created_at", sa.Text, nullable=False),
    )
    op.create_index("ix_choices", "model_choices", ["site_id", "id"])
    for name, kind in (
        ("user_id", sa.Text),
        ("hours", sa.Integer),
        ("lease_until", sa.Integer),
        ("claim", sa.Text),
    ):
        op.add_column("refresh_jobs", sa.Column(name, kind))
    op.add_column(
        "refresh_jobs",
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
    )
    # Older jobs did not persist enough information to reproduce the request.
    op.execute(
        "UPDATE refresh_jobs SET status='FAILED' WHERE status IN ('QUEUED','RUNNING')"
    )
    op.create_index(
        "ix_jobs_pending", "refresh_jobs", ["status", "lease_until", "created_at"]
    )
    op.create_index(
        "ix_events_console", "alarm_events", ["site_id", "console_id", "occurred_at"]
    )
    op.create_index("ix_events_received", "alarm_events", ["site_id", "received_at"])
    op.create_index("ix_documents_site", "document_sources", ["site_id", "asset_id"])
    op.create_index("ix_chunks_document", "document_chunks", ["document_id"])


def downgrade():
    raise RuntimeError("Restore the verified backup to retain workflow history.")
