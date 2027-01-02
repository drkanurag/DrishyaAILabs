# V5.2 corrective implementation tracker

Started 2026-12-13 from `main` at `14c2cce`.

Status words: NOT_STARTED, IN_PROGRESS, IMPLEMENTED, TESTED, VERIFIED, BLOCKED.

"TESTED" means a test ran here. "VERIFIED" means the behaviour was seen on a real
PostgreSQL database or the running Compose stack.

## Phase 1 — Critical deployment recovery

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| P0-001 | Model Drift API HTTP 500 | VERIFIED | Root cause reproduced on PostgreSQL: `operator_feedback.verified_outcome` was `integer`, so `AND verified_outcome` raised `argument of AND must be type boolean`. Migration `0005_feedback_boolean` converts 0/1 values to boolean after validation. Fresh Compose stack now returns HTTP 200 from `/api/v1/models/drift`. |
| P0-002 | Feedback boolean/integer schema conflict | VERIFIED | `prediction_service` reads `verified_outcome IS TRUE`; the feedback insert binds `False` instead of the literal `0`; migration converts existing databases. PostgreSQL column is now `boolean` with default `false`. |
| P0-003 | Model Performance frontend failure isolation | IMPLEMENTED, TESTED | `frontend/src/app/models/page.tsx` loads the registry and monitoring separately with independent loading, error and retry states. Typecheck, lint, 7 frontend tests and `next build` pass. A forced drift failure was not simulated in a browser. |
| P0-004 | Historical lifecycle migration defect | VERIFIED | Revision `0004` applied clearance updates before inserting activation rows, so historical activations stayed open. `0006_alarm_lifecycle_repair` replays events deterministically and repairs the projection. Verified on disposable PostgreSQL: cleared activation closed, newer activation open. |
| P0-005 | Preserve historical acknowledgement | VERIFIED | The repair harvests the earliest valid acknowledgement inside each activation interval from both existing instances and event rows. PostgreSQL check kept `engineer` on the first activation and left the newer one unacknowledged. |
| P0-006 | Prevent duplicate open activation instances | VERIFIED | Partial unique index `uq_alarm_instances_one_open`; ingestion uses `ON CONFLICT ... DO NOTHING`. PostgreSQL query `open_duplicates=0`. |
| P0-007 | Correct delayed clearance handling | VERIFIED | Clearance is guarded by `activated_at <= cleared_at`. PostgreSQL test: a 10:05 clearance that arrived at 10:15 did not close the 10:10 activation. |
| P0-008 | Prevent acknowledgement of newer unrelated activation | VERIFIED | New `alarm_instance_events` membership table; `instance_for_event` resolves only by membership. Regression tests cover the repeat-event case. |
| P0-009 | Normalize lifecycle database schema | VERIFIED | `0007_alarm_lifecycle_timestamps` validates every value, converts text timestamps to `TIMESTAMPTZ`, aligns string columns with the ORM lengths, adds the missing indexes, and adds `ck_alarm_instances_clearance_after_activation`. `scripts/verify_v52_schema_parity.sh` shows a fresh install and a legacy text-timestamp upgrade end with an identical schema (`PARITY_OK`). SQLite rewrites timestamps to canonical UTC text and validates them; it has no native timestamp type. |
| P0-010 | Real PostgreSQL lifecycle integration tests | VERIFIED | `tests/integration/test_alarm_lifecycle_postgres.py` runs four tests on PostgreSQL 16: concurrent ACTIVE ingestion creates one open activation, concurrent duplicate acknowledgement has one winner and one audit row, an acknowledgement/clearance race stays consistent, and the schema matches a fresh install. The CI job `lifecycle-postgres` runs them against a PostgreSQL service. The module skips when `DRISHYA_TEST_POSTGRES_URL` is unset. |
| P0-011 | Restore successful deployment CI | IN_PROGRESS | Local Compose stack builds and is healthy; drift and registry endpoints return 200. The GitHub Actions deployment job has not been re-run from this environment. |

## Phase 2 — Lifecycle integrity

