# Engineering Improvement Log

Branch: `feat/pr10-e2e-upgrade`
Local verification environment: **Python 3.13.9, pandas 2.2.3, numpy 2.1.3, scikit-learn 1.7.2, argon2-cffi 21.3.0, PostgreSQL/Docker daemon unavailable locally**.

---

## Round 2 Summary (commit `0ececf3`)

| # | Issue | Status | Action & Evidence |
| --- | --- | --- | --- |
| 1 | Chattering classifier has no signal | **fixed** | `label_forward_chattering()`, `generate_bursty_synthetic_alarm_data()`, `compute_chattering_baselines()`, `assert_beats_baselines()`. Operational classifier stays disabled. |
| 2 | Fabricated hierarchy in `train_v2.py` | **fixed** | `HIERARCHY_PROVENANCE` warning + audit field + `docs/ML_MODEL_CARD.md` disclosure. |
| 3 | Markov model ties persistence | **fixed** | Exact two-sided McNemar sign test (`144/999` vs `144/999`, discordant `125` vs `125`, `p = 1.0`). |
| 4 | Cleaning step appears to do nothing | **fixed** | `clean_alarm_data_with_report()` + `notebooks/01_data_cleaning.py` JSON report. |
| 5 | Reproducibility from a clean clone | **fixed** | `tests/test_sagd_pipeline.py` skips cleanly via `resolve_workbook_path()` when licensed `.xlsx` is absent. |
| 6 | Binary model files & `joblib.load` | **fixed (code) / deferred (LFS)** | `src/model_loader.py::load_verified_joblib()` enforces containment + SHA-256. Moving binaries to Git LFS/releases requires history rewriting/force-push (needs owner approval). |
| 7 | Unauthenticated `services/` gateway | **fixed** | `services/auth.py::require_legacy_service_token()` (`503` unset / `401` invalid). |
| 8 | `resolve_actor` per-site loop | **verified intentional + cleaned** | Required under PostgreSQL `FORCE ROW LEVEL SECURITY` on `site_controls`; removed dead unscoped `LEFT JOIN`. |
| 9 | Random `AUTH_SECRET` fallback | **fixed** | `Settings.validate()` requires `AUTH_SECRET` unless `TEST` or `DRISHYA_ALLOW_EPHEMERAL_SECRET=1`. |
| 10 | Legacy PBKDF2 password hashes | **already handled + counter** | Rehashes to Argon2id on login; added `LEGACY_PBKDF2_VERIFICATIONS` counter (`2027-06-30` target removal). |
| 11 | Dynamic SQL in `historical.py` / `events.py` | **verified safe + test** | Allow-list validation + `:pN` binding; regression test added. |
| 12 | Four overlapping layers | **fixed (decision documented)** | Keep/Merge/Retire table in `docs/ARCHITECTURE.md`. |
| 13 | Three schema sources | **already handled** | `init_database()` runs `alembic.command.upgrade(config, "head")`; legacy SQL is upgrade-rehearsal only. |
| 14 | Main integration suite on PostgreSQL in CI | **deferred** | Existing `tmp_path` SQLite fixtures require refactoring; production-mode migration check added to `lifecycle-postgres`. |
| 15 | Dependencies & Docker consistency | **fixed** | Split pinned `requirements-runtime.txt` / `requirements-research.txt`; root `Dockerfile` uses `python:3.12-slim` non-root `USER drishya`. |
| 16 | CI lint, security, coverage, typing scope | **partially fixed** | `ruff check` covers `backend database src services app tests` (0 errors); `bandit -r src services app -lll` added to CI (not installed locally). `mypy` baseline on `backend/core backend/services` found 24 pre-existing errors in 4/13 files (deferred until annotated). |
| 17 | Frontend page test coverage | **fixed** | Loading/empty/error states + Vitest suites for Predictions, Models, Floods, Bad Actors. |
| 18 | Documentation sprawl | **fixed** | 6 historical reports moved to `docs/archive/` with `README.md`. |
| 19 | `.gitignore` & `AGENTS.md` leftovers | **fixed** | Removed `MovieStars/` / `DrishyaAILabs/`; trimmed external repo links. |

---

## Round 3 Fixes (on top of `0ececf3`)

