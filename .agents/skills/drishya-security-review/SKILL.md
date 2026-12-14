---
name: drishya-security-review
description: Security checklist for the Drishya API, database and upload paths. Use before a release, after a new endpoint, or when a change touches authentication, site isolation, files or secrets.
---

# Drishya security review

Work through every item. Record the result as PASS, FAIL or NOT_APPLICABLE with
the file or command that proves it.

## Authentication and site isolation

1. Every new endpoint has an actor dependency. Anonymous access returns 401.
2. A write endpoint has a permission check. A role without the permission gets
   403, not data.
3. Every query filters by `site_id` from the session, never from the body.
4. A request for a site the actor does not belong to returns 403.
5. New tables get the `0008` row-level security policies. Check the migration
   and run the PostgreSQL isolation tests.

## Input and files

6. Pydantic or query limits bound every string and number.
7. Uploads are size limited, type checked, streamed to a temporary file and
   deleted. No request takes a server path from the browser.
8. No endpoint returns raw copyrighted records outside the site scope.
9. Error messages do not include secrets, SQL text or stack traces.

## Secrets and dependencies

10. No credential, token or workbook is added to the repository.
11. `python scripts/check_secrets.py` and `python scripts/check_agent_skills.py`
    pass.
12. `pip-audit --local` and `npm audit --audit-level=high` findings are fixed or
    recorded with a reason.

## Boundaries

- The application never writes to a PLC, DCS or SIS.
- No automatic acknowledgement, suppression or priority change.
- No model output is presented as a confirmed plant condition.
- Do not bypass CI, branch protection or the approval steps in `AGENTS.md`.
