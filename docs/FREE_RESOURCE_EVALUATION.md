# Free resource evaluation

Source: https://github.com/ripienaar/free-for-dev at
`c2c5233545599ffdfd98840bc1c126c76a4804b3`.

This document is an evaluation, not a commitment. No external service is
activated. Pricing and quotas change, so each candidate needs a fresh check
before use. The platform does not claim guaranteed zero-cost operation.

## Current position

Drishya already runs on local components: FastAPI, Next.js, PostgreSQL 16,
Redis 7 and Docker Compose. The default configuration keeps external providers
disabled. Free tiers are optional and must not become hidden dependencies.

## Candidates

| Need | Candidate | Decision | Reason |
| --- | --- | --- | --- |
| Code quality | SonarQube Cloud | Deferred | Uploads private source. Needs owner authorization. |
| Security | Semgrep | Consider | Can gate CI locally or in the hosted workflow after review. |
| Coverage | Codecov | Deferred | Uploads coverage and repository metadata externally. |
| Monitoring | Grafana Cloud | Deferred | Useful, but adds an external dependency and credentials. |
| Error tracking | Sentry / GlitchTip | Deferred | No current error-tracking need in simulation. |
| Uptime | Better Stack / UptimeRobot | Not applicable | No public production deployment. |
| PostgreSQL | Neon / Supabase | Rejected for now | Local PostgreSQL already meets the requirement. |
| Redis | Upstash | Rejected for now | Local Redis already meets the requirement. |
| AI | OpenRouter / Google AI Studio | Disabled | Copilot uses local retrieval by default. Requires authorization. |
| Vector search | Qdrant | Deferred | Lexical retrieval is adequate for the current corpus. |
| ML research | Kaggle / Google Colab | Optional | For research only. Private industrial data must not be uploaded. |
| Hosting | Vercel / Render / Cloudflare / Cloud Run | Deferred | No deployment requested. Needs owner approval. |
| Storage | Cloudflare R2 | Deferred | Local artifacts and backups are adequate for simulation. |
| Authentication | Auth0 / Clerk | Rejected for now | Existing signed-cookie authentication and site authorization work. |
| Email | Resend / Brevo | Disabled | No outbound email in simulation. |

## Adopted

- Local Docker Compose stack (PostgreSQL 16, Redis 7, backend, frontend).
- Local coverage (`pytest-cov`), local lint and type checks.
- Local semantic-free retrieval for the copilot.

## Rules

- Do not activate a paid resource without owner approval.
- Keep secrets out of source, logs and task descriptions.
- Never upload private industrial data to an external research service.
- Prefer a local implementation when it is adequate.
