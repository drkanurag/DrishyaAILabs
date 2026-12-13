# Branch integration report

## Result

`feat/drishya-v4-integration` combines `main` (`90b5c4f`) with
`feat/drishya-intelligence-verification` (`3e8406b`). The merge commit is
`5985492`. The verification branch supplied the coherent, tested application
architecture; compatible main-branch work was retained and reconciled rather
than choosing one side wholesale.

## Conflicted files and resolutions

All 39 paths reported by Git's three-way merge are listed below.

### Backend (18)

- `backend/api/routes/alarms.py`
- `backend/api/routes/assets.py`
- `backend/api/routes/auth.py`
- `backend/api/routes/events.py`
- `backend/api/routes/feedback.py`
- `backend/api/routes/incidents.py`
- `backend/api/routes/investigations.py`
- `backend/api/routes/predictions.py`
- `backend/api/routes/reports.py`
- `backend/app/config.py`
- `backend/app/main.py`
- `backend/core/database.py`
- `backend/core/security.py`
- `backend/schemas/alarm.py`
- `backend/services/analytics.py`
- `backend/services/copilot_service.py`
- `backend/services/ingestion.py`
- `backend/services/prediction_service.py`

The integrated backend keeps the verification branch's SQLAlchemy Core
database, migrations, authenticated site-scoped APIs, cookie sessions,
authorization, ingestion, analytics, and prediction contracts. Main-only
behavior was retained where it remained compatible, including analytics and
evaluation compatibility fixes. Duplicate `sites` and `notifications` route
modules were removed because the selected `workspace` routes already provide
those endpoints.

The branches had incompatible persistence approaches (main's ORM-oriented
schema and SQLite-capable startup versus the verification branch's Core schema
and PostgreSQL deployment), as well as differing analytics field shapes. The
Core/PostgreSQL implementation was selected; both historical migration heads
are joined explicitly. The verified analytics response shape is now enforced
by Pydantic and used to generate frontend types from OpenAPI rather than
maintaining a second handwritten contract.

### Frontend (13)

- `frontend/src/app/bad-actors/page.tsx`
- `frontend/src/app/copilot/page.tsx`
- `frontend/src/app/floods/page.tsx`
- `frontend/src/app/handover/page.tsx`
- `frontend/src/app/layout.tsx`
- `frontend/src/app/notifications/page.tsx`
- `frontend/src/app/predictions/page.tsx`
- `frontend/src/app/rationalization/page.tsx`
- `frontend/src/app/replay/page.tsx`
- `frontend/src/app/reports/page.tsx`
- `frontend/src/components/layout/AppShell.tsx`
- `frontend/src/services/api.ts`
- `frontend/src/types/plant.ts`

The UI uses the verified workspace/session flow and its matching API
contracts. Obsolete `AuthSiteContext` and `StateComponents` were removed.
Main's stale login and digital-twin implementations were replaced by route
aliases to the selected login and asset-graph experiences; their API calls
were not compatible with the selected backend.

### Model and test integration (8)

- `models/registry/registry.json`
- `reports/model_evaluation/chattering_comparison_report.json`
- `requirements.txt`
- `src/evaluation/model_comparison.py`
- `src/evaluation/temporal_evaluation.py`
- `src/features/chattering_features.py`
- `src/models/train_v2.py`
- `tests/integration/test_backend_api_and_e2e.py`

The verification branch's registered model artifacts and evaluation
assumptions were preserved. Compatibility fixes keep the existing main-branch
evaluation callers working without changing the model's documented
limitations.

## Database and migration implications

The repository now has one authoritative Alembic history under `alembic/`.
Revision `0003_merge_histories` joins main's `0001_initial` history with the
verification history through `0002_site_controls`. The migration compatibility
test upgrades databases starting at either prior history, verifies existing
site data, and reaches the single merged head. Role seeding handles both
historical table layouts.

This verifies the migration paths against isolated SQLite databases; it is not
a backup, rollback, or production-data migration rehearsal. Do not apply these
migrations to a live database without a separately verified backup and
deployment plan.

## API contract and checks

Analytics and event-list routes now validate responses with Pydantic models.
`frontend/openapi.json` is exported deterministically from the FastAPI app,
and `openapi-typescript` generates the frontend contract. CI checks both
generated files for drift.

Local verification on the integration branch:

- Backend, migration, and ML tests: **37 passed**.
- Frontend typecheck and ESLint: **passed**.
- Frontend tests: **7 passed**.
- Frontend production build: **passed**.
- Ruff formatting and selected lint checks: **passed**.
- `docker compose config --quiet`: **passed** with disposable simulation
  configuration.
- Isolated Docker deployment: **passed**. PostgreSQL, Redis, backend, and
  frontend became healthy; the same-origin API proxy returned the expected
  unauthenticated response; an authenticated event was stored in PostgreSQL
  and remained after restarting PostgreSQL and the backend; Redis returned
  `PONG`. The disposable stack and its newly created volumes were then removed.
- Hosted GitHub Actions run [49116593542](https://github.com/drkanurag/DrishyaAILabs/actions/runs/49116593542):
  **all three jobs passed** (backend/ML, frontend, and deployment, including
  PostgreSQL upgrade rehearsal, browser workflows, and SSE replay).

The deployment used synthetic demo data and fresh disposable volumes; it is
not a production-data migration or backup/restore rehearsal, and migration
rollback has not been tested. The first push check flagged the tracked
TypeScript build cache as a secret-scan candidate; that generated file is now
untracked and ignored. Pull-request checks must also pass before merge.

## Preserved limitations and remaining work

The merge does not enable industrial write control or promote experimental
models. It does not complete tenant row-level security, separate runtime and
migration database roles, durable background workers, a full generated
contract for every endpoint, or production readiness certification. The
simulation and model limitations documented by the verification branch remain
in effect.
