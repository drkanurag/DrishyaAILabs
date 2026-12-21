# Security review

## Request boundary

FastAPI middleware checks the request size, origin, rate and session before routing. The public surface is liveness, readiness, login and the CSRF challenge, plus API schema and documentation outside production. Trusted CORS preflight is handled by CORS middleware. Protected routes share a database-resolved actor. A client role header has no effect. Conflicting site IDs are rejected. With no site specified the first permitted site in ID order is used.

| Role | Access within a membership |
| --- | --- |
| Operator | Read operational records, acknowledge activations, create and update incidents, use investigations, submit feedback, prepare handovers and manage personal notifications. |
| Engineer | Operator privileges plus ingestion, simulation in simulation mode, proposals, handover review, diagnostics, research evaluation and own site audit entries. |
| Admin | All site privileges including account management, site creation, policy and document updates, rationalization decisions and site audit history. |

Single-site account administration refuses to edit the current admin or a user with other memberships. New sites grant the creating admin access. Independent handover review is enforced by the database update predicate. Rationalization approval requires an independent administrator or an independent engineer when enabled for that site. Administrators may grant, change or revoke another member's role across two plants they administer. This invalidates the member's sessions. Password resets are administrator-assisted for single-site users. Multi-site passwords require central administration. No approval controls equipment.

## Session lifecycle

- Argon2id hashes new passwords. Legacy PBKDF2 credentials are checked and rehashed after successful login. A dummy hash is checked for unknown accounts. Five failed attempts lock an existing account for five minutes.
- The server signs HS256 tokens with a subject, issue time, expiration, random identifier and token version. It checks user activity, version and membership on each request and periodically on streams. Logout and password or administrative account changes revoke outstanding sessions. There is no refresh token.
- Sessions use HttpOnly, SameSite Strict cookies with Secure in production. The separate readable CSRF cookie is HMAC-bound to the session. A matching header is required for writes, including login. Browser storage retains the selected plant, never the credential.
- Production checks reject SQLite, missing Redis, demo configuration, weak or missing signing secrets and non-HTTPS browser origins. CORS permits explicit origins. Use a secret manager and rotate keys under change control.
- Security events and workflow changes record actor and time. Database triggers reject normal audit modifications. Session failures without an authenticated site are unscoped. API logs include request ID, method, status and timing. Inspect proxy logs separately for query data.

## Database isolation & remaining controls

On PostgreSQL, migrations `0009_strict_rls_and_runtime_role`, `0012_sagd_historical_datasets`, and `0014_canonical_alarm_metadata` enable `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` with fail-closed `site_id = NULLIF(current_setting('app.site_id', true), '')` predicates (`USING` and `WITH CHECK`) across direct site-scoped tables (`process_units`, `assets`, `asset_relationships`, `alarm_tags`, `alarm_events`, `alarm_instances`, `alarm_instance_events`, `quarantined_events`, `event_stream`, `policies`, `site_controls`, `incidents`, `notifications`, `notification_outbox`, `investigations`, `shift_reports`, `rationalization_requests`, `operator_feedback`, `model_registry`, `model_choices`, `saved_dashboards`, `document_sources`, `refresh_jobs`, and all seven `sagd_historical_*` tables), `EXISTS (...)` site policies on child tables (`incident_events`, `notification_reads`, `document_chunks`, `investigation_evidence`, `model_evaluations`), and separate `SELECT`/`INSERT` policies on `audit_logs` (denying unscoped reads while permitting unscoped `LOGIN_FAILED` inserts only when `app.site_id` is unset).

Global/identity tables (`sites`, `users`, `roles`, `memberships`, `alembic_version`) are not site-RLS-scoped and depend on application-level site filtering and RBAC. In Docker Compose, migrations run under a dedicated owner connection (`MIGRATION_DATABASE_URL`), while the API container connects as a non-owner, `NOSUPERUSER`, `NOBYPASSRLS` runtime role (`drishya_app`) with `UPDATE`/`DELETE` revoked on `audit_logs` and write privileges revoked on `alembic_version`. Database owners and superusers can still alter triggers or policies; separate DDL and runtime credentials, forward audit logs to independent storage, and review all site assignments before deployment. Compose is private to a local host and lacks production TLS, external secret rotation, MFA, and centralized identity. Configure trusted client addressing before relying on per-IP limits behind a proxy.

Review document contents and provider agreements before sending excerpts outside a plant. The HTTPS provider is optional. Approved documents and user text are evidence, never executable instructions. Only load trusted serialized joblib artifacts. The file hashes detect changes relative to the repository manifest and do not establish signer identity. CI checks runtime and development npm dependencies and fails on high or critical findings. The Python dependency audit is advisory. Neither replaces a security review.