| # | Item | Commit | Status | Evidence |
| --- | --- | --- | --- | --- |
| 1 | Verified model loader rejected 3/4 committed models | `ca3fee7` | **fixed** | Moved `external_severity_model.joblib` & `alarm_type_model.joblib` into `models/registry/`, registered SHA-256 for `alarm_type_classifier` (`RETIRED`), retired `best_model.joblib` (rejected by loader), pointed `resolve_project_paths()["model"]` at `chattering_pit_v2.joblib`. `tests/unit/test_model_paths.py`: **5 passed**. |
| 2 | `clean_alarm_data_with_report` pandas 3.x compatibility & backend pinning | `e793298` | **fixed** | Checked `.isna()` before `astype(str)` (handles nullable `StringDtype` / `pd.NA`). Pointed `docker/Dockerfile.backend` at pinned `requirements-runtime.txt` (includes `pandas==2.2.3`, `openpyxl==3.1.5`) and synced `docker/runtime.txt`. `test_engineering_improvements.py`: **3/3 passed**. |
| 3 | Evaluate candidates on bursty forward 3-in-30m target | `61e9718` | **fixed** | Added `run_bursty_simulation_evaluation()` invoking `assert_beats_baselines()`. Measured result (`SIMULATION_ONLY`, 790 rows): `random_forest` PR-AUC `0.3812` vs `0.1441`/`0.1076`, recall `47.1%` (< 90% release gate); `promotion_allowed: false`. Written to `reports/model_evaluation/bursty_simulation_report.json` & `docs/ML_MODEL_CARD.md`. `test_bursty_evaluation.py`: **1 passed**. |
| 4 | Backend pinning / `openpyxl` / `argon2-cffi` | `e793298` | **fixed (pinning) / noted (`argon2-cffi`)** | `docker/Dockerfile.backend` & `docker/runtime.txt` pinned with `openpyxl==3.1.5`. `argon2-cffi==21.3.0` retained and verified with existing Argon2id + PBKDF2 tests; version bump deferred until tested on CI Python 3.12. |
| 5 | `docker-compose.yml` `migrate` omits `REDIS_URL` | `4580c3e` + CI commit | **fixed** | Added `REDIS_URL: ${REDIS_URL:-redis://redis:6379/0}` to `migrate`; added `lifecycle-postgres` production-mode migration step in `.github/workflows/ci.yml`. `test_compose_production_config.py`: **2 passed**. |
| 6 | Finding 03: tag history keyed without asset | `be6064c` | **fixed** | Keyed tag history by `(site_id, 0, (asset_id, tag_name))` in `src/features/chattering_features.py`. `test_reused_tag_isolation.py` + `test_temporal_features.py` + `test_receipt_time_leakage.py`: **6 passed**. |
| 7 | Finding 06: expired final-attempt RUNNING import job | `d10dd34` | **fixed** | Added claim-fenced `sweep_expired_final_attempts()` invoked by `_claim()`. `test_dataset_jobs_sweep.py`: **1 passed**. |
| 8 | Finding 17: 99 fixed thresholds in `train_sagd_chattering.py` | `fb43fb4` | **fixed** | Switched to distinct finite score boundaries (`np.unique(probs[np.isfinite(probs)])`). `test_sagd_threshold_selection.py`: **6 passed**. |
| 9 | Remaining review findings (`01`–`22`) | see table below | **fixed / deferred** | Findings `01`, `02`, `03`, `04`, `06`, `07`, `10`, `16`, `17`, `22` fixed with targeted tests; remaining items documented honestly below. |
| 10 | CI PostgreSQL / `bandit` / `mypy` / LFS decision | CI commit | **partially fixed** | Added `bandit -r src services app -lll` & production-mode PG migration check to CI. Full PG suite refactor (`#14`), `mypy` annotation cleanup (24 errors in 4/13 files), and Git LFS migration (`#6`, needs owner approval) remain deferred. |
| 11 | Record environment next to every test count | this doc | **fixed** | Recorded Python/pandas/PG availability for every count below. |
| 12 | Pull request from `feat/pr10-e2e-upgrade` → `main` | — | **ready for owner** | `gh` CLI is not installed locally; branch is pushed and ready for PR creation in GitHub UI. |

---

## `reports/PROJECT_REVIEW_2026-12-19.md` Findings Status