| ID | Requirement | Status |
|---|---|---|
| P1-001 | Canonical identity correctness | VERIFIED | Migration `0013_alarm_identity_v2` rekeys lifecycle records as compact JSON tuples; delimiter values and NULL markers remain distinct. PostgreSQL 16 upgrade/downgrade tests and SQLite identity regressions pass; downgrade restores legacy-safe IDs and refuses ambiguous values. |
| P1-002 | Canonical alarm metadata | VERIFIED | Migration `0014_canonical_alarm_metadata` adds `canonical_alarm_id` as the primary key on `alarm_tags` (replaces global `tag_name` PK), updates `backend/core/models.py` and `backend/core/database.py`, and updates `GET /api/v1/alarms/{alarm_id}` to resolve metadata by canonical identity. Verified by `test_p1_002_canonical_alarm_metadata_isolates_reused_tags_and_sites` and PostgreSQL 16 schema parity (`14 passed`). |
| P1-003 | Correct unresolved alarm calculations | VERIFIED | operator dashboard (`frontend/src/app/page.tsx`) now renders only unresolved unacknowledged alarms from the new `overview.unresolved_unack` field, sourced from `backend/services/analytics.py:255` (`unresolved_alarms`) and returned directly by `get_overview_metrics` without the old latest-8 events fetch. `tests/integration/test_platform.py::test_state_carries_between_shifts` confirms the unresolved alarm survives an 8-hour window, rejects duplicate acknowledgement, and disappears on clear.
| P1-004 | Correct activation and recurrence counts | VERIFIED | `GET /api/v1/alarms` (`backend/api/routes/alarms.py`) `repeat_count` now counts distinct `alarm_instances` matching the full canonical `(site_id, tag_name, asset_id, console_id, alarm_type)` identity up to `occurred_at` rather than raw `ACTIVE` events by `tag_name` alone. Verified by `test_p1_004_list_alarms_repeat_count_uses_canonical_instances`. |
| P1-005 | Notification deduplication | VERIFIED | All `notify(...)` call sites (`ALARM`, `CHATTERING`, `FLOOD`, `HANDOVER`, `APPROVAL`, `INCIDENT`) now supply deterministic `dedup_key` values backed by `ix_notifications_dedup` (`ON CONFLICT (site_id, dedup_key)`). Verified by `test_notification_deduplication_and_outbox_leases` and `test_p1_005_handover_and_approval_notifications_deduplicate`. |
| P1-006 | Alarm frontend acknowledgement behaviour | IMPLEMENTED (drawer uses `activation.can_acknowledge`; not browser-tested on a cleared alarm) |

## Phase 3 — Machine learning

P1-007 to P1-011 (receipt-aware training, SAGD cleaning, grouped validation,
calibration, immutable versions, verified monitoring) are NOT_STARTED in this
session. The earlier retraining result stays `NO_ACCEPTABLE_THRESHOLD`; no model
was overwritten.

## ## Phase 4 — Infrastructure and security

- **P1-012 RLS:** VERIFIED for the seven new historical dataset tables. Migration
  `0012_sagd_historical_datasets` enables and forces site policies; a PostgreSQL
  16 test confirms missing-context denial, cross-site isolation of historical
  observations, and protection against moving records out of sealed revisions.
  The migration downgrade also fails safely when data exists under forced RLS.
  This does not substitute for production authorization review.
- **P1-013 restricted roles:** VERIFIED in the disposable PostgreSQL suite.
  Compose separates `DATABASE_URL` from `MIGRATION_DATABASE_URL`, creates a
  `NOBYPASSRLS` runtime role, and tests site isolation and worker access under
  that role. Production credential rotation and owner review remain required.
- **P1-014 durable workers:** PARTIAL. Historical import jobs and notification
  delivery use persisted leases and worker sweeps. Handover jobs remain
  in-process, and large-scale multi-worker failure/restart behavior is not
  validated.
- **P1-015 backup restore:** SMOKE-TESTED on PostgreSQL 16 with a disposable
  synthetic revision and observation; `pg_dump`/`pg_restore` preserved both.
  A production-sized restore rehearsal remains blocked without an authorized
  production backup and target database.
- **P1-016/P1-017:** branch protection and branch deletion remain BLOCKED because
  no GitHub admin CLI or authorization is available.

## Phase 5 — Product completion

P2-001 to P2-003 are NOT_STARTED. P2-004 Paperclip is BLOCKED until the owner
approves and the service is available.

## Verification run (2026-12-13)

