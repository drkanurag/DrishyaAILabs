# V5.2 corrective implementation tracker

Started 2026-12-13 from `main` at `14c2cce`.

Status words: NOT_STARTED, IN_PROGRESS, IMPLEMENTED, TESTED, VERIFIED, BLOCKED.

"TESTED" means a test ran here. "VERIFIED" means the behaviour was seen on a real
PostgreSQL database or the running Compose stack.

## Phase 0 — Continuous integration recovery

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| C-001 | Secret scanning failed on test fixtures | VERIFIED | `detect-secrets` flagged four test fixtures: the `postgres:test` URLs in `ci.yml` and the two verify scripts, and the demo password in the lifecycle test. The hardcoded test passwords are now generated with `secrets.token_hex`. The remaining findings are audited as `is_secret: false` in `.secrets.baseline`. `scripts/check_secrets.py` fails the build on any finding that is not audited in the baseline; a temporary file with fake values produced 3 findings and exit code 1. The deployment job now masks generated secrets with `::add-mask::`. |
| C-002 | Responsive overflow in the browser test | VERIFIED | The failure had two causes. The model version badge on `/models` ended 5 px outside a 320 px viewport; the card header now wraps. The main cause was the Recharts tooltip: a hovered tooltip at the last cursor position made the document 374 px wide at a 320 px viewport, because the chart box did not clip it. `.recharts-responsive-container` now clips, and the e2e loop retries the measurement and prints the viewport, document width and the overflowing elements. The full workflow passed twice in a row at 320, 360, 390, 430, 768, 1024 and 1440 px in the Linux Chromium container (`mcr.microsoft.com/playwright:v1.66.0-noble`), which matches the CI runner. |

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
| P1-001 | Canonical identity correctness | TESTED: v2 structured SHA-256 identity, audit-preserving transactional replay, and fail-closed handling of ambiguous legacy history. See DATABASE.md for remediation. |
| P1-002 | Canonical alarm metadata | NOT_STARTED |
| P1-003 | Correct unresolved alarm calculations | TESTED: queue, overview and handovers use unresolved activation instances. Acknowledged but uncleared instances remain visible. |
| P1-004 | Correct activation and recurrence counts | TESTED: recurrence and chattering use canonical groups; list and queue repeats exclude the initial activation. |
| P1-005 | Notification deduplication | TESTED: site-scoped SHA-256 dedupe key with one `ON CONFLICT` path, concurrent worker leases, retry/backoff, and append-only attempt history. Legacy unhashed keys are not compared in the enqueue query. |
| P1-006 | Alarm frontend acknowledgement behaviour | IMPLEMENTED (drawer uses `activation.can_acknowledge`; not browser-tested on a cleared alarm) |

## Phase 3 — Machine learning

The Markov sequence evaluation uses a chronological, tie-aware holdout.
CHB uses nested tag-grouped tuning and sigmoid calibration; reports now record
Brier score, workbook-fingerprinted model versions, and strict independent class
support. The authorized workbook's labelled CHB sheets lack timestamps, and
excluding all shared tags or feature vectors from the test sheet leaves **one
negative row and no positives**. Independent recall cannot be estimated; the
90% recall / 70% specificity release gate has not been met. Monitoring reports
forecasting disabled and keeps outcome evidence separate from feedback. No
evaluation artifact or workbook was added to the branch.

## Phase 4 — Infrastructure and security

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| P1-012 | Row-level security on site-owned tables | VERIFIED | `0008_site_isolation_rls` enables RLS on all 26 tables that have a `site_id` column, including `alarm_instances` and `alarm_instance_events`. One `site_isolation` policy compares `site_id` with the `drishya.site_id` setting. `tests/integration/test_site_isolation_postgres.py` read site A data only as site A, saw no rows without a site setting, and got a row-level security error on a write to site B. It also showed that an update or delete of another site's rows changed 0 rows. |
| P1-013 | Restrictive database roles | VERIFIED | Roles `drishya_app` (DML) and `drishya_readonly` (SELECT) are `NOSUPERUSER NOBYPASSRLS`, and `alembic_version` is not readable by either. The test connects with real LOGIN roles that are members of these roles, not with the owner, and checks the catalogue. The owner login is unchanged, so RLS is not yet forced on the application. |
| P1-014 | Durable workers | TESTED | System metrics expose worker heartbeat and site-scoped queue and failure counts; unshared heartbeat is explicitly unknown. |
| P1-015 | Backup restoration | IN_PROGRESS | Isolated PostgreSQL 16 fixture authentication, encrypted restore, site isolation and audit checks passed. This verifies the synthetic recovery test only; production backup inventory, retention/PITR, key custody and representative restore readiness remain unverified. Synthetic lag and restore-validation measurements are not achieved production RPO/RTO; see `docs/DISASTER_RECOVERY.md`. |

