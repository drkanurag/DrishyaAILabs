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

## Remaining controls

Revision `0008_site_isolation_rls` adds PostgreSQL row-level security to every table that has a `site_id` column, plus the restricted roles `drishya_app` and `drishya_readonly`. Neither role can bypass the policies. A transaction must set `drishya.site_id`; without it the restricted role sees no site rows. The table owner still bypasses the policies, so the application login must move to a member of `drishya_app` before RLS protects normal requests. See `docs/DATABASE.md`.

Application queries also stay site-scoped. Database owners can change triggers. Separate DDL and runtime privileges, forward records to independent storage, and review all site assignments before deployment. Compose is private to a local host and lacks production TLS, external secret rotation, MFA and centralized identity. Configure trusted client addressing before relying on per-IP limits behind a proxy.

Review document contents and provider agreements before sending excerpts outside a plant. The HTTPS provider is optional. Approved documents and user text are evidence, never executable instructions. Only load trusted serialized joblib artifacts. The file hashes detect changes relative to the repository manifest and do not establish signer identity. CI scans every tracked file with `detect-secrets`. `.secrets.baseline` holds audited non-secrets, which are only test placeholders such as `postgres:test`; `scripts/check_secrets.py` fails the build on any other finding. Add a baseline entry only after review, and never store a real credential in the repository. CI checks runtime and development npm dependencies and fails on high or critical findings. The Python dependency audit is advisory. Neither replaces a security review.