| ID | Status | Evidence / Rationale |
| --- | --- | --- |
| 01 | **fixed** | `docker/Dockerfile.backend` installs pinned `requirements-runtime.txt` including `openpyxl==3.1.5` (`e793298`). Live Docker image build not executed locally (daemon offline). |
| 02 | **fixed** | `REDIS_URL` added to `docker-compose.yml` `migrate` (`4580c3e`) + CI production-mode `init_database()` check. |
| 03 | **fixed** | Tag history keyed by `(site_id, asset_id, tag_name)` (`be6064c`). |
| 04 | **fixed** | `floods/page.tsx` decouples `getFloods` and `getOverview`, never displays zero floods on error (`020344a`, `floods.test.tsx`: **4 passed**). |
| 05 | **deferred** | Stale preview race in `data-health/page.tsx` requires preview-token wiring and dedicated async Vitest test. |
| 06 | **fixed** | `sweep_expired_final_attempts()` atomically fails expired final-attempt `RUNNING` jobs (`d10dd34`). |
| 07 | **fixed** | `build_point_in_time_matrix()` holds late `received_at` events in a min-heap (`823fd82`). |
| 08 | **deferred** | Offline `src/sagd_markov.py` in-sample labeling & chronological holdout split deferred. |
| 09 | **deferred** | SQLite vs PostgreSQL ISO week-year parity (`_bucket`) deferred until tested against both engines. |
| 10 | **fixed** | `historical_analytics.floods()` scopes `duplicate_sensitivity` strictly to `[start, end)` (`464224e`). |
| 11 | **deferred** | Deep-link `event_id` drawer loading on `alarms/page.tsx` deferred. |
| 12 | **deferred** | Operator Queue UI controls/schema alignment deferred. |
| 13 | **deferred** | Upload fetch timeout/abort propagation in `api.ts` deferred. |
| 14 | **deferred** | Moving upload archive validation off the FastAPI event loop (`run_in_threadpool`) deferred. |
| 15 | **deferred** | Queued import provenance basename & matched sheet names deferred. |
| 16 | **fixed** | `validate_markov_matrices()` rejects non-finite, out-of-range probabilities, non-integer/negative counts, and duplicate labels in both `sagd_data.py` and `sequence_pipeline.py` (`818fce6`). |
| 17 | **fixed** | `select_threshold()` evaluates distinct finite score boundaries (`fb43fb4`). |
| 18 | **deferred** | Shell script `set -eo pipefail` / isolated container names in `scripts/verify_v52_*.sh` deferred. |
| 19 | **deferred** | Naming clarification for V2 research-only `select_operational_threshold()` deferred. |
| 20 | **deferred** | Legacy Streamlit `app/sagd_dashboard.py` radio navigation cleanup deferred (layer marked retired in `docs/ARCHITECTURE.md`). |
| 21 | **deferred** | README engineer vs administrator upload wording update deferred. |
| 22 | **fixed** | `ruff format --check backend database` passes (35 files formatted). |

---

## Test Counts with Environment Metadata

| Suite | Environment | Result |
| --- | --- | --- |
| Round 2 baseline (`tests/unit`, `tests/integration`, `tests/test_temporal_features.py`) | Python 3.13.9, pandas 2.2.3, no local PostgreSQL | **114 passed, 15 skipped** (439.21s) |
| Round 2 after (`tests/unit`, `tests/integration`, `tests/test_temporal_features.py`) | Python 3.13.9, pandas 2.2.3, no local PostgreSQL | **125 passed, 15 skipped** (369.04s) |
| Round 3 unit + temporal + SAGD (`tests/unit`, `tests/test_temporal_features.py`, `tests/test_sagd_pipeline.py`) | Python 3.13.9, pandas 2.2.3, no local PostgreSQL, no licensed `.xlsx` | **79 passed, 8 skipped** (6.37s) |
| Clean-clone SAGD (`tests/test_sagd_pipeline.py`) | Python 3.13.9, no licensed `.xlsx` | **8 skipped cleanly** |
| Frontend Vitest (`npm test -- --run`) | Node (local Windows), Vitest 4.1.12 | **11 files, 30 passed** (`LINT=0`, `TYPECHECK=0`) |
| Ruff (`ruff format --check backend database` & `ruff check backend database src services app tests --select F,E9`) | Ruff 0.12.0 | **0 errors** (35 files formatted) |
| Mypy (`--explicit-package-bases --ignore-missing-imports backend/core backend/services`) | mypy 1.17.1 | 24 pre-existing errors in 4/13 files |

