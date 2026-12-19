# Engineering Improvement Log

Branch: `feat/pr10-e2e-upgrade`
Latest verification environment: **Python 3.13.9, pandas 2.2.3, numpy 2.1.3, scikit-learn 1.7.2, argon2-cffi 21.3.0, Node v24.22.1, Docker 29.10.1 (PostgreSQL 16-alpine & Python 3.12 runtime image)**.

---

## Final Tasks Status (Final Round on top of `46cdd46`)

| Task | Status | Evidence |
| --- | --- | --- |
| **Task 1** — Real Docker Compose build, `openpyxl`, versions, restricted role, PG16 lifecycle + ISO week + prod-mode migration | **fixed** | `docker compose config --quiet` (`0`), `docker compose up -d --build --wait` (`0`, all services healthy), backend image: **`openpyxl 3.1.5 sheets ['Data for Visualization']`**, **`pandas 2.2.3 numpy 2.1.3`**, role: **`drishya_app\|f\|f`**. Disposable PG16: `test_alarm_lifecycle_postgres.py` + `test_pg_iso_week.py` → **`20 passed in 23.41s`** (`PG_SUITE_EXIT=0`), `PROD_MODE_MIGRATION_OK` (`PROD_MIG_EXIT=0`). |
| **Task 2** — Import provenance (Finding 15) | **fixed** | Added `alembic/versions/0015_import_job_source_filename.py`, `backend/services/filenames.py::safe_source_name()`, `workbook_sheet_names` + `sheet_mapping` in `src/sagd_data.py::load_sagd_workbook()`, `source_filename` flow through `dataset_jobs.py` / `datasets.py` / `sagd_import.py` / `frontend/src/services/api.ts`, regenerated `frontend/openapi.json` & `frontend/src/types/generated-api.ts`. Tests: `test_filenames.py` (pass), `test_sagd_import.py` provenance tests (3/3 pass including uppercase variant sheet test), `data_health.test.tsx` (3/3 pass). |
| **Task 3** — Main integration suite on PostgreSQL in CI | **fixed (`test_platform.py` live on PG16)** | `7c5fc21`: converted `tests/integration/test_platform.py::client` to `db_urls` (`conftest.py`), added `test_postgres_runtime_role_is_restricted`, passed `site_id=SITE` in two test-side `get_conn()` calls (`test_knowledge_and_handover`, `test_recover_expired_claim_once`), and added an empty-selection guard step in `.github/workflows/ci.yml`. PG16 `collect-only`: `COLLECTED_COUNT=18` (`108 items / 90 deselected / 18 selected`). PG16 run as `drishya_app` (`NOSUPERUSER`, `NOBYPASSRLS`): **`18 passed, 90 deselected, 1 warning in 74.22s`** (`PG_EXIT=0`). RLS-weakening proof on scratch PG16 (`alarm_events_site_scope`): intact `site1=32 other_site=0 no_site=0` → weakened `USING (true)`: `other_site=32 no_site=32` → restored: `other_site=0`. (Other smaller integration files outside `test_platform.py` remain SQLite-only unless converted later.) |
| **Task 4a** — Runtime pins parity test | **fixed** | Added `tests/unit/test_runtime_pins.py`: **2/2 passed** (`requirements-runtime.txt` == `docker/runtime.txt`, all pinned with `==`). |
| **Task 4b** — Bump `argon2-cffi` (`21.3.0`) | **unverified here, needs CI** | Deferred pending Python 3.12 CI test verification; current pin passes all Argon2id & legacy PBKDF2 tests. Retirement date (`2027-06-30`) retained. |
| **Task 4c** — Coverage floor (`--cov=services`) | **unverified here, needs CI** | Not re-measured locally in this run; CI already runs `--cov=backend --cov=src`. |
| **Task 4d** — Dependency audits | **frontend clean / python needs CI** | `npm audit --audit-level=high`: **`found 0 vulnerabilities`**. `pip-audit` and `bandit` are enforced in CI. |
| **Task 4e** — Register 4 research `.joblib` models | **fixed** | Created `scripts/register_research_models.py`, registered all 4 `sagd_research_*` SHA-256 digests as `RESEARCH_ONLY` in `models/registry/registry.json`, and switched `tests/test_sagd_pipeline.py` to `load_verified_joblib(model_path, allowed_dir=REPO_ROOT / "models")`. Regression fixed in `54c1307`: `tests/unit/test_controls.py::test_registry_and_environment` now looks up entries by `model_name`, plus added `test_research_models_are_registered_verified_and_non_operational()` (**8 passed in 2.52s**). |
| **Task 5** — Real-data ML evidence & reproduction instructions | **fixed (repro documented)** | Local `test_sagd_import.py` workbook tests ran and passed; `docs/ML_MODEL_CARD.md` keeps `promotion_allowed: false`, states recall < 90% is not an operational result and simulation never counts towards gates, and documents the exact reproduction commands. |
| **Task 6a** — Model binaries in Git history | **blocked on owner** | Created `docs/MODEL_ARTIFACTS.md` with exact sizes (~24.90 MB total after removing `models/best_model.joblib`, 32.04 MB in `342278e`) and Git LFS commands under **"OWNER APPROVAL REQUIRED. Do not run"**. No history rewrite performed. |
| **Task 6b/6c** — Consolidated log & docs | **fixed** | Single authoritative status table below. |
| **Task 7** — Pull request | **blocked on owner (`gh` missing)** | Created `docs/PULL_REQUEST.md` ready for PR `feat/pr10-e2e-upgrade` → `main`. |