- Backend: `python -m pytest tests/test_temporal_features.py tests/unit tests/integration -q` → 62 passed, 4 skipped (the PostgreSQL module without its URL).
- PostgreSQL: `DRISHYA_TEST_POSTGRES_URL=... pytest tests/integration/test_alarm_lifecycle_postgres.py -v` → 4 passed.
- Frontend: `npm run typecheck`, `npm run lint`, `npm test` (7 passed), `npm run build` all pass.
- PostgreSQL: `scripts/verify_v52_p0.sh` against PostgreSQL 16: integer column reproduced the drift error, conversion returned a boolean column, drift query returned 1, two activations with one open, no duplicate open instances.
- Schema parity: `scripts/verify_v52_schema_parity.sh` → `PARITY_OK` for fresh and legacy-text installs.
- Compose: `docker compose -p drishya_v52_review up -d --build --wait` healthy; `/api/v1/models/drift` 200; `/api/v1/models/registry` 200; `/models` page rendered with both sections.

## Known limitations

- SQLite has no separate boolean type. Migration `0005` validates 0/1 storage
  there and the boolean conversion is PostgreSQL-only.
- The repair migration prints a report to the Alembic log. It is not stored in a
  table yet.
- Ambiguous late clearances are counted and left unmatched; they are not yet
  queued for human review.

## Verification update — 2026-12-18

- Python: `python -m pytest -q --tb=short` with the authorized workbook →
  **107 passed, 14 skipped**.
- PostgreSQL 16: `tests/integration/test_alarm_lifecycle_postgres.py` →
  **14 passed**, including historical RLS isolation, sealed-revision update
  rejection and the forced-RLS downgrade guard.
- The same PostgreSQL suite verifies restricted-runtime role isolation and
  worker behavior on the disposable database.
- PostgreSQL backup/restore smoke test preserved one synthetic historical
  revision and its observation in a separate restored database.
- Frontend: tests (**9 passed**), typecheck, lint and production build passed.
- The PostgreSQL run caught and fixed an Alembic revision identifier longer
  than its 32-character version column.

## Verification update — 2026-12-18 (P1-002, P1-004, P1-005, SAGD workbook)

- Full Python suite (`DRISHYA_TEST_POSTGRES_URL` on `postgres:16-alpine` + `DRISHYA_SAGD_DATASET_PATH` pointing to the authorized workbook): `python -m pytest -q --tb=short` → **128 passed** (0 failed, 0 skipped, 0 `SAWarning`s), including `0014_canonical_alarm_metadata` SQLite + PostgreSQL 16 upgrade/downgrade and schema-parity tests, null-sensitive `repeat_count` (`NULL` vs `""`), and `notify()` `dedup_key` transition tests.
- Focused migration/edge-case/PostgreSQL suite: `python -m pytest -v tests/integration/test_outbox_and_lifecycle_edge_cases.py tests/integration/test_alarm_lifecycle_postgres.py tests/integration/test_migration_compatibility.py` → **34 passed**.
- Frontend: `npm run lint`, `npm run typecheck`, `npm test -- --run` (**9 passed**), and `npm run build` (**24 routes**) passed.

## Verification update — 2026-12-18 (E2E, frozen migration, security docs, deprecation warnings)

- Full Python suite (`DRISHYA_TEST_POSTGRES_URL` on `postgres:16-alpine` + `DRISHYA_SAGD_DATASET_PATH` + `-W "error:The default datetime adapter is deprecated:DeprecationWarning"`): `python -W "error:The default datetime adapter is deprecated:DeprecationWarning" -m pytest -q --tb=short` → **128 passed** (0 failed, 0 skipped, 0 SQLite `datetime` adapter `DeprecationWarning`s), including `alembic/versions/0001_initial_sqlalchemy_schema.py` frozen to `database.schema_v1.metadata.create_all`.
- Frontend: `npm audit --audit-level=high` (**0 vulnerabilities**), `npm run lint`, `npm run typecheck`, `npm test -- --run` (**9 passed**), and `npm run build` (**24 routes**) passed; `python scripts/export_openapi.py` matched `frontend/openapi.json` with 0 diff; `pip check` reported no broken requirements.
- Isolated Docker Compose (`drishya-rls-ci-test`, `DRISHYA_ENV=SIMULATION`, `DRISHYA_SEED_DEMO=1`): `tests/check_deployment_rls.py` passed and Playwright `npm run e2e` (`frontend/e2e/operations.spec.mjs` with `layout()` helper and `DRISHYA_E2E_SCREEN_DIR`) passed (**1 passed**, 46.8s).

