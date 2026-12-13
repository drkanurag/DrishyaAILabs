# Drishya Plant Intelligence implementation report

**Release recommendation** | Review in an isolated simulation. Keep live plant use and learned chattering forecasts disabled. The work is on `feat/drishya-intelligence-verification` based on [main at inspection](https://github.com/drkanurag/DrishyaAILabs/commit/e039ee6f8232e0c1ee829964fad6d3bba9a24f02). The main branch was left untouched.

## What changed for the operator

The operator can select an authorized plant, inspect a recurring tag, acknowledge a specific activation and associate it with an incident. The alarm list links directly to associated incidents. The graph and Twin connect equipment to recorded conditions and compare first activations on registered neighbors. The timing panel flags missing observations and cannot establish causation. The investigation view shows retrieved excerpts with source identifiers. The shift team can save a summary, check outstanding proposals and request independent review. Application acknowledgements, approvals and simulations never write to a controller.

## Defects and verification

| Original problem and cause | Change | Check |
| --- | --- | --- |
| Compose advertised PostgreSQL while the application used local SQLite. | One configured engine, PostgreSQL migrations, readiness checks and a private Compose network. | Database dialect, event count, legacy upgrade and repeated startup in hosted CI. |
| Client-supplied roles and a fixed site undermined access control. | Authenticate with signed cookies, recheck active memberships, filter reads and writes and enforce permissions on the server. | Anonymous route enumeration, spoofed role, site mismatch, account revocation and browser site switch. |
| Demo credentials and permissive settings could enter operational use. | Explicit simulation seed and password, production validation and interactive bootstrap. | Environment tests, login failures, lockout, CSRF and password migration. |
| Local stream queues could lose events while a subscriber was offline. | Commit a replay cursor with each accepted event. | Duplicate and cursor tests plus a real disconnect and replay through FastAPI. |
| Hour-only grouping merged dates. Window logic could count non-activations and fragment floods. | Use UTC date-hour, activation-only windows, per-console entry and exit with expiry during silence. | Midnight, site-policy and rolling-window tests. |
| A short reporting window could hide an unresolved alarm. Repeated acknowledgement could overwrite the first actor. | Resolve state across history and condition the acknowledgement update on an unacknowledged activation. | An alarm from 36 hours earlier survives an eight-hour report, rejects a second acknowledgement and disappears on clear. |
| The generated repeat label gave an always-positive classifier misleading recall. | Audit source labels, evaluate chronological features and constrained thresholds and withdraw the classifier. | [Model card](ML_MODEL_CARD.md), reproducible reports and degenerate threshold tests. |
| Generic retrieval could attach an unrelated source. | Restrict retrieval by site and terms, validate provider identifiers, save evidence and suppress unverified historical citations. | Unknown identifier, matching approved document and changed history tests. Semantic relevance still requires human review. |
| Requests could leave an indefinite wait or stale plant state. | Shared timeout and error handling, remount on plant changes, retry, session expiry and route boundary. | Browser outage/retry, mobile navigation and authentication tests. |
| What-if could treat time between alarms as a clear. | Require an observed clear before applying a short on-delay. Use activation counts and console windows for comparison. | Analytical code review and simulation API exercise. |
| Expensive handovers blocked the initiating request. | Queue a background task with persisted job status and independent approval. | Completed, failed and out-of-site job tests plus a browser-created report. |

## Additional checks on the verification branch

| Failure or limitation | Change | Verification |
| --- | --- | --- |
| SQLite startup bypassed Alembic | Both dialects now run versioned migrations under a write lock | Repeated SQLite and PostgreSQL upgrades |
| Site administrators could not delegate to another plant | Grant and revoke site roles only across plants the caller administers | Dual-role, revocation and independent review tests |
| An interrupted handover lost execution context | Persist the requester, reporting window and expiring ownership claim | Abandoned and duplicate claim tests |
| The category picker offered unsupported states | Offer observed categories, handle the pressure alias and reject weak support | Integration and browser checks |
| Candidate evaluation and active artifact were easy to confuse | Distinguish research reports from selected experiments and record version history | Artifact integrity, missing file, invalid schema, disable and rollback tests |
| The site switch and model pages could expose a stale selection | Resolve permissions and experiment history from the selected site's records | Browser switch to an empty plant and API isolation tests |
| A slow transition could produce an empty capture and narrow tables wrapped vertically | Wait for data and use horizontally scrollable tables | Playwright and screenshot review |
| The web proxy delayed small SSE frames with gzip | Send identity encoding and no-transform for event streams | Compare compressed and uncompressed requests, then check browser connection on each page |

## Technical records

- [Every changed file and its purpose](FILES.md) and [change history](CHANGELOG.md)
- [Architecture and data-flow diagrams](ARCHITECTURE.md), [database and recovery](DATABASE.md) and [deployment](DEPLOYMENT.md)
- [API contracts](API.md), [business definitions](DATA_DICTIONARY.md) and [security review](SECURITY.md)
- [ML results and confusion matrix](ML_MODEL_CARD.md) and [testing, timing, failures and exclusions](TESTING.md)

## Second review

Reviewed the deployed API boundary, site filters, production guards, data source selection, replay ordering, claim wording, registry checks, timeout paths and workflow permissions. Searches for placeholder code, mocks, fixed site IDs, credentials, SQLite access and unfinished markers found intentional test fixtures, simulation data, UI input hints and legacy password-denial checks. The historical SQL, standalone analysis and notebook paths remain separate. Application-level tests do not establish exhaustive assurance for every legacy utility, dependency or site data combination.

## Screenshots

[Download the 17 PNG files including the activation-order panel](https://github.com/drkanurag/DrishyaAILabs/actions/runs/49109326925/artifacts/16674815479). These are Chromium captures against the running Docker stack, with synthetic records and a disposable admin. GitHub may require repository sign-in. Each deployment job publishes an archive for that revision.

| Workflow | Files |
| --- | --- |
| Access and overview | login.png, overview.png, mobile-overview.png |
| Operations | alarms.png, floods.png, bad-actors.png, predictions.png, twin.png, asset-graph.png |
| Investigation | copilot.png, incidents.png, replay.png, reports.png |
| Review and administration | handover.png, models.png, settings.png, notifications.png |

## What remains

- No commissioned OPC UA, MQTT, historian or live external evidence provider. Connectivity requires an authorized read-only bridge and commissioning tests. Copilot uses bounded lexical retrieval by default with optional embedding reranking and an extractive selector. No validated cause ranking is available.
- The Twin shows registered relationships and observed states. It has no process physics. Equipment trends cannot establish degradation. No reliable failure, warning-time or remaining-life labels exist. Manual experiment rollback is available in simulation. Production promotion and predictive notifications remain disabled.
- Handover jobs run in-process. Claims can be recovered after five minutes. Long-running or repeatedly interrupted tasks still need monitoring. Shift names are labels over rolling hours. A durable scheduler, production retention, aggregate caching and enterprise identity management remain open.
- Replay shows up to 500 recent events. What-if covers tag exclusions, historical end time, delay, debounce, grouping and optional handling-time assumptions. Queueing strategies, optimization, roster-based reports and all-plant comparisons remain open.
- Database and browser tests used small fixtures. No real production database, industrial workload, complete visual accessibility audit or cross-browser certification was available. See the [roadmap](PRODUCT_ROADMAP.md) for acceptance evidence.

## Session update — 2026-12-13

Inspected the reference repositories in
[docs/ENGINEERING_REFERENCES.md](ENGINEERING_REFERENCES.md) and added the shared
engineering rules to `AGENTS.md`, `CLAUDE.md`, the Cursor rule and the Copilot
instructions. Paperclip is documented but not installed: it needs owner
approval, a reviewed release and WSL2 on Windows. Free tiers are evaluated in
[docs/FREE_RESOURCE_EVALUATION.md](FREE_RESOURCE_EVALUATION.md); none were
activated.

Two P0 items were addressed:

- **DR-002 historical receipt-time leakage.** `predict_chattering_for_tag`
  filtered only by `occurred_at`, so an event that arrived after the cutoff
  could leak into historical inference. The query now also requires
  `received_at <= cutoff`, and `build_chattering_features` drops late arrivals
  when `received_at` is present. Three regression tests were added in
  `tests/unit/test_receipt_time_leakage.py`. Targeted backend run: 22 passed.
- **DR-001 mobile layout.** Added targeted grid, table and text utilities;
  the overview chart container now uses `min-w-0` and
  `ResponsiveContainer minWidth={0}`; the browser test checks widths 320, 360,
  390, 430, 768, 1024 and 1440 for horizontal overflow. Frontend lint,
  typecheck, 7 Vitest tests and the production build passed. The Playwright
  journey was not run because it needs the full Compose stack.

DR-003 (main branch protection) is blocked: `gh` is not installed and this
environment has no GitHub admin credentials. The remaining backlog is tracked
in [docs/V4_1_IMPLEMENTATION_TRACKER.md](V4_1_IMPLEMENTATION_TRACKER.md).

## Session update - 2026-12-13 (V5 consolidation)

- **Branch consolidation.** Every remote branch was compared with `main`
  using `git log --left-right --cherry-pick`. Only
  `feat/drishya-v4.1-reliability-intelligence` had unique commits; its
  `min-w-0` shell fix was carried over. Main merged the work at `11e40f3`.
  Recovery tags `backup/pre-consolidation-20261213T165446Z` and
  `backup/v4.1-20261213T165446Z` were pushed. Details:
  [docs/BRANCH_CONSOLIDATION_REPORT.md](BRANCH_CONSOLIDATION_REPORT.md).
- **SAGD workbook recovered.** `IM009B-XLS-ENG.xlsx` was found in the local
  workspace and validated by `src/sagd_data.py`. The workbook is not
  committed. A new `DRISHYA_SAGD_DATASET_PATH` variable selects it.
- **Retraining.** `src/models/train_sagd_chattering.py` retrained five
  classifiers with a tag-grouped validation split. No model met the 90%
  recall and 70% specificity gate on validation, so the model stays
  EXPERIMENTAL. Report:
  [docs/SAGD_RETRAINING_REPORT.md](SAGD_RETRAINING_REPORT.md).
- **Backend correctness.** Freshness now uses the analysis cutoff and the
  selected tag scope; drift status depends on verified outcomes, not raw
  feedback; artifact digests are cached; chattering and flood notices fire
  on threshold crossings.
- **Verification.** `pytest tests/test_temporal_features.py tests/unit
  tests/integration` -> 53 passed. Frontend lint, typecheck, 7 Vitest tests
  and the production build passed. `ruff format --check backend` and
  `ruff check backend database` passed.

Blocked items: branch protection (no GitHub admin CLI or token), branch
 deletion (needs maintainer approval), Paperclip (needs owner approval and
 WSL2). The backlog is tracked in
[docs/V5_IMPLEMENTATION_TRACKER.md](V5_IMPLEMENTATION_TRACKER.md).
