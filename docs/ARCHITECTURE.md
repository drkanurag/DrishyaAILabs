# Architecture and boundaries

The deployed path is the Next.js App Router, FastAPI and SQLAlchemy Core. The standalone legacy scripts and notebooks are offline research tools. They do not inherit FastAPI access controls.

```mermaid
flowchart TD
  U["Browser"] --> N["Next.js same-origin proxy"]
  N --> F["FastAPI middleware"]
  F --> R["Redis request limits"]
  F --> S["Session, membership and permission checks"]
  S --> W["Workflow services"]
  S --> I["Ingestion"]
  I --> P["Event, replay and notification transaction"]
  W --> D["Site-scoped SQL"]
  P --> D
  D --> Q["PostgreSQL or local SQLite"]
  Q --> T["SSE cursor reader"]
  T --> N
```

## Investigations

```mermaid
flowchart TD
  A["Question and selected site"] --> B["Match tags, asset IDs and terms"]
  B --> C["Retrieve registry links, events, incidents and approved excerpts"]
  C --> D{"Relevant evidence found?"}
  D -->|No| E["Insufficient evidence"]
  D -->|Yes| F["Rank and retain up to ten records"]
  F --> G{"Configured HTTPS selector?"}
  G -->|No| H["Return local excerpts"]
  G -->|Yes| I["Validate returned IDs against retrieved records"]
  I -->|Invalid or unavailable| H
  I -->|Valid| J["Selected excerpts"]
  J --> K["Persist investigation and evidence"]
  H --> K
```

Retrieval is lexical over the site's registry, 250 recent incidents, 500 document chunks and 500 recent events, with a check of the latest 100 relevant-category feedback records and an additional historical repeated-tag query. Document chunks contain up to 600 characters with a 50-character overlap. An ID match or a shared asset can be useful evidence without establishing causality. Check timestamps and context manually. A configured provider receives the question and excerpts. It returns `citation_ids` only. Before selection an optional HTTPS embedding service reranks lexical candidates with cosine similarity. Questions about shifts also search major events in the last 30 approved reports. No provider command is executed.

## Processing and scaling

The web client scopes calls to one plant. Switching plant remounts the workspace. Redis supplies counters when configured. The database holds stream order and historical rows. A subscriber starts at the site tail or replays after the supplied cursor in batches of 100. It rechecks authorization and sends heartbeats during quiet periods. Treat delivery as at least once and deduplicate by event ID.

Analytics and reports run on demand. The Handover screen submits a FastAPI background task. The database records its queued, running and terminal states. Each API process checks for abandoned work every ten seconds. A conditional claim grants a five-minute lease. Claims expire after interruption. Three attempts are allowed. A transaction checks ownership before publishing the report, notification and completion state. The report window ends at execution time. Event lists are paged, while window analytics still materialize data frames. The replay log needs retention planning. Request counters and subscriber counts are per worker. No independent scheduler, distributed analytical cache or historian service is running. The ML comparison command runs separately and writes research reports. It cannot activate a classifier.

## Layer Ownership Decision (Keep / Merge / Retire)

| Layer | Status | Rationale |
| --- | --- | --- |
| `frontend/` (Next.js) | **Keep (Primary UI)** | Active operator, historical, investigation, and admin web application with session auth, CSRF, site scoping, Vitest, and Playwright coverage. |
| `backend/` (FastAPI) | **Keep (Primary API)** | Single supported HTTP API, RBAC, PostgreSQL RLS context, Alembic-managed schema, background worker, and `backend/services/prediction_service.py`. |
| `src/` (Research library) | **Keep (Research only)** | Offline SAGD workbook parsing, feature engineering, calibration, sequence evaluation, and verified model loader (`src/model_loader.py`). Not exposed directly over HTTP. |
| `services/` (Gateway + 3 services) | **Retire / Deprecated** | Duplicate prediction path not wired into `docker-compose.yml`. Replaced by `backend/services/prediction_service.py`. Now fail-closed behind `DRISHYA_LEGACY_SERVICES_TOKEN` (`503` when unset, `401` on invalid token) and `load_verified_joblib()`. |
| `app/` (Streamlit scripts) | **Retire legacy views** | `app/app.py` (1,366 lines) and `app/external_app.py` duplicate features available in `frontend/`. Do not expose in production; `app/external_app.py` now uses `load_verified_joblib()`. |

## Schema Source of Truth

Alembic (`alembic/versions/0001`–head) is the single runtime schema source of truth. `backend/core/database.py::init_database()` executes `alembic.command.upgrade(config, "head")` under an advisory lock (PostgreSQL) or `BEGIN IMMEDIATE` (SQLite), then runs optional simulation seeding and runtime-role grants. `database/migrations/001_initial_schema.sql` and `database/schema_v1.py` exist strictly as legacy upgrade-rehearsal fixtures for CI (`tests/check_legacy_postgres.py`).

## Model Artifact Inventory & Verification

All `joblib` deserialization in `src/`, `services/`, and `app/` must go through `src/model_loader.py::load_verified_joblib()`, which enforces path containment under `models/registry/` and SHA-256 verification against `models/registry/registry.json` before loading.

- **Registry artifacts (`models/registry/`, ~16.4 MB):** `alarm_type_model.joblib` (10.58 MB), `external_severity_model.joblib` (4.20 MB, `RETIRED`), `chattering_pit_v2.joblib` (0.74 MB, `RETIRED`), `markov_sequence_v2.json` (0.62 MB, `EXPERIMENTAL`), `markov_2.1.0.json` (0.25 MB, `EXPERIMENTAL`), `sagd_chattering_3.0.0.joblib` (0.03 MB, `EXPERIMENTAL`), `registry.json` (0.01 MB).
- **Research root artifacts (`models/`, ~9.35 MB):** `chattering_random_forest.joblib` (8.95 MB), `chattering_xgboost.joblib` (0.35 MB), `chattering_decision_tree.joblib` (0.05 MB), `chattering_logistic_regression.joblib` (<0.01 MB), `next_alarm_markov.json` (<0.01 MB). `models/best_model.joblib` (32.04 MB) was removed in `342278e`. All 4 `sagd_research_*` `.joblib` files are recorded in `registry.json` as `RESEARCH_ONLY`. Moving binaries to Git LFS or release assets requires history rewriting (out of scope without explicit owner authorization).