## Verification update — 2026-12-19 (P0/P1 release hardening)

- **Frontend request scoping & resilience**: Added `SessionContext` (`useSession()` in `frontend/src/components/layout/SessionGate.tsx`) and `useScopedResource` (`frontend/src/lib/useScopedResource.ts`) with `AbortController`, scope keys, same-scope stale retention, and `suppressGlobalError` (preserving `401` expiry while skipping global error banners on deliberate aborts). Decoupled `page.tsx` (`overview` vs `bad-actors`, separate SSE fast refresh vs 5-min slow refresh, separate `active`/`critical`/`unacknowledged` KPI counts, exact `event_id` queue links, explicit `UNKNOWN` priority badge), `historical/page.tsx` (status/coverage first, independent panel fetches, atomic filter+offset reset, per-panel error/retry), `data-health/page.tsx` (cancellable polling loop scoped by `siteId`), and `AppShell.tsx` command search (loading/error+Retry/no-results states).
- **Backend P0/P1 contract fixes**:
  - Unified priority normalization (`normalize_priority()` / `_NORM_PRIORITY_SQL` keeping empty/unmapped values as `UNKNOWN`, never silently `MEDIUM`) and shared `as_of` active-instance cutoff across `unresolved_alarms`, `unresolved_unacknowledged_queue`, `get_overview_metrics` (single DB transaction + `unacknowledged_alarms` KPI), and `build_shift_report`.
  - Replaced `historical_analytics.floods()` per-episode full rescan with `bisect_left` over ordered timestamps; benchmarked on the authorized full SAGD workbook (`85,397` rows, `701` unique tags, `1,149` episodes): **14,795.65 ms brute-force → 3.55 ms median `bisect_left` (4,164.0× speedup, exact parity)**.
  - Made `dataset_jobs.process_next()` revision publication and `COMPLETED` status update atomic inside one DB transaction guarded by the active `claim` fence (`status='RUNNING'`).
  - Fixed `backend/worker.py` `_collect_queue_stats()` so `DEAD_LETTER` rows never pollute `oldest_pending_work_utc`, added `queue_depth`, `oldest_due_age_seconds`, and `stats_available`, and added cross-process Redis heartbeat fallback in `heartbeat_status()`.
- **Verification**:
  - Full Python suite (`DRISHYA_TEST_POSTGRES_URL` on `postgres:16-alpine` + `DRISHYA_SAGD_DATASET_PATH` + `-W "error:The default datetime adapter is deprecated:DeprecationWarning"`): initial run **131 passed, 1 failed** (`tests/unit/test_overview_serialization.py`, list-returning fake DB); fixed `.fetchall()` iteration & `.get()` in `unresolved_alarms()`, then re-ran `tests/unit/test_overview_serialization.py`, `tests/integration/test_release_p0_p1_regressions.py`, and `tests/integration/test_alarm_lifecycle_postgres.py` → **20 passed, 0 failed**.
  - OpenAPI & types: `python scripts/export_openapi.py` and `npm run api:types` regenerated cleanly.
  - Ruff check on all modified Python files: **passed**.
  - Frontend: `npm run lint`, `npm run typecheck`, `npm test -- --run` (**13 passed across 4 files**, including new `scoped_overview.test.tsx`), `npm run build` (**24 routes**) → **all passed**.
  - Isolated Docker Compose (`drishya-rls-ci-test`, `DRISHYA_PORT=3100`): `tests/check_deployment_rls.py` passed; Playwright `npm run e2e` passed (**1 passed, 26.3s**).

## Verification update — 2026-12-19 (PR #11 review fixes)

