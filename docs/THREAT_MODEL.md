# Industrial threat model

Design reference: ISA/IEC 62443. The application is an operations-support tool, not a
control system. It must never write to a PLC, DCS or SIS.

## Zones and conduits

- Plant network (OT): controllers, historians, SCADA. No direct application access.
- Industrial DMZ: approved gateway that exposes read-only data to the application.
- Enterprise / IT: application, database, identity provider.
- Conduits between zones carry only read-only, authenticated, encrypted traffic.

## Controls in place

- Read-only service accounts for source adapters; writes are refused by default.
- Site isolation at the database (row-level security) and in every query.
- Authentication with Argon2, short-lived JWT, CSRF tokens, MFA-ready identity integration.
- Least privilege by role (operator, engineer, admin).
- Central audit log, append-only, tamper-protected trigger on PostgreSQL.
- Secrets via environment variables; `scripts/check_secrets.py` in CI.
- Upload size and type limits, streaming to temporary files, deletion after use.
- Origin checks and rate limiting per actor and source.
- Agent configuration scan (`scripts/check_agent_skills.py`).

## Threats and mitigations

| Threat | Mitigation | Residual risk |
|---|---|---|
| Compromised operator account | MFA, short sessions, site scoping, audit | Shared workstations |
| Compromised engineer account | Separate review permission, independent approval for changes | Privilege misuse |
| Malicious uploaded file | Size and type limits, no server paths from client, scanning | Zero-day parsers |
| Compromised integration | Allowlist, read-only, health checks, audit | Credential theft |
| Data manipulation | RLS, parameterised SQL, audit, validation | Insider with admin rights |
| Unauthorized alarm changes | Approval workflow, version history, no DCS writes | Social engineering |
| Cross-site access | Site isolation in SQL and RLS, tests | Misconfigured membership |
| Supply-chain vulnerability | Pinned dependencies, `pip-audit`, `npm audit` | Unpatched transitive deps |

## Not claimed

This document is a design reference review. It is not a certified ISA/IEC 62443 assessment.
Compliance claims require an independent assessment.
