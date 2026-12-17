"""Support transaction-scoped restricted runtime access and membership discovery."""

from alembic import op

revision = "0011_runtime_rls"
down_revision = "0010_industrial_governance"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(
        """CREATE POLICY runtime_site_directory ON public.sites
           FOR SELECT TO drishya_app USING (drishya_current_site() IS NULL AND
                 current_setting('drishya.site_directory', true) = 'on')"""
    )
    op.execute(
        """CREATE POLICY runtime_membership_lookup ON public.memberships
           FOR SELECT TO drishya_app
           USING (drishya_current_site() IS NULL AND
                  user_id = NULLIF(current_setting('drishya.auth_user_id', true), ''))"""
    )
    op.execute(
        """CREATE POLICY runtime_signed_out_audit ON public.audit_logs
           FOR INSERT TO drishya_app
           WITH CHECK (drishya_current_site() IS NULL AND site_id IS NULL
                       AND action = 'LOGIN_FAILED')"""
    )
    # This legacy join table lacks site_id, so isolate it through both parents.
    op.execute("ALTER TABLE public.incident_events ENABLE ROW LEVEL SECURITY")
    op.execute(
        """CREATE POLICY linked_site_isolation ON public.incident_events FOR ALL TO PUBLIC
           USING (EXISTS (SELECT 1 FROM public.incidents i
                          WHERE i.incident_id=incident_events.incident_id
                            AND i.site_id=drishya_current_site())
                  AND EXISTS (SELECT 1 FROM public.alarm_events a
                              WHERE a.event_id=incident_events.event_id
                                AND a.site_id=drishya_current_site()))
           WITH CHECK (EXISTS (SELECT 1 FROM public.incidents i
                               WHERE i.incident_id=incident_events.incident_id
                                 AND i.site_id=drishya_current_site())
                       AND EXISTS (SELECT 1 FROM public.alarm_events a
                                   WHERE a.event_id=incident_events.event_id
                                     AND a.site_id=drishya_current_site()))"""
    )
    op.execute("REVOKE UPDATE, DELETE ON public.sites FROM drishya_app")


def downgrade():
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("GRANT UPDATE, DELETE ON public.sites TO drishya_app")
    op.execute("DROP POLICY linked_site_isolation ON public.incident_events")
    op.execute("ALTER TABLE public.incident_events DISABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY runtime_signed_out_audit ON public.audit_logs")
    op.execute("DROP POLICY runtime_membership_lookup ON public.memberships")
    op.execute("DROP POLICY runtime_site_directory ON public.sites")
