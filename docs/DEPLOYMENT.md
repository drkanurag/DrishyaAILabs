# Deployment, Configuration & Recovery

## Local Development

Use Python 3.12+ and Node.js 24+. From the repository root:

```bash
python -m venv .venv
# PowerShell: .\.venv\Scripts\Activate.ps1  |  Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements-runtime.txt
python -m backend.bootstrap
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal:

```bash
cd frontend
npm ci
INTERNAL_API_URL=http://127.0.0.1:8000 npm run dev
```

Open `http://127.0.0.1:3000`. Next.js proxies `/api` and `/health` server-side to `INTERNAL_API_URL` so browser code never receives internal service addresses or secrets.

## Environment Variables

| Variable | Default / Required | Purpose |
|---|---|---|
| `DRISHYA_ENV` | `DEVELOPMENT` | `DEVELOPMENT`, `TEST`, `SIMULATION`, or `PRODUCTION`. |
| `DATABASE_URL` | SQLite local path | PostgreSQL (`postgresql+psycopg://...`) in Compose/production; restricted runtime role (`drishya_app`). |
| `MIGRATION_DATABASE_URL` | Optional | Owner role used exclusively by the one-shot `migrate` service (`alembic upgrade head`). |
| `REDIS_URL` | Optional in dev | Private Redis 7 for rate limiting; required in `PRODUCTION`. |
| `AUTH_SECRET` | Required in prod | Independent URL-safe random signing secret. |
| `DRISHYA_CORS_ORIGINS` | Loopback in dev | Explicit comma-separated origins (HTTPS required in `PRODUCTION`). |
| `DRISHYA_TOKEN_TTL_SECONDS` | `1200` | Session TTL (max `3600`). |
| `DRISHYA_AI_ENABLED` | `false` | Enables backend Gemini calls when `true`. Keep `false` until approved. |
| `DRISHYA_AI_EXTERNAL_EVIDENCE_ALLOWED` | `false` | Explicit consent gate before sending minimized summaries/aggregates to Google Gemini. |
| `GEMINI_API_KEY` | Blank placeholder | **Backend-only secret.** Never set as `NEXT_PUBLIC_`, never commit, never log. Rotate any previously exposed key before deployment. |
| `GEMINI_MODEL` | `gemini-helium` | Supported Gemini Flash-class model used by `google-genai` Interactions API (`store=False`). |
| `DRISHYA_AI_TIMEOUT_SECONDS` | `20` | Provider request timeout. |
| `DRISHYA_AI_RATE_LIMIT_PER_MIN` | `12` | Per-user/site AI rate limit. |
| `DRISHYA_AI_MAX_OUTPUT_TOKENS` | `1024` | Bounded output token budget. |

> Obsolete generic RAG/embedding variables (`DRISHYA_RAG_URL`, `DRISHYA_RAG_KEY`, `DRISHYA_EMBED_URL`, `DRISHYA_EMBED_KEY`) have been removed from `.env.example` and `docker-compose.yml`.

## Enabling Drishya AI Assistant (Gemini) Safely

1. Generate a **fresh** Gemini API key in Google AI Studio / Cloud Console and store it ONLY in your backend host's secret manager (`GEMINI_API_KEY`).
2. Confirm institutional/data-owner approval before setting `DRISHYA_AI_EXTERNAL_EVIDENCE_ALLOWED=true`.
3. Never upload the licensed `IM009B-XLS-ENG.xlsx` workbook or `IM007B` case PDF to Gemini.
4. Set `DRISHYA_AI_ENABLED=true` and `GEMINI_MODEL=gemini-helium` (or newer verified Flash-class ID) on the **backend container only**.
5. Verify `GET /api/v1/investigations/status` reports `provider_mode: "GEMINI"`. If disabled or unavailable, all dashboards and local evidence answers continue working automatically.

## Troubleshooting

- **Backend startup / migration failure:** Check `docker compose logs --tail 80 migrate backend`, `POSTGRES_PASSWORD`, and `DRISHYA_APP_DB_PASSWORD`.
- **Empty dashboards:** Import the authorized workbook as an admin via **Data Management** (`/data-health`).
- **AI shows `Local Evidence Only`:** Expected when `DRISHYA_AI_ENABLED=false`, `DRISHYA_AI_EXTERNAL_EVIDENCE_ALLOWED=false`, or `GEMINI_API_KEY` is unset.
- **CSRF or sign-in failure:** Use a single consistent hostname (`127.0.0.1` vs `localhost`) matching `DRISHYA_CORS_ORIGINS`.

## Production Release Gates

Before any production use: terminate TLS, run separate migration and runtime DB roles, isolate Redis, enable backups and test restore, rotate all credentials, run PostgreSQL 16 + RLS CI checks, and complete pilot data-readiness requirements in [`docs/LIMITATIONS.md`](LIMITATIONS.md).
