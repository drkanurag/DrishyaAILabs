from alembic import op

from database.schema_v1 import upgrade_schema

revision = "0001_core"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    upgrade_schema(op.get_bind())


def downgrade():
    raise RuntimeError(
        "Restore a pre-upgrade backup. Automatic downgrade would discard new records."
    )
