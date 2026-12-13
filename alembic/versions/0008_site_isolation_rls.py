"""Add restricted database roles and site-isolation policies (PostgreSQL).

Revision ID: 0008_site_isolation_rls
Revises: 0007_alarm_lifecycle_timestamps

Every table that has a ``site_id`` column gets row-level security (RLS) and one
policy: a row is visible and writable only when ``site_id`` equals the value in
the ``drishya.site_id`` session setting. Set the value per transaction:

    SELECT set_config('drishya.site_id', 'sagd-demo-01', true);

Two restricted roles are created. They cannot bypass RLS:

- ``drishya_app``: SELECT, INSERT, UPDATE and DELETE on site tables.
- ``drishya_readonly``: SELECT only.

The table owner keeps its current access because PostgreSQL does not apply RLS
to a table owner unless the table forces it. This migration does not force RLS,
so the existing application login is unchanged. Connect as ``drishya_app`` to get
enforcement; see ``docs/DATABASE.md``.

SQLite has no roles or RLS, so the migration is a no-op there.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008_site_isolation_rls"
down_revision = "0007_alarm_lifecycle_timestamps"
branch_labels = None
depends_on = None

ROLES = {
    "drishya_app": "SELECT, INSERT, UPDATE, DELETE",
    "drishya_readonly": "SELECT",
}
POLICY = "site_isolation"
SETTING = "drishya.site_id"
FUNCTION = "drishya_current_site"
SKIP_TABLES = {"alembic_version"}


def _site_tables(bind) -> list[str]:
    rows = bind.execute(
        sa.text(
            """SELECT c.table_name
               FROM information_schema.columns AS c
               JOIN information_schema.tables AS t
                 ON t.table_schema = c.table_schema
                AND t.table_name = c.table_name
                AND t.table_type = 'BASE TABLE'
               WHERE c.table_schema = 'public' AND c.column_name = 'site_id'
               ORDER BY c.table_name"""
        )
    ).scalars()
    return [name for name in rows if name not in SKIP_TABLES]


def _create_roles() -> None:
    for role in ROLES:
        op.execute(
            f"""DO $$
                BEGIN
                  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                    CREATE ROLE {role} NOLOGIN NOSUPERUSER NOCREATEDB
                      NOCREATEROLE NOBYPASSRLS;
                  END IF;
                END $$"""
        )
        # A role must not be able to turn enforcement off by itself.
        op.execute(f"ALTER ROLE {role} SET row_security = on")


def _create_function() -> None:
    op.execute(
        f"""CREATE OR REPLACE FUNCTION {FUNCTION}() RETURNS text
            LANGUAGE sql STABLE PARALLEL SAFE AS $$
              SELECT NULLIF(current_setting('{SETTING}', true), '')
            $$"""
    )


def _policies(tables: list[str]) -> None:
    for table in tables:
        op.execute(f'ALTER TABLE public."{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON public."{table}"')
        op.execute(
            f"""CREATE POLICY {POLICY} ON public."{table}" FOR ALL TO PUBLIC
                USING (site_id = {FUNCTION}())
                WITH CHECK (site_id = {FUNCTION}())"""
        )


def _grants() -> None:
    for role, privileges in ROLES.items():
        op.execute(f"GRANT USAGE ON SCHEMA public TO {role}")
        op.execute(f"GRANT {privileges} ON ALL TABLES IN SCHEMA public TO {role}")
        op.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}")
        # Tables created later by the same owner get the same grants.
        op.execute(
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
            f"GRANT {privileges} ON TABLES TO {role}"
        )
    # Migration state stays with the owner.
    for role in ROLES:
        op.execute(f"REVOKE ALL ON alembic_version FROM {role}")


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        print("0008: skipped; site isolation roles and policies are PostgreSQL only")
        return
    tables = _site_tables(bind)
    if not tables:
        print("0008: no tables with a site_id column; nothing to isolate")
        return
    _create_roles()
    _create_function()
    _policies(tables)
    _grants()
    print(f"0008: site isolation enabled on {len(tables)} tables")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    for table in _site_tables(bind):
        op.execute(f'DROP POLICY IF EXISTS {POLICY} ON public."{table}"')
        op.execute(f'ALTER TABLE public."{table}" DISABLE ROW LEVEL SECURITY')
    for role in ROLES:
        op.execute(
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
            f"REVOKE ALL ON TABLES FROM {role}"
        )
        op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {role}")
        op.execute(f"REVOKE ALL ON SCHEMA public FROM {role}")
        op.execute(f"DROP ROLE IF EXISTS {role}")
    op.execute(f"DROP FUNCTION IF EXISTS {FUNCTION}()")