P1-016 branch protection and P1-017 branch deletion remain BLOCKED: no `gh`
client or administration token in this environment.

## Phase 5 — Product completion

P2-001 to P2-003 are NOT_STARTED. P2-004 Paperclip is BLOCKED until the owner
approves and the service is available.

## Verification run (2026-12-13)

- GitHub Actions run 49163949743 on `ac1925b` passed all four jobs: `backend-and-ml`, `lifecycle-postgres`, `frontend` and `deployment` (including the browser workflow).

- Backend: `python -m pytest tests/test_temporal_features.py tests/unit tests/integration -q` → 75 passed with `DRISHYA_TEST_POSTGRES_URL` set; both PostgreSQL modules skip without it.
- PostgreSQL: `DRISHYA_TEST_POSTGRES_URL=... pytest tests/integration/test_alarm_lifecycle_postgres.py tests/integration/test_site_isolation_postgres.py -v` → 13 passed.
- PostgreSQL upgrade path: a database at `0007` upgraded to `0008` with 26 policies, and `drishya_app` has `rolbypassrls = false`.
- Frontend: `npm run typecheck`, `npm run lint`, `npm test` (7 passed) and `npm run build` pass.
- Browser: the full workflow passed on a fresh Compose stack against the Linux Playwright 1.66 Chromium container, including every responsive width.
- Secret scan: `python scripts/check_secrets.py` prints `No new findings.` for this repository and returns 1 for a file with a new finding.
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
- The production/Compose application requires a restricted runtime login and
  transaction-local site context. The migration owner is not a runtime credential.
- Migration 0013 deliberately rolls back when an aliased legacy clearance would
  orphan an audited instance. Validate a restored database copy before deploying.

## Historical alarm module (2026-12-13)

| Item | Status | Evidence |
|---|---|---|
| Dataset tables and RLS (`0009_sagd_historical`) | VERIFIED | Applied to PostgreSQL 16; 3 tables, 5 indexes, RLS policies for `drishya_app` and `drishya_readonly` |
| CLI import (`backend.import_sagd_dataset`) | VERIFIED | 85,397 rows stored, 0 rejected, 14,495 repeated-field rows kept, `file_sha256 5db25e4f...`; a second run returns `ALREADY_IMPORTED` |
| Administrator upload (raw 15 MB stream) | TESTED | Non-ZIP body returns 422, engineer returns 403, anonymous returns 401 on a fresh SQLite database |
| Historical analytics API | VERIFIED | On the imported PostgreSQL database: overview 85,397 records, 701 tags, timeline month sums match, 1,062 flood episodes, 1.05 % flood time, 30 repetition tags, Markov rows sum to 1 |
| Historical dashboard, case study page, Data Health page | TESTED | `npm run build` passes; pages render in the browser workflow at 320 to 1440 px |
| Backend suite | VERIFIED | 81 passed with `DRISHYA_TEST_POSTGRES_URL` |
| Frontend checks | VERIFIED | lint, typecheck, 7 unit tests and build pass |

### Historical limitations

- The workbook has no console, asset or clear-event fields, so flood analysis is
  plant-wide and chattering is a repetition proxy.
- The chattering classifier stays disabled; the module reports labels and
  observed repetition side by side without merging them.

## Dec 14 reconciliation checks

