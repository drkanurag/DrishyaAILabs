"""Join the runtime security, immutable revisions and governance heads."""

revision = "0012_drishya_fix_merge"
down_revision = ("0011_runtime_rls", "rev_sagd_revisions", "gov001")
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