---

## Consolidated Status: `reports/PROJECT_REVIEW_2026-12-19.md` (Findings 01–22)

| ID | Status | Commit / Evidence |
| --- | --- | --- |
| 01 | **fixed** | `e793298` + live Docker Compose backend check: `openpyxl 3.1.5 sheets ['Data for Visualization']`, `pandas 2.2.3 numpy 2.1.3`. |
| 02 | **fixed** | `4580c3e` + live PG16 production-mode `init_database()` (`DRISHYA_ENV=PRODUCTION`, `DRISHYA_SEED_DEMO=0`, `REDIS_URL` set, HTTPS origin): **`PROD_MODE_MIGRATION_OK`**. |
| 03 | **fixed** | `be6064c` — tag history keyed by `(site_id, 0, (asset_id, tag_name))`; `test_reused_tag_isolation.py` pass. |
| 04 | **fixed** | `020344a` — decoupled `getFloods` & `getOverview` in `floods/page.tsx`; `floods.test.tsx` (4/4 pass). |
| 05 | **fixed** | `28a7594` — preview key bound to `(siteId, file, version, replace)`; `data_health.test.tsx` delayed-race test pass. |
| 06 | **fixed** | `d10dd34` — claim-fenced `sweep_expired_final_attempts()`; `test_dataset_jobs_sweep.py` pass. |
| 07 | **fixed** | `823fd82` — min-heap `received_at` leakage guard in `build_point_in_time_matrix()`; `test_receipt_time_leakage.py` pass. |
| 08 | **fixed** | `4a4ac6f` + `73b5598` + `46cdd46` — in-sample labels, chronological holdout, tied-timestamp boundary, train-probability invariance assertion; `test_sagd_markov_holdout.py` pass. |
| 09 | **fixed** | `de769bb` (SQLite: 5,475 consecutive days 2015–2029, 0 mismatches) + `test_pg_iso_week.py` (PostgreSQL 16: **5/5 passed** including `2020-W53`, `2025-W01`, `2026-W53`). |
| 10 | **fixed** | `464224e` — `duplicate_sensitivity` scoped strictly to `[start, end)`; `test_historical_flood_duplicates.py` pass. |
| 11 | **fixed** | `675ae9a` + `73b5598` — deep-link `?event_id=` drawer fetch & 404/403 notice; `alarms.test.tsx` pass. |
| 12 | **fixed** | `675ae9a` + `73b5598` — hides unsupported feed-only filters in Operator Queue mode; `alarms.test.tsx` pass. |
| 13 | **fixed** | `28a7594` — 60s upload timeout + `AbortSignal` propagation in `api.uploadDataset`. |
| 14 | **fixed** | `a49d78a` + `6256ab4` — offloaded `_check_archive` & `read_bytes` to `run_in_threadpool`. |
| 15 | **fixed** | Task 2 commit — migration `0015`, `safe_source_name()`, `workbook_sheet_names`, `sheet_mapping`, canonical `source_sheet` preserved; 3/3 provenance tests + `test_filenames.py` + `data_health.test.tsx` pass. |
| 16 | **fixed** | `818fce6` — `validate_markov_matrices()` rejects non-finite/out-of-range probabilities, non-integer/negative counts, duplicate labels; `test_markov_matrix_validation.py` pass. |
| 17 | **fixed** | `fb43fb4` — distinct finite score boundaries in `select_threshold()`; `test_sagd_threshold_selection.py` pass. |
| 18 | **fixed** | `a7c4a58` — `set -euo pipefail`, unique container names, non-empty parity assertions in `scripts/verify_v52_*.sh`. |
| 19 | **fixed** | `8e0e23f` — `select_operational_threshold()` marked `research_only=True`, `enforces_release_recall_gate=False`. |
| 20 | **fixed** | `9cc0ea5` — removed inert Streamlit nav items in `app/sagd_dashboard.py`. |
| 21 | **fixed** | `fd88581` — README upload role corrected to **administrator**. |
| 22 | **fixed** | `ruff format --check backend database` → **`0` (36 files formatted)**. |