- **Secret scan CI blocker (`detect-secrets`)**: Reproduced locally against `b574b41`; finding was `README.md` line 296 (`Basic Auth Credentials`, example test DSN). Replaced with `postgresql://<user>:<password>@127.0.0.1:55432/<database>`. Split `.github/workflows/ci.yml` `Install dependencies` into named steps (`Install dependencies`, `Scan for secrets` with redacted summary, `Run Ruff format and lint`, `Run Bandit security scan`). Local `detect-secrets scan` returned **0 findings** with `README.md` included.
- **Historical revision pinning & exclusive preset upper bound**: `backend/services/sagd_import.py` `dataset_status()` returns `historical.active_revision_id` and `historical.coverage_end_exclusive` (`+1 µs`, space-separated) from the active dataset snapshot, keeping `latest_import` separate. `historical_analytics.markov()` and `GET /api/v1/historical/markov` accept `revision_id`. `frontend/src/app/historical/page.tsx` pins every panel, event page, Markov request, and CSV export to `active_revision_id`, waits for `revisionId`, uses `coverage_end_exclusive` for bounded presets, loads `floods`/`chattering`/`markov` lazily on demand, and provides per-panel Retry triggers.
- **Regression tests & PG16 snapshot drill**:
  - `tests/integration/test_pr11_revision_and_presets.py` → **2 passed** (active vs latest import, pointer swap pinning, single row, tied last rows, adjacent half-open ranges).
  - Migration `0014` restored PostgreSQL 16 snapshot drill (`0013_alarm_identity_v2` → `pg_dump` → restore → `alembic upgrade head`): `pre_rls_forced=true`, `post_rls_forced=true`, both legacy `alarm_tags` rows preserved with JSON-tuple `canonical_alarm_id`.
- **Full SAGD workbook benchmark** (`85,397` rows, import separate `72.59 s`):
  - `overview`: `first=3149.4 ms`, `warm_median=1244.7 ms`, `warm_p95=2079.0 ms`
  - `timeline_month`: `first=137.7 ms`, `warm_median=147.5 ms`, `warm_p95=205.8 ms`
  - `timeline_hour`: `first=183.9 ms`, `warm_median=202.0 ms`, `warm_p95=209.9 ms`
  - `tags_top10`: `first=540.1 ms`, `warm_median=459.1 ms`, `warm_p95=475.5 ms`
  - `floods_bisect`: `first=540.6 ms`, `warm_median=475.8 ms`, `warm_p95=544.1 ms`
  - `chattering`: `first=742.4 ms`, `warm_median=1064.9 ms`, `warm_p95=2782.3 ms`
  - `markov`: `first=3.6 ms`, `warm_median=1.9 ms`, `warm_p95=2.0 ms`
  - Lazy-loading `floods`, `chattering`, and `markov` avoids ~2.3 s of eager compute and cuts initial Historical analytics requests by 3.
- **Frontend, OpenAPI & E2E**: `export_openapi.py`, `npm run api:types`, `eslint`, `tsc`, `vitest` (**13 passed**), `next build` (**24 routes**), Compose RLS check, and Playwright `npm run e2e` (**2 passed, 45.8s**: `operations.spec.mjs` + new `sse_isolation.spec.mjs` verifying SSE burst coalescing while `bad-actors` is blocked) → **all passed**.
- **Remaining blockers**: Forecasting stays disabled pending independent validation meeting recall ≥90% and specificity ≥70%; plant integrations remain read-only; no automatic merge to `main`.

## Verification update — 2026-12-19 (Benchmark, synthetic backup drill, revision notice, single in-flight overview)

- **Authorized full SAGD HTTP benchmark** (`tests/benchmark_sagd_workload.py`, commit `bd92428`, Windows 11, 20-core Intel, Python 3.13.9, SQLite 3.51.0, SHA-256 prefix `5db25e4f4b62`, `85,397` rows, `701` unique tags, `warmups=2`, `samples=7`, HTTP 200 & shape verified, `failures={}`):
  - Startup (separate): `491.19 ms`; workbook import (separate): `31.95 s`
  - `operational_overview`: `first=43.19 ms`, `warm_median=16.40 ms`, `warm_p95=20.97 ms`
  - `datasets_status`: `first=78.86 ms`, `warm_median=36.05 ms`, `warm_p95=38.62 ms`
  - `historical_overview`: `first=983.88 ms`, `warm_median=1150.16 ms`, `warm_p95=1311.45 ms`
  - `historical_floods`: `first=535.01 ms`, `warm_median=520.97 ms`, `warm_p95=687.61 ms`
  - `historical_events_p1`: `first=24.28 ms`, `warm_median=21.14 ms`, `warm_p95=23.47 ms`
  - Initial browser Historical requests (6): `datasets/status`, `historical/overview`, `timeline?bucket=month`, `timeline?bucket=hour`, `tags?limit=10`, `events?limit=50&offset=0`. Lazy on-demand (3): `floods`, `chattering`, `markov`.
