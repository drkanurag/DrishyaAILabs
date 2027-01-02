# Drishya Plant Intelligence — 2026-12-17 Review & Hardening Report

**Base Commit:** `04c86bd` (`feat/review-20261217-contract-fixes`)  
**Review Branch:** `feat/review-20261217-hardening`

## 1. P0 & P1 Findings Addressed

| Priority | Area | Root Cause | Fix Implemented |
|---|---|---|---|
| **P0** | Alarm Identity & Bad Actors | `get_bad_actors()` grouped current-window, previous-period SQL, closed-duration, and flood attribution by `tag_name` alone | Grouped by `IDENTITY_COLUMNS = ["tag_name", "asset_id", "console_id", "alarm_type"]` with normalized nullable keys (`_norm_id_part`) across Pandas and SQL, and added `affected_identities` to `compute_flood_windows()` (`backend/services/analytics.py`). |
| **P0** | What-If Simulation | Needed explicit verification of boundary delays, missing clearances, repeated `ACTIVE`, and `instance_id` scoping | Enforced chronological sorting (`kind="stable"`), `instance_id`-first grouping when available, and `delay.ge(0) & delay.lt(min_on_delay_seconds) & clear.notna()` (`backend/services/analytics.py`). |
| **P0** | Out-of-Order Alarm Lifecycle | Late `ACTIVE` events with no currently open activation could open a zombie live activation even when belonging to or preceding closed historical intervals | Added `_closed_instance_containing` and `_latest_closed_instance` checks in `derive_instance()` (`backend/services/alarm_lifecycle.py`) to attach matching historical intervals (`HISTORICAL_ACTIVE_MATCHED`) or reject zombie opens (`LATE_ACTIVE_BEFORE_OPEN`, `LATE_ACTIVE_AFTER_CLOSED`). |
| **P0** | Notification Deduplication & Outbox | Repeated `HIGH`/`CRITICAL` `ACTIVE` events created duplicate notifications; `CHATTERING` queried `tag_name` alone; no transactional outbox | Added `notification_key(site_id, category, instance_id)` SHA-256 deduplication with `ix_notifications_dedup` unique partial index, full-identity `CHATTERING` threshold query, and `notification_outbox` with `retry_delay()`, worker leases (`claim_outbox_batch`), and `DEAD_LETTER` transition (`database/schema_v1.py`, `backend/services/notifications.py`, `backend/services/ingestion.py`). |
| **P0** | PostgreSQL RLS & Auth Middleware | `get_conn()` did not bind transaction-local `app.site_id`; middleware buffered request bodies before auth; Redis rate-limit failures were unhandled | Added `0008_rls_outbox_and_indexes` enabling PostgreSQL RLS (`USING`/`WITH CHECK` on `current_setting('app.site_id', true)`), transaction-local `set_config` in `get_conn()`, auth/CSRF before body read, resilient local fallback on Redis outage, and structured `503` error handling (`backend/app/main.py`, `backend/core/database.py`). |
| **P1** | DB & SSE Scalability | `list_events` used offset pagination only; SSE revalidated auth every 3s | Added keyset cursor pagination `(occurred_at, event_id)` + `ix_events_site_time_id` (`backend/api/routes/events.py`, `backend/schemas/events.py`) and 30s periodic SSE auth revalidation. |
| **P1** | Model Registry Caching & Copilot | `get_model_registry()` re-parsed JSON on every call; Copilot lacked prompt-injection sanitization | Added `@lru_cache` file-fingerprint `read_json_cached` + defensive `copy.deepcopy` (`backend/services/prediction_service.py`) and `_sanitize_question` (`backend/services/copilot_service.py`). |
| **P1** | Frontend `Workspace.tsx` UX | `useData()` swallowed request failures (`.catch(() => {})`) without `AbortController` or retry | Added `AbortController`, `loading`, `error` state, `role="alert"` `ErrorBanner`, and Retry button (`frontend/src/components/ui/Workspace.tsx`), plus Vitest component tests (`frontend/src/__tests__/workspace.test.tsx`). |

## 2. Database Migration & Rollback
- **Migration:** `alembic/versions/0008_rls_outbox_and_indexes.py` (`revises = "0007_alarm_lifecycle_timestamps"`).
- **Rollback:** `alembic downgrade 0007_alarm_lifecycle_timestamps` drops RLS policies, disables RLS on site-scoped tables, and removes `notification_outbox` and `ix_notifications_dedup`.

## 3. Remaining Limitations & Environment Notes
- PostgreSQL-specific RLS execution, concurrent index creation, and `docker compose` E2E tests could not be executed in this local session because Docker Desktop is not running (`dockerDesktopLinuxEngine` unavailable); they remain validated by Alembic SQLite upgrade/downgrade tests and CI PostgreSQL jobs.
