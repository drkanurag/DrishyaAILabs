# Deployment and recovery

## Local development

Use Python 3.12 and Node.js 24 to match CI. From the repository root, create a virtual environment with `python -m venv .venv`. Activate it using `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` on Linux. Set environment variables in the shell before startup. The Compose file reads `.env`. Direct Python startup reads process variables.

```sh
python -m pip install -r requirements.txt
python -m backend.bootstrap
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, run `cd frontend`, `npm ci` and `npm run dev`. Use [the frontend](http://127.0.0.1:3000) for browser sessions. Next rewrites the same-origin `/api` and `/health` paths to the backend. The build-time `INTERNAL_API_URL` defaults to the local API and is used only by the Next.js server-side proxy; browser code does not receive a Docker service address.

## Configuration

| Variable | Meaning |
| --- | --- |
| DRISHYA_ENV | DEVELOPMENT by default for direct startup. TEST, SIMULATION and PRODUCTION are also recognized. Set explicitly in Compose. |
| POSTGRES_PASSWORD | Compose requires a URL-safe value for the database user. Changing this variable alone cannot rotate an existing volume's password. |
| DATABASE_URL | Direct startup uses database/drishya_local.db by default. Compose constructs the PostgreSQL URL internally. |
| REDIS_URL | Optional in development. Compose points to private Redis. Production requires it. |
| AUTH_SECRET | Generate a private random value per environment. A process-local random development fallback invalidates sessions on restart. |
| DRISHYA_CORS_ORIGINS | Comma-separated origins with scheme and port, no paths or trailing slash. Production requires HTTPS. |
| DRISHYA_TOKEN_TTL_SECONDS | 1200 by default, maximum 3600. |
| DRISHYA_MAX_REQUEST_BYTES / DRISHYA_RATE_LIMIT_PER_MIN | 2097152 and 240 by default. Size for the shared proxy address when applicable. |
| DRISHYA_SEED_DEMO / DRISHYA_DEMO_PASSWORD | Seeding requires 1, SIMULATION and an explicit password. Leave disabled elsewhere. |
| DRISHYA_RAG_URL / DRISHYA_RAG_KEY | Optional HTTPS evidence selector and bearer credential. Review outbound data before enabling. |
| DRISHYA_EMBED_URL / DRISHYA_EMBED_KEY | Optional HTTPS reranker. The JSON input array holds the question followed by retrieved excerpts. The response must include an embeddings array in the same order. Failure retains lexical ranking. |
| DRISHYA_PORT | Host loopback port for Compose. Defaults to 3000. Include the actual origin in DRISHYA_CORS_ORIGINS. |
| RISK_* | Integer weights described in the [dictionary](DATA_DICTIONARY.md). |

For variables absent from the Compose environment block, pass them explicitly to the backend via a private override. Never commit secrets. The [quick start](../README.md#run-the-application) runs four services with only the web port bound to loopback.

## Diagnose a failure

- **Unhealthy startup**. Inspect `docker compose ps` and `docker compose logs --tail 80 backend` locally. Verify the database password and migration permissions. Readiness checks the application table and configured Redis.
- **Sign-in or CSRF error**. Check the exact browser origin, refresh for a new challenge and use one hostname throughout. After five failed logins wait five minutes or request an administrator reset.
- **No rows**. Check membership, selected site, UTC range, ingestion responses and simulation settings. Previously seeded timestamps age out of the window.
- **Stream reconnects**. Disable reverse-proxy buffering, retain Last-Event-ID and allow long-lived responses. Check session expiry and rate limits.
- **Upgrade error**. Stop writers. Restore the verified snapshot into an isolated database and reconcile as described in [Database](DATABASE.md). Do not delete the volume.

## Operational release gates

The included Compose stack is for review. Before any production use, terminate TLS, separate database migration and runtime privileges, isolate Redis, configure backups and test a restore. Rotate migrated credentials, review memberships, establish telemetry retention and test realistic concurrency. Rehearse migration on a copy first. Keep demo volumes separate. No industrial bridge is commissioned by this deployment.