---

## Round 4 Fixes (on top of `027d7a1`)

Local environment: **Python 3.13.9, pandas 2.2.3, numpy 2.1.3, scikit-learn 1.7.2, argon2-cffi 21.3.0, Docker/PostgreSQL 16 daemon unavailable locally, no licensed `.xlsx` locally**.

| # | Item | Commit | Status | Evidence |
| --- | --- | --- | --- | --- |
| 1 | Docker build + live `openpyxl` import + prod-mode `migrate` | — | **blocked locally** | Docker Desktop Linux engine pipe unavailable locally (`DOCKER_EXIT=1`); **do not mark Findings 01 and 02 runtime-verified** until GitHub Actions CI passes on Linux/Docker. |
| 2 | Frontend `lint` + `build` + PG16 lifecycle suite | — | **partial** | Frontend `eslint src` → `0`, `next build` → **`0` (24/24 static routes)**, `tsc --noEmit` → `0`. `test_alarm_lifecycle_postgres.py` requires running PostgreSQL 16 (covered in CI). |
| 3 | 20-seed bursty simulation + bootstrap 95% CIs + lower-CI gate | `451653b` | **fixed** | `run_bursty_multiseed_evaluation()` across **20 seeds / 44,300 events / 8,867 test events / 618 test positives**: RF PR-AUC **`0.3177` [0.2733, 0.3598]** vs persistence `0.0935` [0.0819, 0.1042] / tag-freq `0.0698` [0.0597, 0.0799]. Added `bootstrap_ci()` and `assert_lower_ci_beats_baselines()`. `promotion_allowed: false`. |
| 4 | Fix `equipment_holdout_roc_auc: null` & explain `persistence_rule` collapse | `451653b` | **fixed** | Changed lookup from `mean_roc_auc` to `oof_roc_auc`: 20-seed mean **`0.7227` [0.6997, 0.7437]**. Documented `persistence_rule` zero-TP prevalence collapse (`83 TP / 279 FP` across 20 seeds). |
| 5 | Precision–recall & threshold trade-off table | `451653b` | **fixed** | Added 8-threshold table (`0.05`–`0.50`) in `docs/ML_MODEL_CARD.md`; **no threshold satisfies both ≥90% recall and ≥70% specificity**. |
| 6 | Finding 05 (stale preview race) | `28a7594` | **fixed** | Bound preview to `(siteId, file.name, file.size, file.lastModified, version, replace)` in `data-health/page.tsx`. `data_health.test.tsx`: **2 passed** (including delayed A/B race). |
| 7 | Finding 08 (Markov in-sample labeling) | — | **deferred** | `src/sagd_markov.py` chronological holdout/tie-policy refactor deferred. |
| 8 | Finding 09 (SQLite ISO week-year parity) | `de769bb` | **fixed (SQLite verified)** | Implemented ISO 8601 Thursday-shift week calculation in `historical_analytics._bucket()`. `test_iso_week_bucket.py`: **9 passed** (including `2020-W53` & `2024-12-30` → `2025-W01`). PostgreSQL side uses `IYYY-"W"IW` (untested locally, daemon offline). |
| 9 | Findings 11, 12, 13 | `28a7594` (13) | **13 fixed / 11, 12 deferred** | Finding 13: added bounded 60s timeout + `AbortSignal` propagation to `api.uploadDataset`. Findings 11 (`alarms` deep-link drawer) & 12 (Operator Queue contract alignment) deferred. |
| 10 | Findings 14, 15 | `a49d78a` + `6256ab4` (14) | **14 fixed / 15 deferred** | Offloaded `_check_archive` and `Path(path).read_bytes` to `run_in_threadpool`. Finding 15 (queued import basename/sheet provenance) deferred. |
| 11 | Findings 18, 19, 20, 21 | `a7c4a58`, `8e0e23f`, `fd88581` | **18, 19, 21 fixed / 20 deferred** | `verify_v52_*.sh` now use `set -euo pipefail`, unique container names, and non-empty parity assertions (`a7c4a58`). `select_operational_threshold()` explicitly marked research-only (`8e0e23f`). README upload role corrected to **administrator** (`fd88581`). Legacy Streamlit nav (`20`) deferred (layer retired). |
| 12 | Delete unused root `.joblib` files | `342278e` | **fixed (partial)** | Removed unused `models/best_model.joblib` (32 MB). Kept `models/chattering_{decision_tree,logistic_regression,random_forest,xgboost}.joblib` because `tests/test_sagd_pipeline.py:71` and `src/sagd_chattering.py:487` actively reference them. |
| 13 | Full integration suite on PostgreSQL in CI | — | **deferred** | Largest refactor (SQLite `tmp_path` fixtures → engine-agnostic). |
| 14 | Fix 24 `mypy` errors in `backend/core`, `backend/services` | — | **deferred** | Baseline remains 24 pre-existing errors in 4/13 files (`mypy 1.17.1`). |
| 15 | Bump `argon2-cffi` from `21.3.0` | — | **deferred** | Requires Python 3.12 CI test verification; current pin passes all Argon2id & PBKDF2 tests. |
| 16 | Pull request `feat/pr10-e2e-upgrade` → `main` | — | **ready for owner** | `gh` CLI unavailable locally; branch pushed cleanly. |

