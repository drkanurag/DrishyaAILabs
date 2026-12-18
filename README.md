# Drishya Plant Intelligence
**Powered by Drishya AI Labs**

When a small operations team receives many alarms, counting rows can hide a recurring equipment problem. Drishya groups activations by tag and console, shows the affected assets, and keeps the evidence with the shift team. Acknowledgements and recommendations stay inside the application. There is no plant write path.

**Status** | Review branch for development and explicitly labelled simulation. No external plant is connected. The chattering classifier failed its evaluation and is disabled. See the [implementation report](docs/IMPLEMENTATION_REPORT.md) for verification and open work.

## Run the application

Use Docker Compose v2 with an empty project volume. For an existing database, first follow the [upgrade checklist](docs/DATABASE.md).

1. Copy `.env.example` to `.env`. Generate independent URL-safe secrets with `python -c "import secrets; print(secrets.token_urlsafe(32))"` and set `POSTGRES_PASSWORD` (migration owner `drishya`), `DRISHYA_APP_DB_PASSWORD` (restricted `NOSUPERUSER NOBYPASSRLS` runtime role `drishya_app`), and `AUTH_SECRET`. Keep `.env` private.
2. Run `docker compose config --quiet` and `docker compose up -d --build --wait`. The one-shot `migrate` service runs Alembic migrations (`MIGRATION_DATABASE_URL`) and provisions `drishya_app`; the `backend` API container runs exclusively with `drishya_app` (`DATABASE_URL`).
3. Run `docker compose exec backend python -m backend.bootstrap` once. Choose a username, plant code, plant name and passphrase. Open [the workspace](http://127.0.0.1:3000) and sign in. An empty site has no events until you ingest them.
4. Stop with `docker compose down`. This retains PostgreSQL data. To rotate credentials, update `DRISHYA_APP_DB_PASSWORD` (or `POSTGRES_PASSWORD` / `AUTH_SECRET`) in `.env` and run `docker compose up -d --force-recreate migrate backend`.

For an isolated walkthrough, **before step 2** choose a separate Compose project and fresh volume, set `DRISHYA_ENV=SIMULATION`, `DRISHYA_SEED_DEMO=1` and generate a third value for `DRISHYA_DEMO_PASSWORD`. Skip bootstrap and sign in as `admin`, `engineer` or `operator` using that simulation password. Never reuse a simulation volume for operational records.

[Local Python and Node setup, variables and troubleshooting](docs/DEPLOYMENT.md)

## Where to start

| Question | Workspace |
| --- | --- |
| Which conditions need attention? | Overview, Alarms, Floods, Bad Actors and Notifications. Filter by plant, time or tag. |
| Which assets might be related? | Asset Graph and Twin show registered relationships. Check events and create an incident from an alarm. |
| What supports the investigation? | Ask Copilot about a specific tag. Verify each source and compare with Incidents and Replay. |
| Would fewer repeated messages change workload? | Run a historical what-if and send a proposal to Rationalization for independent review. |
| What do we tell the next team? | Review the rolling Shift Report and save a Handover for another reviewer. |
| What can the system predict? | Predictions shows observed repetition and experimental next-alarm estimates. Models exposes evaluation and limitations. |
| How do we inspect the original SAGD case? | Historical Analytics, Case Study and Data Health keep workbook observations separate from live alarms. |
| Who has access? | Settings provides password changes, role-specific diagnostics, audit history and site administration. |

## How data moves

```mermaid
flowchart TD
  A["Next.js and React"] --> B["FastAPI session and site checks"]
  C["Authorized JSON or CSV client"] --> B
  W["Authorized XLSX workbook"] --> J["Site-scoped leased import job"]
  J --> H["Immutable historical dataset revision"]
  H --> I["Historical analytics and audit"]
  I --> A
  B --> D["Pydantic validation and deduplication"]
  D --> E["PostgreSQL events, replay and audit"]
  D --> F["Quarantine"]
  E --> G["Window analytics and evidence lookup"]
  G --> A
  E --> H["Server-sent events"]
  H --> A
  B --> I["Redis rate limits"]
```

SQLAlchemy Core and Alembic manage the application schema. SQLite supports local development. Operational timestamps are normalized to UTC; historical workbook timestamps remain timezone-naive until the source timezone is confirmed. Analytics distinguish activations from acknowledgement and clear events. Copilot searches authorized records and returns excerpts. An optional HTTPS provider can select from those records only.

The separate pandas and scikit-learn research pipeline uses chronological features, validation thresholds and holdout comparisons. Its synthetic label comes from a random count. An observed burst means at least **three activations of the same tag in 30 minutes**. These targets are different. [Read the model card](docs/ML_MODEL_CARD.md) before interpreting the results.

## Verification and screenshots

The [verification run](https://github.com/drkanurag/DrishyaAILabs/actions/runs/49108622353) includes [17 running-application screenshots](https://github.com/drkanurag/DrishyaAILabs/actions/runs/49108622353/artifacts/16673229136). Later runs capture the corresponding revision. See [the branch workflow](https://github.com/drkanurag/DrishyaAILabs/actions/workflows/ci.yml?query=branch%3Afeat%2Fdrishya-intelligence-verification).

Run `python -m pytest tests/unit tests/integration tests/test_temporal_features.py` and, inside `frontend`, `npm ci`, `npm test`, `npm run typecheck` and `npm run build`. See [testing](docs/TESTING.md) for lint, data requirements, browser tests, results and measured timings. The deployment job captures the running simulation in the **simulation-screens** archive. [Screenshot index](docs/IMPLEMENTATION_REPORT.md#screenshots).

## Documentation

- [Architecture](docs/ARCHITECTURE.md) and [database migration](docs/DATABASE.md)
- [API and ingestion](docs/API.md) and [field definitions](docs/DATA_DICTIONARY.md)
- [Access controls and remaining risks](docs/SECURITY.md)
- [Deployment](docs/DEPLOYMENT.md) and [model evaluation](docs/ML_MODEL_CARD.md)
- [Historical alarm data](docs/HISTORICAL_DATA.md), asynchronous import workflow, row explorer and validation limits
- [Roadmap](docs/PRODUCT_ROADMAP.md), [change log](docs/CHANGELOG.md) and [changed files](docs/FILES.md)
