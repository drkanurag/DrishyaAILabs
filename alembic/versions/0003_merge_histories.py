"""Unify the main ORM and verified SQLAlchemy-Core migration histories."""

revision = "0003_merge_histories"
down_revision = ("0001_initial", "0002_site_controls")
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    raise RuntimeError("Restore a pre-upgrade backup to roll back this history merge.")