- GitHub run [#58](https://github.com/drkanurag/DrishyaAILabs/actions/runs/49276843481)
  passed all four jobs for the **prior** branch head `00b7de5`; it is not
  verification of this reconciliation.
- Integrated local verification ran 139 backend tests, with the restricted
  PostgreSQL and authorized workbook cases included. Added recurrence cases
  separately exercise the event-list repetition count and reused-tag chattering.
- `tests/benchmark_sagd_dashboard.py` uses authenticated in-process reads against
  disposable SQLite, with 85,397 historical rows and 701 tags. One pass per
  revision (five warmups, 20 timed reads; shared executor) measured historical
  overview median about 5.7 → 13.5 ms, historical flood median 1,249 → 1,002 ms,
  and simulated operational overview median 54.0 → 24.5 ms. This does not
  measure browser rendering or hosted performance, and small changes may be noise.
- Forecasting remains disabled; industrial integrations remain read-only.

## Release validation after 242cb90

- Mixed-era migration rehearsals on real PostgreSQL validated collisions,
  repetitions, delayed clears, preserved acknowledgements and audit history,
  and transaction rollback on ambiguous receipt order or tied opposing states.
  Rehearse a restored **pre-0013** backup of the actual target before rollout;
  an already-applied 0013 revision does not rerun automatically.
- Verified queue/KPI/handovers share the same normalized open-instance source.
  The PDF's fixed three occurrences in 60 seconds and the configurable
  operational 30-minute recurrence indicator are separate. The live notification
  trigger also counts by canonical alarm identity, so same-tag alarms on
  different equipment do not combine to raise a recurrence notice.
- Verified latest plant lookup wins, previous dashboard reads abort, and
  pagination resets on site or time-range changes.
- Isolated encrypted restore on PostgreSQL 16.2 against the updated schema:
  fixture recovery-point lag **0.257 s** (one post-snapshot marker unavailable),
  recovery and validation **0.383 s** (pre-provisioned target). The branch CI
  fixture reported **0.157 s** lag and **0.261 s** recovery/validation. These
  synthetic measurements are not production RPO/RTO results. Production backup
  readiness remains unverified; the configured production backups, retention,
  offsite copy, key custody, PITR and full service recovery have not been tested.
- Full authorized SAGD workbook: **85,397 records, 701 tags**.
  `tests/benchmark_sagd_dashboard.py` used authenticated in-process SQLite
  requests. After the ordered timestamp scan change, app startup excluding
  workbook import was **417.05 ms** in this run. The flood SQL plan searched
  through `idx_sagd_site_timestamp` for the site and the active revision lookup
  used its site primary-key index; the ordered index scan avoided a database
  sort. The query still visits the active import's rows, as required for the
  plant-wide rolling calculation. SQLite plan only; PostgreSQL `EXPLAIN ANALYZE`
  was unavailable because no PostgreSQL service was running.

  | Endpoint | First/cold request (ms) | Warm median (ms) | Warm p95 (ms) |
  |---|---:|---:|---:|
  | Historical overview | 323.06 | 2.84 | 3.22 |
  | Historical floods | 729.00 | 731.17 | 869.81 |
  | Operational overview (simulated) | 16.62 | 14.69 | 15.68 |

  These are one local run (five warmups, 20 timed requests each), not browser,
  network or hosted measurements. The immediately preceding single run
  measured historical floods at 2,689.86/976.17/1,446.38 ms
  (first/median/p95); both runs are noisy, so this comparison is directional
  and no general performance improvement or production latency is claimed. No
  workbook or row-level data was added to the repository. Forecasting remains
  disabled pending independent validation of both 90% recall and 70%
  specificity.

## Verification for notification, recovery and historical flood changes (2026-12-15)

- RED: `python -m pytest tests/integration/test_ingestion_notifications.py -q`
  reproduced missing durable ALARM/FLOOD/CHATTERING outbox payloads and
  premature direct inbox writes. Regression coverage now checks stored payload,
  route and site isolation, de-duplication, retries and audit, legacy backfill
  versus quarantine, and idempotent inbox materialization. Existing platform
  notification assertions now invoke the worker and still verify inbox/read
  behavior. Independent review found legacy area/shift routes could interrupt
  event ingestion; a RED regression reproduced this. Such existing routes now
  fall back to active members within the same site, with an audit record, while
  creation of new untrusted routes remains rejected.
- PostgreSQL migration and isolation evidence: with a disposable PostgreSQL 16
  database, the complete backend command in `scripts/verify_all.sh` passed
  **161 tests** (including migration compatibility, restricted-role RLS and
  automatic notification delivery). This run included the authorized SAGD
  workbook; no PostgreSQL-only cases were skipped. Alembic upgraded through
  `0014_notification_payloads`; its composite flood index is created
  concurrently. `ruff format --check`, both Ruff checks, secret scan and agent
  skill check passed. The explicit SQLite datetime binding regression passed;
  the final backend run reported only the existing Starlette `TestClient`
  deprecation warning, with no SQLite datetime adapter warnings.
- Frontend: `npm --prefix frontend run typecheck`, `lint`, `test` (**20 passed
  across 6 files**) and `build` passed. A fresh isolated Docker Compose project
  migrated successfully, started healthy PostgreSQL, Redis, backend, worker and
  frontend services, created a restricted runtime login, then passed
  `npx playwright test e2e --reporter=line` (**1 passed**). The Playwright
  workflow exercised its expected unauthenticated 401 and simulated metrics 503
  while the end-to-end operation passed. The stack and its project volumes were
  removed after the run. Its `frontend/screens/overview.png` capture was read.
- Dependency and security review: `npm --prefix frontend audit
  --audit-level=high` found **0 vulnerabilities**. `python -m pip_audit -r
  requirements.txt -r docker/runtime.txt` found no known vulnerabilities in
  project requirements. The separate `python -m pip_audit --local` scan of the
  shared Anaconda environment reported unrelated environment packages; that
  result is not treated as the project dependency audit.
- Full authorized SAGD workbook benchmark: **85,397 records, 701 tags**. The
  flood query plan on SQLite used the covering
  `idx_sagd_site_import_time (site_id, import_id, occurred_at, row_hash)` index
  for the pinned active import, with no temporary sort. The calculation still
  scans the active revision to preserve exact rolling-window and duplicate
  sensitivity semantics. Current local first/cold response was **3,392.30 ms**;
  warm median **2,554.09 ms**; warm p95 **2,724.89 ms** (25 timed reads, first 5
  excluded for warm distribution). This is local in-process SQLite evidence.
  It is slower than the prior recorded local run (729.00/731.17/869.81 ms), so
  the code/index change does **not** establish a performance improvement. The
  optimization result remains IN_PROGRESS; no hosted or production latency
  claim is made. PostgreSQL `EXPLAIN ANALYZE` on representative production data
  is still outstanding.
- Recovery evidence remains synthetic: see `docs/DISASTER_RECOVERY.md`.
  P1-015 stays **IN_PROGRESS** until production backup inventory, retention,
  independent key custody, point-in-time restore and representative service
  recovery have been verified. RPO/RTO values are planning targets only.
- Forecasting remains disabled: independent validation has not met both 90%
  recall and 70% specificity.
- `scripts/verify_all.sh` ran with a disposable PostgreSQL URL and the
  authorized workbook path and returned `VERIFY_OK`. The branch was not merged.
  GitHub Actions for the new commit must still complete before PR approval.

## OpenAPI generated type parity follow-up (2026-12-17)

- RED: the committed `frontend/src/types/generated-api.ts` lacked fields in `NotificationRoute` and represented the notification route test request body as an arbitrary object, while `frontend/openapi.json` defines `NotificationRouteTestIn`.
- GREEN: `npm run api:types` in `frontend` regenerated the file from the checked-in OpenAPI document. The diff adds `NotificationRouteTestIn`, the route fields and the typed request body. No endpoint or runtime behavior changed.
- Verification: `npm run typecheck`, `npm run lint`, `npm test` (**20 passed across 6 files**) and `npm run build` passed. Regeneration produced the reviewed 21-line generated-type correction.
- Rollback: restore `frontend/src/types/generated-api.ts` from the prior revision. The documented OpenAPI source remains unchanged.

## Historical row hash collision fix (2026-12-17)

- RED: `python -m pytest tests/unit/test_sagd_row_hash.py -q` reproduced a collision for rows whose alarm group/type delimiter boundaries differed; **1 failed, 1 passed**.
- GREEN: `row_hash` now hashes compact structured JSON with UTF-8 and preserves Unicode. No existing dataset rows are rewritten; only future imports use the corrected digest.
- Verification: targeted unit test **2 passed**; Ruff format and lint passed after formatting the new test.
- Rollback: revert the `row_hash` implementation and its unit test. Existing sealed dataset revisions remain unchanged.