- **Synthetic encrypted backup-and-restore drill (`SYNTHETIC_ONLY` — does NOT prove production RPO/RTO)**:
  - Isolated PostgreSQL 16 (`pg_dump` → AES-256-GCM encrypted → SHA-256 verified → decrypted in temp dir → restored to separate DB): `snapshot_utc=2026-12-18T20:49:55.182311+00:00`, `enc_sha256_prefix=524bf2ac7217`, `alembic=0014_canonical_alarm_metadata`, `events=32`, `instances=7`, `memberships=13`, `audit=0`, `rls_forced_tables=6/6`, `restricted_missing_ctx=0`, `restricted_scoped=32`, `restore_and_validate_ms=2096.4`.
  - Blocker: no authorized production encrypted backup/key is available in this environment, so real production RPO/RTO remains unmeasured.
- **Non-disruptive Historical revision switching (`frontend/src/app/historical/page.tsx`)**:
  - Separates `selectedRevision` from `observedRevision` (refreshed on tab focus, visibility return, and 60s visible poll). Shows **“New dataset revision available”** with **“Switch revision”** without silently switching charts, event pages, or CSV export. On click, swaps `{ id, coverageEnd, coverageEndExclusive }` atomically, resets `eventOffset=0`, and preserves compatible filters. Failed metadata polls keep the pinned revision intact with a non-blocking warning.
- **Single in-flight + 1 trailing overview refresh (`frontend/src/app/page.tsx`)**:
  - Same-scope alarm events never abort a healthy in-flight overview request; they mark at most one trailing refresh drained through a 250ms burst window when settled. Scope change/unmount aborts immediately and clears pending work. `bad-actors` never refetches on alarm events.
- **Verification**:
  - `ruff check tests/benchmark_sagd_workload.py`: **passed**.
  - Frontend: `eslint`, `tsc`, `vitest` (**15 passed across 5 files**, including new `historical_revision.test.tsx`), `next build` (**24 routes**) → **all passed**.
  - Isolated Docker Compose (`drishya-rls-ci-test`, `DRISHYA_PORT=3100`): `tests/check_deployment_rls.py` **passed**; Playwright `npm run e2e` (**2 passed, 24.5s**: `operations.spec.mjs` + sustained-burst `sse_isolation.spec.mjs` verifying `maxConcurrentOverview === 1`, exactly one trailing refresh, and `badActorCalls === 1`).

## Verification update — 2026-12-19 (Paired benchmark & ACK/audit encrypted restore drill)

- **Paired full-SAGD HTTP benchmark** (`tests/benchmark_sagd_workload.py`, Windows 11, 20-core Intel, 15.7 GB RAM, Python 3.13.9, SQLite 3.51.0, workbook SHA-256 prefix `5db25e4f4b62`, `85,397` rows, `701` unique tags, no filters, `warmups=5`, `samples=20`, `failed_samples={}` on both):

  | Interval / Endpoint | Baseline `bd92428` | Candidate `8ea7181` | Notes |
  | --- | --- | --- | --- |
  | `lifespan_start_ms` (`TestClient.__enter__` after imports) | `420.80 ms` | `340.68 ms` | App lifespan only |
  | `csrf_and_login_ms` (`GET /auth/csrf` + `POST /auth/login`) | `76.05 ms` | `71.92 ms` | Separate from lifespan |
  | `import_seconds` (`import_workbook()`) | `28.45 s` | `31.41 s` | Run-to-run variance |
  | `operational_overview` (first / median / p95) | `35.91 / 18.27 / 26.63 ms` | `37.74 / 13.24 / 15.82 ms` | 0 failed |
  | `datasets_status` (first / median / p95) | `106.32 / 34.62 / 42.25 ms` | `79.09 / 29.63 / 35.47 ms` | Revision & count validated |
  | `historical_overview` (first / median / p95) | `1287.80 / 1092.93 / 1397.41 ms` | `1305.75 / 1052.71 / 1375.40 ms` | Row count validated |
  | `historical_floods` (first / median / p95) | `564.98 / 541.70 / 759.60 ms` | `515.57 / 507.45 / 696.45 ms` | 0 failed |
  | `historical_events_p1` (first / median / p95) | `35.04 / 23.33 / 44.22 ms` | `19.79 / 21.38 / 25.71 ms` | Revision & total validated |

  No backend regressions observed; `8ea7181` changes were frontend/tests/docs, so endpoint differences are within normal local variance (not claimed as a backend speedup).