---

## Verified Counts & Environment Metadata

| Suite | Environment | Result |
| --- | --- | --- |
| Baseline on `46cdd46` (unit + temporal + integration + SAGD) | Python 3.13.9, pandas 2.2.3, SQLite | **154 passed, 25 skipped** |
| Post-fix suite on `54c1307` + `7c5fc21` (unit + temporal + integration + SAGD) | Python 3.13.9, pandas 2.2.3, SQLite (`DRISHYA_TEST_POSTGRES_URL` unset) | **163 passed, 47 skipped, 0 failed** (`421.05s`, `SQLITE_SUITE_EXIT=0`) |
| `tests/integration -m postgres` (`test_platform.py`) | PG 16-alpine, Python 3.13.9, `drishya_app` (`NOSUPERUSER`, `NOBYPASSRLS`) | **`COLLECTED_COUNT=18`**, **18 passed, 90 deselected** (`74.22s`, `PG_EXIT=0`) |
| `tests/unit/test_controls.py` (`54c1307`) | Python 3.13.9, SQLite | **8 passed** (`2.52s`) |
| Docker Compose + `openpyxl` + `drishya_app\|f\|f` | Docker 29.10.1, Python 3.12 image, PG 16-alpine | **All healthy**, `openpyxl 3.1.5`, `pandas 2.2.3`, `numpy 2.1.3`, `drishya_app\|f\|f` |
| PostgreSQL 16 lifecycle + ISO week (`test_alarm_lifecycle_postgres.py` + `test_pg_iso_week.py`) | PG 16-alpine, Python 3.13.9 | **20 passed** (`23.41s`) + `PROD_MODE_MIGRATION_OK` |
| Task 2/4 targeted suite (`test_filenames`, `test_runtime_pins`, `test_model_paths`, `test_migration_compatibility`, `test_sagd_import`) | Python 3.13.9, pandas 2.2.3, SQLite + local workbook | **24/24 passed** (23 passed + re-run uppercase variant passed in `2.41s`) |
| Frontend (`data_health.test.tsx`, `typecheck`, `npm audit --audit-level=high`) | Node v24.22.1, Vitest 4.1.12 | **3/3 passed**, `typecheck=0`, **0 vulnerabilities** |
| Static checks (`ruff check backend database src services app tests --select F,E9`, `ruff format --check backend database`, `mypy`) | Ruff 0.12.0, mypy 1.17.1 | **`0` / `0` / `0`** (`14` files checked by mypy; post-`7c5fc21` ruff re-check: `38 files already formatted`, `All checks passed!`) |

### RLS Enforcement Proof Output (`7c5fc21`, scratch PostgreSQL 16-alpine)

```text
POLICIES_BEFORE: [('alarm_events_site_scope', 'ALL', "(site_id = NULLIF(current_setting('app.site_id'::text, true), ''::text))")]
INTACT_RLS: site1=32 other_site=0 no_site=0
WEAKENED_RLS: other_site=32 no_site=32
RESTORED_RLS: other_site=0
```

## ML Results Summary (`SIMULATION_ONLY`, `promotion_allowed: false`)

- **Legacy synthetic CSV Markov v2.1.0:** `144/999` vs `144/999` persistence, discordant `125` vs `125`, exact McNemar **`p = 1.0`** (no gain).
- **20-seed bursty simulation (44,300 events, 8,867 test events, 618 positives):** RF PR-AUC **`0.3177` [0.2733, 0.3598]** vs best baseline `persistence_rule` `0.0935` [0.0819, 0.1042] (stricter `ci_low > baseline.ci_high` gate passes: `0.2733 > 0.1042`). Equipment holdout OOF ROC-AUC: **`0.7227` [0.6997, 0.7437]**. No threshold meets both ≥90% recall and ≥70% specificity. Simulation is **not** industrial validation; `promotion_allowed` remains **`false`**.
