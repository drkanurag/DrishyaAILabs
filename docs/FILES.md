# Changed files

Compared with main at e039ee6. The inventory includes this report. No deletions.

| Status | File | Purpose |
| --- | --- | --- |
| Updated | [.dockerignore](../.dockerignore) | Exclude local data and development files from container contexts |
| Added | [.env.example](../.env.example) | Describe explicit environment inputs without credentials |
| Updated | [.github/workflows/ci.yml](../.github/workflows/ci.yml) | Run separate API, ML, frontend and Compose checks and retain browser captures |
| Updated | [.gitignore](../.gitignore) | Keep generated data, secrets and browser results outside version control |
| Updated | [Dockerfile](../Dockerfile) | Maintain the legacy container dependency installation |
| Updated | [README.md](../README.md) | Explain setup, workflow, architecture and limits |
| Updated | [backend/api/routes/alarms.py](../backend/api/routes/alarms.py) | Scope alarm history, protect acknowledgement and expose corrected metrics |
| Updated | [backend/api/routes/assets.py](../backend/api/routes/assets.py) | Restrict topology by site and attach current alarms to equipment |
| Updated | [backend/api/routes/auth.py](../backend/api/routes/auth.py) | Handle sessions, credential changes and site accounts |
| Updated | [backend/api/routes/events.py](../backend/api/routes/events.py) | Ingest, filter, page and replay authorized source events |
| Updated | [backend/api/routes/feedback.py](../backend/api/routes/feedback.py) | Scope feedback and audit history by site and role |
| Updated | [backend/api/routes/incidents.py](../backend/api/routes/incidents.py) | Validate incident references and expose simulation comparisons |
| Updated | [backend/api/routes/investigations.py](../backend/api/routes/investigations.py) | Validate saved citations against investigation evidence |
| Updated | [backend/api/routes/predictions.py](../backend/api/routes/predictions.py) | Expose cadence, equipment trends, file registry and evaluation diagnostics |
| Updated | [backend/api/routes/reports.py](../backend/api/routes/reports.py) | Protect proposals, review transitions and report exports |
| Added | [backend/api/routes/workspace.py](../backend/api/routes/workspace.py) | Manage notifications, sites, policies, knowledge and handover jobs |
| Updated | [backend/app/config.py](../backend/app/config.py) | Validate operating mode, origins, secrets and connection settings |
| Updated | [backend/app/main.py](../backend/app/main.py) | Apply request safeguards, dependency checks, telemetry and route registration |
| Added | [backend/bootstrap.py](../backend/bootstrap.py) | Provision the first site administrator interactively |
| Updated | [backend/core/database.py](../backend/core/database.py) | Provide SQLAlchemy connections, migrations, demo setup and auditing |
| Updated | [backend/core/security.py](../backend/core/security.py) | Verify hashes, tokens, CSRF and current membership permissions |
| Updated | [backend/integrations/adapters.py](../backend/integrations/adapters.py) | Expose truthful adapter status and explicit simulation behavior |
| Updated | [backend/schemas/alarm.py](../backend/schemas/alarm.py) | Validate canonical input fields and bounded requests |
| Updated | [backend/services/analytics.py](../backend/services/analytics.py) | Compute activity, state, recurrence, floods, shift records and scenarios |
| Updated | [backend/services/copilot_service.py](../backend/services/copilot_service.py) | Retrieve scoped evidence and validate optional provider selections |
| Updated | [backend/services/ingestion.py](../backend/services/ingestion.py) | Record accepted events, duplicate handling, quarantine, stream and notifications |
| Updated | [backend/services/prediction_service.py](../backend/services/prediction_service.py) | Verify artifacts and separate observed cadence from experimental predictions |
| Added | [database/alembic/env.py](../database/alembic/env.py) | Use the application connection for Alembic |
| Added | [database/alembic/versions/0001_core.py](../database/alembic/versions/0001_core.py) | Run the initial versioned migration |
| Added | [database/schema_v1.py](../database/schema_v1.py) | Define portable tables, indexes, legacy conversion and append-only controls |
| Updated | [docker-compose.yml](../docker-compose.yml) | Orchestrate the database, rate limiter, API and web client |
| Updated | [docker/Dockerfile.backend](../docker/Dockerfile.backend) | Build an unprivileged API runtime with health checks |
| Updated | [docker/Dockerfile.frontend](../docker/Dockerfile.frontend) | Build the standalone web runtime and proxy configuration |
| Added | [docker/runtime.txt](../docker/runtime.txt) | Separate API dependencies from training dependencies |
| Added | [docs/API.md](../docs/API.md) | Document contracts and error handling |
| Added | [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md) | Explain runtime and retrieval data flows |
| Added | [docs/CHANGELOG.md](../docs/CHANGELOG.md) | Summarize the revision |
| Added | [docs/DATABASE.md](../docs/DATABASE.md) | Describe tables, backups, migration and recovery |
| Added | [docs/DATA_DICTIONARY.md](../docs/DATA_DICTIONARY.md) | Define alarm fields, metrics and scenario assumptions |
| Added | [docs/DEPLOYMENT.md](../docs/DEPLOYMENT.md) | Document development and Compose configuration |
| Added | [docs/FILES.md](../docs/FILES.md) | Index the complete branch delta |
| Added | [docs/IMPLEMENTATION_REPORT.md](../docs/IMPLEMENTATION_REPORT.md) | Record fixes, evidence, screenshots and remaining work |
| Added | [docs/ML_MODEL_CARD.md](../docs/ML_MODEL_CARD.md) | Report experimental training and holdout results |
| Added | [docs/PRODUCT_ROADMAP.md](../docs/PRODUCT_ROADMAP.md) | Prioritize remaining release gates |
| Added | [docs/SECURITY.md](../docs/SECURITY.md) | Explain authorization, credentials and residual risks |
| Added | [docs/TESTING.md](../docs/TESTING.md) | Record checks, exclusions and benchmark methodology |
| Updated | [docs/audit-report.md](../docs/audit-report.md) | Identify the previous audit as historical |
| Updated | [docs/system-design.md](../docs/system-design.md) | Identify the previous design as historical |
| Added | [frontend/e2e/operations.spec.mjs](../frontend/e2e/operations.spec.mjs) | Exercise browser workflows and capture real simulation screens |
| Added | [frontend/eslint.config.mjs](../frontend/eslint.config.mjs) | Configure frontend linting |
| Updated | [frontend/package.json](../frontend/package.json) | Expose lint, typecheck, test and browser commands |
| Added | [frontend/src/__tests__/session.test.tsx](../frontend/src/__tests__/session.test.tsx) | Check sign-in and failure handling |
| Updated | [frontend/src/app/alarms/page.tsx](../frontend/src/app/alarms/page.tsx) | Filter and export events, inspect alarms and create incidents |
| Updated | [frontend/src/app/asset-graph/page.tsx](../frontend/src/app/asset-graph/page.tsx) | Render graph and twin layers with equipment detail |
| Updated | [frontend/src/app/bad-actors/page.tsx](../frontend/src/app/bad-actors/page.tsx) | Show recurrence evidence and exports |
| Updated | [frontend/src/app/copilot/page.tsx](../frontend/src/app/copilot/page.tsx) | Show citation history and collect feedback |
| Added | [frontend/src/app/error.tsx](../frontend/src/app/error.tsx) | Provide route-level recovery |
| Updated | [frontend/src/app/floods/page.tsx](../frontend/src/app/floods/page.tsx) | Expose flood details and drill-downs |
| Updated | [frontend/src/app/globals.css](../frontend/src/app/globals.css) | Style responsive controls, print and reduced motion |
| Added | [frontend/src/app/handover/page.tsx](../frontend/src/app/handover/page.tsx) | Generate and independently approve stored shift snapshots |
| Added | [frontend/src/app/incidents/page.tsx](../frontend/src/app/incidents/page.tsx) | Open and investigate incidents and edit their state |
| Updated | [frontend/src/app/layout.tsx](../frontend/src/app/layout.tsx) | Connect protected routes to the workspace layout |
| Added | [frontend/src/app/loading.tsx](../frontend/src/app/loading.tsx) | Show a pending navigation state |
| Updated | [frontend/src/app/models/page.tsx](../frontend/src/app/models/page.tsx) | Render model diagnostics and deployment limits |
| Added | [frontend/src/app/notifications/page.tsx](../frontend/src/app/notifications/page.tsx) | Present per-user read state and category controls |
| Updated | [frontend/src/app/page.tsx](../frontend/src/app/page.tsx) | Display period metrics, workload and recent records |
| Updated | [frontend/src/app/predictions/page.tsx](../frontend/src/app/predictions/page.tsx) | Separate historical patterns, equipment review and experimental rankings |
| Updated | [frontend/src/app/rationalization/page.tsx](../frontend/src/app/rationalization/page.tsx) | Restrict proposals and decisions by user |
| Updated | [frontend/src/app/replay/page.tsx](../frontend/src/app/replay/page.tsx) | Compare historical scenarios with playback |
| Updated | [frontend/src/app/reports/page.tsx](../frontend/src/app/reports/page.tsx) | Scope printable reports and CSV exports |
| Updated | [frontend/src/app/settings/page.tsx](../frontend/src/app/settings/page.tsx) | Manage accounts, site configuration, approved text and health |
| Added | [frontend/src/app/twin/page.tsx](../frontend/src/app/twin/page.tsx) | Select the equipment-focused graph view |
| Updated | [frontend/src/components/layout/AppShell.tsx](../frontend/src/components/layout/AppShell.tsx) | Coordinate navigation, stream, plant, period and error recovery |
| Added | [frontend/src/components/layout/SessionGate.tsx](../frontend/src/components/layout/SessionGate.tsx) | Restore user sessions and handle sign-in and expiry |
| Updated | [frontend/src/components/ui/AnimatedCounter.tsx](../frontend/src/components/ui/AnimatedCounter.tsx) | Maintain animation state with a React ref |
| Added | [frontend/src/components/ui/Workspace.tsx](../frontend/src/components/ui/Workspace.tsx) | Share loading, empty and nested record views |
| Updated | [frontend/src/services/api.ts](../frontend/src/services/api.ts) | Centralize requests, credentials, timeouts, CSV and site selection |
| Updated | [frontend/src/types/plant.ts](../frontend/src/types/plant.ts) | Represent revised API payloads |
| Updated | [frontend/vitest.config.ts](../frontend/vitest.config.ts) | Separate component tests from browser tests and transform JSX with Oxc |
| Updated | [models/registry/registry.json](../models/registry/registry.json) | Record experiment status, provenance and artifact hashes |
| Updated | [reports/model_evaluation/chattering_comparison_report.json](../reports/model_evaluation/chattering_comparison_report.json) | Store validation and final test diagnostics |
| Added | [reports/model_evaluation/label_audit.json](../reports/model_evaluation/label_audit.json) | Measure generated labels and actual burst support |
| Updated | [reports/model_evaluation/markov_evaluation_report.json](../reports/model_evaluation/markov_evaluation_report.json) | Record future transition performance against persistence |
| Updated | [requirements.txt](../requirements.txt) | Install runtime and offline research dependencies |
| Updated | [src/evaluation/model_comparison.py](../src/evaluation/model_comparison.py) | Calibrate and compare candidates on chronological partitions |
| Updated | [src/evaluation/temporal_evaluation.py](../src/evaluation/temporal_evaluation.py) | Reject invalid thresholds and compute operator metrics |
| Updated | [src/features/chattering_features.py](../src/features/chattering_features.py) | Build site-specific, strictly earlier time-window features |
| Updated | [src/models/train_v2.py](../src/models/train_v2.py) | Run the label audit and research comparisons without publication |
| Updated | [src/sequence/markov_engine.py](../src/sequence/markov_engine.py) | Condition next events on supported historical context |
| Updated | [src/sequence/sequence_evaluator.py](../src/sequence/sequence_evaluator.py) | Evaluate future transitions and switches |
| Updated | [src/sequence/sequence_service.py](../src/sequence/sequence_service.py) | Return experimental sequence rankings and limitations |
| Added | [tests/benchmark_api.py](../tests/benchmark_api.py) | Measure isolated API read latency |
| Added | [tests/check_legacy_postgres.py](../tests/check_legacy_postgres.py) | Exercise legacy PostgreSQL conversion in disposable CI |
| Added | [tests/check_stream.py](../tests/check_stream.py) | Check ordered event recovery after disconnection |
| Updated | [tests/integration/test_backend_api_and_e2e.py](../tests/integration/test_backend_api_and_e2e.py) | Authenticate the existing integration workflow |
| Added | [tests/integration/test_platform.py](../tests/integration/test_platform.py) | Test site isolation, lifecycle, migrations, evidence and jobs |
| Added | [tests/unit/test_controls.py](../tests/unit/test_controls.py) | Test analytics boundaries, registry guards and threshold constraints |

## Additional files in the verification branch

| Status | File | Purpose |
| --- | --- | --- |
| Added | [database/alembic/versions/0002_site_controls.py](../database/alembic/versions/0002_site_controls.py) | Preserve site settings, model selections and job recovery state |
| Updated | [frontend/package-lock.json](../frontend/package-lock.json) | Lock linting, browser testing, patched Vitest and CSS dependencies |
| Added | [models/registry/markov_2.1.0.json](../models/registry/markov_2.1.0.json) | Experimental asset and shift-conditioned sequence artifact |
| Updated | [src/evaluation/calibration.py](../src/evaluation/calibration.py) | Apply consistent formatting to the calibration module |
| Updated | [src/evaluation/group_evaluation.py](../src/evaluation/group_evaluation.py) | Use only earlier training observations for grouped validation |