- **Synthetic encrypted PostgreSQL 16 restore drill with ACK & audit rows** (`tests/drill_encrypted_restore.py`, **`SYNTHETIC_ONLY` — does NOT measure production RPO/RTO**):
  - `snapshot_utc=2026-12-18T21:08:43.744449+00:00`, `enc_sha256_prefix=bbaeb2e91a5c`, `alembic_revision=0014_canonical_alarm_metadata`, `active_revision_pointer=drill-rev-001`.
  - Real `POST /api/v1/alarms/drill-evt-a-001/acknowledge` created ACK and immutable `ACKNOWLEDGE_ALARM` audit row: `ack_actor=admin`, `ack_timestamp_matched=true`, `audit_rows_total=2`, `audit_entry_matched=true`.
  - Restored RLS & restricted runtime role (`drishya_app`): `rls_forced_tables=7/7`, `restricted_role_missing_ctx_rows=0`, `restricted_role_authorized_site_rows=1`, `restricted_role_cross_site_rows=0`.
  - Separate timings: `restore_ms=903.77`, `validate_ms=95.69`. Decrypted dump and disposable container cleaned up on exit.
- **Remaining blockers**: No authorized production encrypted backup/key is available in this environment, so real production restore/RPO/RTO remain unverified; forecasting stays disabled pending independent recall (≥90%) and specificity (≥70%) validation; plant integrations remain read-only.

## Final Verification — 2026-12-19 (Release candidate `efc33f2cab7975eae3f352e0c88649eb3471785c`)

- **Candidate benchmark (`tests/benchmark_sagd_workload.py`, in-process `TestClient` on SQLite — NOT hosted latency or full process cold start)**:
  - Host: Windows 11 (`Intel64 Family 6 Model 186 Stepping 2`, 20 cores, 15.7 GB RAM), Python 3.13.9, SQLite 3.51.0, workbook SHA-256 prefix `5db25e4f4b62` (`85,397` rows, `701` unique tags, no filters, `warmups=5`, `samples=20`, `failed_samples={}`, `active_revision_id_matches=true`).
  - Separate intervals: `lifespan_start_ms=419.31` (after imports), `csrf_and_login_ms=72.45`, `import_seconds=32.75`.
  - Endpoint timings (`first / warm_median / warm_p95`, 0 failures each):
    - `operational_overview`: `30.44 / 18.06 / 21.94 ms`
    - `datasets_status`: `119.86 / 34.44 / 40.86 ms`
    - `historical_overview`: `1092.48 / 1136.94 / 1467.84 ms`
    - `historical_floods`: `520.41 / 514.62 / 648.80 ms`
    - `historical_events_p1`: `25.39 / 19.75 / 22.23 ms`
  - Consistent with paired baseline `bd92428` and `8ea7181` (no regressions; differences within normal local variance).
- **CI evidence for `efc33f2cab7975eae3f352e0c88649eb3471785c`**:
  - `pull_request` run [`50389355838`](https://github.com/drkanurag/DrishyaAILabs/actions/runs/50389355838): **completed / success** (`lifecycle-postgres`, `frontend`, `deployment`, `backend-and-ml` all **success**)
  - `push` run [`50389348318`](https://github.com/drkanurag/DrishyaAILabs/actions/runs/50389348318): **completed / success**
- **Real backup / RPO / RTO blocker**: No authorized production encrypted backup artifact or decryption key exists in this environment. The `SYNTHETIC_ONLY` drill in `tests/drill_encrypted_restore.py` (`restore_ms=903.77`, `validate_ms=95.69`, `audit_rows_total=2`, `rls_forced_tables=7/7`) remains separate synthetic evidence; real production restore, RPO, and RTO remain **unmeasured**.
- **Handback status**: No application code or test scripts modified; forecasting remains disabled; plant integrations remain read-only; PR #11 is ready for human review (not auto-merged).
