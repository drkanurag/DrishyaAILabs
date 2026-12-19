# Drishya Plant Intelligence

**Powered by Drishya AI Labs**

When a small industrial operations team faces an alarm burst, counting raw rows can hide a recurring equipment fault. **Drishya Plant Intelligence** groups alarm activations by canonical identity (`site_id`, `asset_id`, `console_id`, `tag_name`, `alarm_type`), links acknowledgements to exact activation instances, separates historical workbook observations from operational alarms, and keeps evidence attached to the shift workflow.

> **Safety & Governance Boundary:** Acknowledgements, incidents, rationalization proposals, and AI investigations stay strictly inside the application. **There is no autonomous plant-control or write path.** Operational ML forecasting remains **disabled** until independently validated on prospective data meeting documented recall (≥90%) and specificity (≥70%) gates.

**Current Branch Status (`feat/pr10-e2e-upgrade`):** Development and explicitly labelled simulation build. No external plant is connected. See [`docs/V5_2_IMPLEMENTATION_TRACKER.md`](docs/V5_2_IMPLEMENTATION_TRACKER.md) and [`docs/IMPLEMENTATION_REPORT.md`](docs/IMPLEMENTATION_REPORT.md) for verified evidence and remaining limitations.

---

## Table of Contents

- [Core Capabilities & Workspaces](#core-capabilities--workspaces)
- [Architecture](#architecture)
- [Tech Stack](#tech-stack)
- [Repository Layout](#repository-layout)
- [How to Run the Project](#how-to-run-the-project)
  - [Option 1: Docker Compose (Recommended)](#option-1-docker-compose-recommended)
  - [Option 2: Isolated Simulation Walkthrough](#option-2-isolated-simulation-walkthrough)
  - [Option 3: Local Python & Node.js Development](#option-3-local-python--nodejs-development)
  - [Option 4: Importing the Authorized SAGD Workbook](#option-4-importing-the-authorized-sagd-workbook)
  - [Environment Variables](#environment-variables)
  - [Stopping & Rotating Credentials](#stopping--rotating-credentials)
- [Backend API Modules](#backend-api-modules)
- [Data Quality, Security & Alarm Contract](#data-quality-security--alarm-contract)
- [Historical SAGD Analytics & ML Status](#historical-sagd-analytics--ml-status)
- [Testing & Verification](#testing--verification)
- [Documentation Index](#documentation-index)

---

## Core Capabilities & Workspaces

| Section | Workspace Routes | Purpose |
| --- | --- | --- |
| **Operations** | `/` (Overview), `/alarms`, `/floods`, `/bad-actors`, `/notifications` | Scoped, abort-safe overview with independent `overview` and `bad-actors` panels, separate `active` / `critical` / `unacknowledged` KPIs, exact `event_id` activation links, ISA-18.2 console floods, recurring bad actors, and muted-category notifications. |
| **Historical Case Analysis** | `/historical`, `/case-study`, `/data-health` | Immutable, revisioned SAGD workbook observations kept separate from live alarms. Coverage-bounded range presets, independent analytics panels, stable paginated event explorer with CSV export, quality/provenance report, and asynchronous leased XLSX import jobs. |
| **Investigations** | `/incidents`, `/replay`, `/copilot`, `/asset-graph`, `/twin`, `/digital-twin`, `/rationalization` | Incident tracking, ordered event replay, evidence-cited AI Copilot (abstains when evidence is weak; optional external HTTPS provider), registered asset topology views (not a physics simulator), and peer-reviewed priority rationalization. |
| **Reporting & ML Research** | `/handover`, `/reports`, `/predictions`, `/models` | Shift handover recovery workflow, rolling shift reports, observed repetition metrics, experimental Markov transition analysis, and transparent model card / evaluation status. |
| **Administration** | `/settings`, `/login` | Session sign-in, password changes, site switching, role-based diagnostics, immutable audit history, and access administration. |

---

## Architecture

```mermaid
flowchart TD
  UI["Next.js 15 & React 19 UI"] --> API["FastAPI Backend (session, CSRF, site auth)"]
  CLIENT["Authorized JSON / CSV client"] --> API
  XLSX["Authorized SAGD XLSX workbook"] --> JOB["Site-scoped leased import job"]
  JOB --> REV["Immutable historical dataset revision"]
  REV --> HIST["Historical analytics (bisect_left floods, SQL aggregates)"]
  HIST --> UI
  API --> VAL["Pydantic validation & deduplication"]
  VAL --> PG[("PostgreSQL 16 (FORCE RLS + audit trigger)")]
  VAL --> QUAR["Quarantined invalid events"]
  PG --> OPS["Window analytics & activation lifecycle"]
  OPS --> UI
  PG --> SSE["Authenticated SSE stream (/api/v1/events/stream)"]
  SSE --> UI
  API --> REDIS[("Redis 7 (rate limits & worker heartbeat)")]
  WORKER["Background worker (reports, outbox, import jobs)"] --> PG
  WORKER --> REDIS
```

- **Strict Database Separation:** A one-shot `migrate` service runs Alembic migrations using the owner role (`MIGRATION_DATABASE_URL`, `drishya`). The `backend` API runs exclusively with the restricted `NOSUPERUSER`, `NOBYPASSRLS` role (`DATABASE_URL`, `drishya_app`).
- **Two Data Worlds:** Operational alarms store timezone-aware UTC timestamps and full lifecycle state (`ACTIVE` → `ACKNOWLEDGED` → `CLEARED`). Historical SAGD workbook observations remain timezone-naive and immutable inside `dataset_revisions` until the source timezone is confirmed.
- **Resilient Frontend:** Pages consume reactive session state (`useSession()` in `SessionGate.tsx`) and fetch panels independently via `useScopedResource` (`AbortController`, scope-keyed state, same-scope stale retention with Retry, no global error banner on deliberate cancellation).

---

## Tech Stack

- **Backend:** Python 3.12+, FastAPI, SQLAlchemy Core, Alembic, Pydantic, Pandas, NumPy, scikit-learn, `psycopg` (PostgreSQL), `redis`
- **Database & Cache:** PostgreSQL 16 (`postgres:16-alpine`) with Row-Level Security (RLS) for deployment; SQLite supported for local unit/dev runs; Redis 7 (`redis:7-alpine`)
- **Frontend:** Next.js 15.5, React 19, TypeScript 5.7, Tailwind CSS 4, Recharts, `@xyflow/react`, `motion`, `lucide-react`
- **Testing & CI:** `pytest`, Vitest, React Testing Library, Playwright (Chromium), Ruff, Bandit, `detect-secrets`, `openapi-typescript`, GitHub Actions

---

## Repository Layout

```text
DrishyaAILabs/
├── alembic/                 # Schema migrations (0001 frozen v1 -> head)
├── backend/
│   ├── api/routes/          # 12 FastAPI route modules (/api/v1/*)
│   ├── app/                 # FastAPI app entrypoint & config
│   ├── core/                # Database engine, RLS context, models, security
│   ├── schemas/             # Pydantic request/response contracts
│   ├── services/            # Lifecycle, analytics, historical, imports, notifications, copilot
│   ├── bootstrap.py         # First-admin & site bootstrap CLI
│   └── worker.py            # Background handover, outbox & import job worker
├── database/                # Frozen v1 schema metadata & legacy SQL/seeds
├── docker/                  # Backend & frontend Dockerfiles + runtime deps
├── docs/                    # Architecture, API, security, ML card, trackers
├── frontend/
│   ├── e2e/                 # Playwright end-to-end journey
│   ├── openapi.json         # Exported FastAPI OpenAPI schema
│   └── src/
│       ├── app/             # Next.js App Router pages (20 feature routes)
│       ├── components/      # AppShell, SessionGate, UI primitives
│       ├── lib/             # useScopedResource and helpers
│       ├── services/        # Typed API client & abort handling
│       └── types/           # Generated OpenAPI TypeScript definitions
├── scripts/                 # OpenAPI export & verification utilities
├── src/                     # Offline SAGD workbook parsing & ML research pipeline
├── tests/                   # Unit, integration, PostgreSQL 16 & RLS checks
├── docker-compose.yml       # Full stack (postgres, redis, migrate, backend, frontend)
└── .env.example             # Environment variable template
```

---

## How to Run the Project

### Prerequisites

- **Docker & Docker Compose v2** (recommended)
- Optional for local development / tests: **Python 3.12+** and **Node.js 24+** (`npm`)

### Option 1: Docker Compose (Recommended)

Use an empty project volume for a fresh installation. For an existing database, follow the upgrade checklist in [`docs/DATABASE.md`](docs/DATABASE.md) first.

1. **Create `.env` from the template** and generate independent URL-safe secrets:

   ```bash
   cp .env.example .env
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

   Set these required values in `.env` (keep `.env` private and out of Git):
   - `POSTGRES_PASSWORD` — PostgreSQL owner password (`drishya`, used by `migrate`)
   - `DRISHYA_APP_DB_PASSWORD` — restricted runtime role password (`drishya_app`, used by `backend`)
   - `AUTH_SECRET` — session signing secret

2. **Validate and start the stack:**

   ```bash
   docker compose config --quiet
   docker compose up -d --build --wait
   ```

   The one-shot `migrate` service runs Alembic migrations and provisions `drishya_app`, then `backend` and `frontend` start once health checks pass.

3. **Bootstrap the first administrator and site (once):**

   ```bash
   docker compose exec backend python -m backend.bootstrap
   ```

   Follow the interactive prompts to choose a username, plant code, plant name, and passphrase.

4. **Open the app:**
   - Web workspace: `http://127.0.0.1:3000` (or the port configured in `DRISHYA_PORT`)
   - A fresh site contains no events until you ingest alarms or import an authorized workbook.

### Option 2: Isolated Simulation Walkthrough

To explore the platform with labelled synthetic simulation data and demo accounts (`admin`, `engineer`, `operator`), use a **separate Compose project and fresh volume** — never reuse a simulation volume for operational records:

```bash
export DRISHYA_ENV=SIMULATION
export DRISHYA_SEED_DEMO=1
export DRISHYA_PORT=3100
export DRISHYA_CORS_ORIGINS=http://127.0.0.1:3100
export POSTGRES_PASSWORD=$(python -c "import secrets; print(secrets.token_hex(32))")
export DRISHYA_APP_DB_PASSWORD=$(python -c "import secrets; print(secrets.token_hex(32))")
export AUTH_SECRET=$(python -c "import secrets; print(secrets.token_hex(32))")
export DRISHYA_DEMO_PASSWORD=$(python -c "import secrets; print(secrets.token_hex(32))")

docker compose -p drishya-sim up -d --build --wait
```

On Windows PowerShell:

```powershell
$env:DRISHYA_ENV = "SIMULATION"
$env:DRISHYA_SEED_DEMO = "1"
$env:DRISHYA_PORT = "3100"
$env:DRISHYA_CORS_ORIGINS = "http://127.0.0.1:3100"
$env:POSTGRES_PASSWORD = python -c "import secrets; print(secrets.token_hex(32))"
$env:DRISHYA_APP_DB_PASSWORD = python -c "import secrets; print(secrets.token_hex(32))"
$env:AUTH_SECRET = python -c "import secrets; print(secrets.token_hex(32))"
$env:DRISHYA_DEMO_PASSWORD = python -c "import secrets; print(secrets.token_hex(32))"

docker compose -p drishya-sim up -d --build --wait
```

Open `http://127.0.0.1:3100` and sign in as `admin`, `engineer`, or `operator` using your generated `DRISHYA_DEMO_PASSWORD`. Tear down cleanly when finished:

```bash
docker compose -p drishya-sim down -v
```

### Option 3: Local Python & Node.js Development

See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) for full details. Quick start:

```bash
# Backend (from repository root)
pip install -r requirements.txt pytest
export DRISHYA_ENV=DEVELOPMENT
export AUTH_SECRET=$(python -c "import secrets; print(secrets.token_urlsafe(32))")
export DATABASE_URL=sqlite:///./drishya_dev.db
export DRISHYA_CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
uvicorn backend.app.main:app --reload --port 8000

# Frontend (in a second terminal)
cd frontend
npm ci
INTERNAL_API_URL=http://127.0.0.1:8000 npm run dev
```

### Option 4: Importing the Authorized SAGD Workbook

Keep the authorized workbook outside Git, CI artifacts, and external services. Point `DRISHYA_SAGD_DATASET_PATH` to your local workbook copy when running import tests, or upload it as an authorized **administrator** (`write:all` permission required) on the **Data Health** (`/data-health`) page:

1. Choose **Dry run** first to validate rows, rejected entries, and repeated fields without creating a revision.
2. Run **Apply** to enqueue a site-scoped, leased import job. Revision publication and `COMPLETED` job status commit **atomically** behind the active claim fence — a lost lease or crash rolls back cleanly without leaving an orphaned published revision.

After a completed Apply, the active revision is stored in the configured site database and is available to that site without another upload. Keep the database and its backups across restarts; a temporary database or `docker compose down -v` discards stored data. Use Data Health again to import a different revision, and review replacement options before changing the active dataset.

### Environment Variables

| Variable | Required | Default / Example | Purpose |
| --- | --- | --- | --- |
| `DRISHYA_ENV` | Yes | `DEVELOPMENT` / `SIMULATION` | Runtime environment mode. |
| `POSTGRES_PASSWORD` | Yes (Compose) | — | Password for `drishya` migration/owner role. |
| `DRISHYA_APP_DB_USER` | No | `drishya_app` | Restricted `NOBYPASSRLS` runtime role name. |
| `DRISHYA_APP_DB_PASSWORD` | Yes (Compose) | — | Password for restricted runtime role. |
| `AUTH_SECRET` | Yes | — | Session/token signing secret. |
| `DRISHYA_CORS_ORIGINS` | Yes | `http://localhost:3000,http://127.0.0.1:3000` | Explicit allowed CORS origins. |
| `DRISHYA_PORT` | No | `3000` | Host port mapped to the frontend container. |
| `DRISHYA_SEED_DEMO` | No | `0` | Set to `1` only for isolated simulation walkthroughs. |
| `DRISHYA_DEMO_PASSWORD` | Simulation only | — | Password for seeded simulation accounts. |
| `DRISHYA_WORKER_SITES` | No | *(all sites)* | Optional comma-separated site IDs for worker scoping. |
| `DRISHYA_NOTIFICATION_WEBHOOK_URL` | No | — | Optional HTTPS endpoint for external notification dispatch. |
| `DRISHYA_RAG_URL` / `DRISHYA_RAG_KEY` | No | — | Optional approved HTTPS LLM endpoint for Copilot. |
| `DRISHYA_EMBED_URL` / `DRISHYA_EMBED_KEY` | No | — | Optional approved embedding endpoint. |
| `DRISHYA_SAGD_DATASET_PATH` | Optional (tests) | — | Local path to the authorized SAGD XLSX workbook. |

### Stopping & Rotating Credentials

- Stop while keeping PostgreSQL & Redis volumes: `docker compose down`
- Rotate passwords/secrets: update `.env` and recreate services with `docker compose up -d --force-recreate migrate backend`

---

## Backend API Modules

All routes live under `/api/v1` (see [`docs/API.md`](docs/API.md) and [`frontend/openapi.json`](frontend/openapi.json)):

| Module (`backend/api/routes/`) | Responsibility |
| --- | --- |
| `auth.py` | CSRF, login, logout, session profile (`/auth/me`), site switching |
| `alarms.py` | Alarm list, exact activation details, acknowledge, operator queue, overview, floods, chattering, bad actors |
| `events.py` | Event ingestion, quarantine, cursor-paginated event explorer, authenticated SSE stream |
| `assets.py` | Assets, relationships, graph and registered twin topology |
| `incidents.py` | Incident lifecycle CRUD and linkage to alarm activations |
| `investigations.py` | Evidence-cited Copilot queries and investigation history |
| `datasets.py` | Dataset status, revision history, async XLSX import upload and job polling |
| `historical.py` | Historical overview, timeline, tags, floods, chattering proxies, Markov matrix, paginated events, CSV export |
| `predictions.py` | Repetition evidence, model registry, drift status, gated forecasting endpoints |
| `reports.py` | Rolling shift reports and handover workflows |
| `feedback.py` | Operator feedback on alerts, Copilot answers, and bad actors |
| `workspace.py` | Notifications, preferences, flood policies, documents, search, rationalization, audit logs, worker status |

---

## Data Quality, Security & Alarm Contract

- **Unified Priority & `as_of` Contract:** `normalize_priority()` and `_NORM_PRIORITY_SQL` normalize whitespace/case once and preserve blank/unmapped values as explicit `UNKNOWN` (never silently `MEDIUM`). Overview, operator queue, and handover share the same site-scoped predicate (`activated_at <= as_of AND (cleared_at IS NULL OR cleared_at > as_of)`). Active, critical, and unacknowledged are tracked as separate non-exclusive counts; acknowledged-but-uncleared alarms remain active.
- **Collision-Safe Lifecycle Identity:** `canonical_alarm_id()` encodes `[site_id, asset_id, console_id, tag_name, alarm_type]` as a JSON tuple, avoiding delimiter and `NULL`-vs-empty-string collisions.
- **PostgreSQL Isolation:** Enforced with `FORCE ROW LEVEL SECURITY` on site-scoped tables and the restricted `drishya_app` runtime role (`NOBYPASSRLS`). See [`docs/SECURITY.md`](docs/SECURITY.md) for the exact table-by-table coverage matrix (including global tables such as `sites`, `users`, `roles`, `memberships`, and `alembic_version`).
- **Immutable Audit Trail:** `audit_logs` is append-only via database triggers (`immutable_audit`).
- **Worker Queue Accuracy:** `backend/worker.py` excludes `DEAD_LETTER` rows from `oldest_pending_work_utc`, exposes `queue_depth`, `oldest_due_age_seconds`, and `stats_available` (distinguishing unreadable/no-data from `0`), and supports cross-process heartbeat reads via Redis.

---

## Historical SAGD Analytics & ML Status

- **Explicit Rule Separation:** The case-study repetition rule is ≥3 recorded occurrences in a closed **60-second** window (plant-wide where console IDs are absent). The operational recurrence indicator uses a configurable **30-minute** window. Neither workbook proxy is presented as confirmed lifecycle chattering.
- **Flood Attribution Performance:** `historical_analytics.floods()` uses ordered `bisect_left` range slicing instead of rescanning all rows per episode. Measured on the authorized full SAGD workbook (`85,397` rows, `701` unique tags, `1,149` clipped flood episodes): **14,795.65 ms brute-force → 3.55 ms median `bisect_left` (4,164.0× speedup, exact parity)**.
- **Forecasting Gate:** Operational next-alarm / chattering forecasts stay **disabled** until validated on independent prospective data meeting recall ≥90% and specificity ≥70%. See [`docs/ML_MODEL_CARD.md`](docs/ML_MODEL_CARD.md) and [`docs/HISTORICAL_DATA.md`](docs/HISTORICAL_DATA.md).

---

## Testing & Verification

### Backend & PostgreSQL 16 Suite

```bash
# Run unit & integration tests (strict on SQLite datetime deprecation warnings)
DRISHYA_TEST_POSTGRES_URL="postgresql://<user>:<password>@127.0.0.1:55432/<database>" \
DRISHYA_SAGD_DATASET_PATH="/path/to/authorized-sagd-workbook.xlsx" \
python -W "error:The default datetime adapter is deprecated:DeprecationWarning" \
  -m pytest -q --tb=short

# Focused P0/P1 regression & PG16 lifecycle tests
python -m pytest -v \
  tests/unit/test_overview_serialization.py \
  tests/integration/test_release_p0_p1_regressions.py \
  tests/integration/test_alarm_lifecycle_postgres.py

# Lint & dependency sanity
ruff check backend src scripts tests
pip check
```

### OpenAPI & Frontend Checks

```bash
# Regenerate OpenAPI schema and TypeScript client types
python scripts/export_openapi.py
cd frontend
npm ci
npm run api:types

# Audit, lint, typecheck, unit tests, and production build
npm audit --audit-level=high
npm run lint
npm run typecheck
npm test -- --run
npm run build
```

### Deployment RLS & Playwright E2E

```bash
# Verify restricted runtime role and strict RLS inside a running Compose stack
docker compose -p drishya-rls-ci-test exec -T backend python - < tests/check_deployment_rls.py

# Run Playwright E2E without overwriting committed frontend/screens/
cd frontend
DRISHYA_PORT=3100 \
DRISHYA_E2E_SCREEN_DIR="/tmp/drishya-e2e-screens" \
DRISHYA_DEMO_PASSWORD="<simulation-password>" \
npm run e2e
```

---

## Documentation Index

- **Architecture & Design:** [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) · [`docs/system-design.md`](docs/system-design.md) · [`docs/ENGINEERING_REFERENCES.md`](docs/ENGINEERING_REFERENCES.md)
- **Database & API:** [`docs/DATABASE.md`](docs/DATABASE.md) · [`docs/API.md`](docs/API.md) · [`docs/DATA_DICTIONARY.md`](docs/DATA_DICTIONARY.md)
- **Security & Deployment:** [`docs/SECURITY.md`](docs/SECURITY.md) · [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md)
- **Historical Data & ML:** [`docs/HISTORICAL_DATA.md`](docs/HISTORICAL_DATA.md) · [`docs/ML_MODEL_CARD.md`](docs/ML_MODEL_CARD.md) · [`docs/SAGD_RETRAINING_REPORT.md`](docs/SAGD_RETRAINING_REPORT.md)
- **Testing & Progress Trackers:** [`docs/TESTING.md`](docs/TESTING.md) · [`docs/IMPLEMENTATION_REPORT.md`](docs/IMPLEMENTATION_REPORT.md) · [`docs/V5_2_IMPLEMENTATION_TRACKER.md`](docs/V5_2_IMPLEMENTATION_TRACKER.md) · [`docs/PRODUCT_ROADMAP.md`](docs/PRODUCT_ROADMAP.md) · [`docs/CHANGELOG.md`](docs/CHANGELOG.md)
