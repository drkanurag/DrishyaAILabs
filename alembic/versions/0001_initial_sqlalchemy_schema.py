"""Initial SQLAlchemy schema with multi-site isolation and audit log immutability.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-13
"""

from __future__ import annotations

from alembic import op
from sqlalchemy import text

from database.schema_v1 import metadata as v1_metadata

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    v1_metadata.create_all(bind=bind, checkfirst=True)
    if bind.dialect.name == "postgresql":
        bind.execute(
            text(
                """
                CREATE OR REPLACE FUNCTION prevent_audit_log_mutation()
                RETURNS TRIGGER AS $$
                BEGIN
                    RAISE EXCEPTION 'audit_logs is append-only; % is not permitted', TG_OP;
                END;
                $$ LANGUAGE plpgsql;
                """
            )
        )
        bind.execute(
            text(
                """
                DO $$
                BEGIN
                    IF NOT EXISTS (
                        SELECT 1 FROM pg_trigger WHERE tgname = 'trg_audit_logs_immutable'
                    ) THEN
                        CREATE TRIGGER trg_audit_logs_immutable
                        BEFORE UPDATE OR DELETE ON audit_logs
                        FOR EACH ROW EXECUTE FUNCTION prevent_audit_log_mutation();
                    END IF;
                END $$;
                """
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.execute(
            text("DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;")
        )
        bind.execute(text("DROP FUNCTION IF EXISTS prevent_audit_log_mutation();"))
    v1_metadata.drop_all(bind=bind)