## Round 4 Final Local Counts

| Suite | Environment | Result |
| --- | --- | --- |
| Round 3 unit + temporal + SAGD | Python 3.13.9, pandas 2.2.3, no local PG, no `.xlsx` | 79 passed, 8 skipped (6.37s) |
| **Round 4 unit + temporal + SAGD** | Python 3.13.9, pandas 2.2.3, no local PG, no `.xlsx` | **89 passed, 8 skipped** (34.04s, +10 tests) |
| Frontend `data_health.test.tsx` | Node, Vitest 4.1.12 | **2 passed** |
| Frontend `lint` / `typecheck` / `build` | Node, Next.js 15.5.29 | **`0` / `0` / `0` (24/24 static routes)** |
| Ruff (`format --check backend database`, `check backend database src services app tests --select F,E9`) | Ruff 0.12.0 | **`0` / `0`** (35 files formatted) |

---

## Round 5 Fixes (on top of `2be4e16`)

Independent review on `2be4e16` confirmed **153 passed, 25 skipped** (Python 3.13, pandas 2.2.3, SQLite) and **0 mismatches** on SQLite ISO weeks across 5,475 consecutive days (2015–2029).

| Item | Commit | Status | Evidence |
| --- | --- | --- | --- |
| Stricter lower-vs-upper 95% CI promotion gate | `b15579f` | **fixed** | `assert_lower_ci_beats_baselines()` now compares model `ci_low` against each baseline's `ci_high` (20-seed RF `0.2733` > best baseline upper CI `0.1042`; `promotion_allowed: false`). |
| Finding 20 (legacy Streamlit nav) | `9cc0ea5` | **fixed** | Removed 8 inert radio destinations in `app/sagd_dashboard.py`, added deprecation notice pointing to `frontend/`. |
| Finding 08 (Markov in-sample labeling) | `4a4ac6f` | **fixed** | Marked descriptive evaluations `IN_SAMPLE_DESCRIPTIVE_ONLY` and added `holdout_chronological_evaluation` with equal-timestamp tie boundary kept on train side. |
| Findings 11 & 12 (Alarms deep-link & Queue controls) | committed below | **fixed** | Reads `?event_id=` / `?event=` and fetches `/api/v1/events/{id}` for drawer; hides unsupported feed-only filters when `viewMode === "queue"`. |
| All 24 `mypy` errors in `backend/core` & `backend/services` | committed below | **fixed** | Added `FloodEpisode` `TypedDict` in `src/sagd_windows.py` and targeted annotations in `sagd_import.py`, `historical_analytics.py`, and `analytics.py`. `mypy --explicit-package-bases --ignore-missing-imports backend/core backend/services`: **Success: no issues found in 13 source files** (`MYPY_EXIT=0`). Enforced in CI (`ci.yml`). |

**Still deferred / requires CI or owner:** Docker build + live `openpyxl` import + PostgreSQL 16 tests (Findings 01, 02, PG ISO week side — requires GitHub Actions CI run), Finding 15 (queued import provenance), full PostgreSQL integration suite fixture refactor, `argon2-cffi` bump, Git history LFS rewrite (needs owner approval), and opening the PR into `main`.
