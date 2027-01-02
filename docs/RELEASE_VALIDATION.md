# Release Validation Status

This document summarizes verified results vs. open blockers for `feat/pr10-e2e-upgrade`. Do not represent the application as production-ready while any blocking item remains open.

## Resolved in This Pass

- Frontend dependency audit: upgraded `jsdom` to `31.3.0` (`parse5@8.1.1`); `npm audit --omit=dev --audit-level=high` and `npm audit --audit-level=high` both pass with `0` vulnerabilities.
- Python dependency manifests: upgraded `PyJWT==2.15.1` in `requirements-runtime.txt` and `docker/runtime.txt`; upgraded `streamlit==1.69.0`, `pillow==13.0.0`, and `pyarrow==23.0.1` in `requirements-research.txt`.
- CI workflow (`.github/workflows/ci.yml`): frontend audit steps remain blocking (no `continue-on-error`) and run after lint/typecheck/tests/build so independent results are always reported.
- Session & API reliability: added `contextGeneration`/`invalidateContext()`/`deactivate()` in `api.ts`, migrated `useData()` onto `useScopedResource()` with `refreshedAt`/`stale`/`refreshing`, replaced global non-401 page unmount in `AppShell.tsx` with a dismissible local banner, added `AbortController` + sequence-fenced site switching, and added dialog/keyboard a11y to Command Palette and mobile drawer.
- Operational & historical integrity: `/digital-twin` redirects to `/twin`; canonical graph tag IDs hashed with SHA-256; `markov()` returns `null` for zero-evidence rows plus `row_transition_counts`/`ties`; `/historical/data-quality` separates `active_revision` from `latest_import`; Floods/Repetition requests strip ignored tag/group/type/severity filters and label scope; Overview acknowledgement handles pending/conflict/uncertain outcomes; `prediction_service.get_drift_status()` derives `enabled` from registry `operational` flag (`MODEL_DISABLED`).
- Forward migration `0016_import_idempotency_and_rationalization_identity`: adds `idempotency_key`/`request_fingerprint` + unique `(site_id, user_id, idempotency_key)` constraint on `dataset_import_jobs`, plus canonical identity columns and `identity_status` (`LEGACY_UNRESOLVED` default) on `rationalization_requests`. Archive checks now enforce member count (`1000`) and duplicate ZIP entry rejection; `_fail_job()` checks `updated.rowcount == 1` before recording errors or audits.

## Open Blockers & Unverified Items

- **Docker / PostgreSQL 16 / Compose:** Local Docker Desktop daemon is unavailable in this workspace, so migration `0016`, forced RLS, restricted runtime role checks, and Compose deployment smoke tests must run in CI (`lifecycle-postgres` and `deployment` jobs).
- **CI runs:** Push/PR verification on the updated commit has not been executed (local-only changes; no git push performed).
- **ML validation:** `promotion_allowed` remains `false`. Legacy chattering diagnostic recall is `0.2105` (ROC-AUC `0.5088`), forward-looking evaluations are synthetic only, and no threshold meets both `recall >= 90%` and `specificity >= 70%`.
- **Spline GLB assets:** `frontend/public/models/twin/` has no exported GLB assets yet; procedural Three.js geometry is active. See [ASSET_PROVENANCE.md](./ASSET_PROVENANCE.md) and [assets.md](./assets.md).
