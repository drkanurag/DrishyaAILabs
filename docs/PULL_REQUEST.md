## Summary
Hardening, ML-validity, provenance, and real-infrastructure verification from the 2026-12-19 project review on `feat/pr10-e2e-upgrade`.

## What changed
- **Security & artifacts:** SHA-256 verified `joblib` loader (`src/model_loader.py`), registered all 4 research models (`scripts/register_research_models.py`), moved `external_severity_model.joblib` & `alarm_type_model.joblib` into `models/registry/`, removed unused `models/best_model.joblib` (32 MB), fail-closed token auth on deprecated `services/`, explicit `AUTH_SECRET` requirement outside `TEST`, PBKDF2 deprecation counter.
- **Imports & provenance (Finding 15):** Added `alembic/versions/0015_import_job_source_filename.py`, `backend/services/filenames.py::safe_source_name()`, real `workbook_sheet_names` + `sheet_mapping` in `source_metadata`, `run_in_threadpool` upload validation (Finding 14), expired final-attempt `RUNNING` sweep (Finding 06), stale preview race fix & 60s timeout/abort (Findings 05, 13).
- **Features & analytics:** Keyed tag history by `(site_id, asset_id, tag_name)` (Finding 03), min-heap `received_at` leakage guard in batch matrix (Finding 07), ISO 8601 week-year parity on SQLite & PostgreSQL 16 (Finding 09), selected-range flood duplicate counts (Finding 10), strict Markov probability/count validation (Finding 16).
- **ML evaluation:** Forward 3-in-30m target, 20-seed bursty simulation (**44,300** events, **618** test positives), bootstrap 95% CIs, stricter `ci_low > baseline.ci_high` promotion gate, fixed `oof_roc_auc`, 8-threshold precision–recall table, exact McNemar test on Markov v2.1.0 (`p = 1.0`), chronological holdout with train-invariance test (Finding 08), distinct score boundaries in `select_threshold()` (Finding 17).
- **CI, typing & UI:** Pinned `requirements-runtime.txt` == `docker/runtime.txt` (including `openpyxl==3.1.5`) verified by `test_runtime_pins.py`, aligned root `Dockerfile` to Python 3.12 non-root, fixed all 24 `mypy` errors (`backend/core`, `backend/services`) and enforced `mypy` in CI, expanded `ruff`/`bandit` scope, decoupled Floods page (Finding 04), deep-link `event_id` & queue-mode filter cleanup (Findings 11, 12), retired legacy Streamlit nav (Finding 20), added `tests/integration/conftest.py` + `test_pg_iso_week.py`.

## Evidence
| Suite | Environment | Result |
| --- | --- | --- |
| Docker Compose build, `openpyxl`, versions & role check | Docker `29.10.1`, Python `3.12` image, PG `16-alpine` | **All healthy**, `openpyxl 3.1.5`, `pandas 2.2.3`, `numpy 2.1.3`, `drishya_app\|f\|f` |
| PostgreSQL 16 lifecycle + ISO week + prod-mode migration | PG `16-alpine`, Python `3.13.9` | **20 passed** (`15` lifecycle + `5` ISO week) + `PROD_MODE_MIGRATION_OK` |
| Python unit, temporal & integration (SQLite) | Python `3.13.9`, pandas `2.2.3` | See `docs/IMPROVEMENT_LOG.md` |
| Frontend Vitest, lint, typecheck, build, `npm audit` | Node `v24.22.1`, Next.js `15.5.29` | **12 files / 34+ passed**, `0` lint/TS/build errors, **0 vulnerabilities** |
| Static analysis (`ruff`, `mypy`) | Ruff `0.12.0`, mypy `1.17.1` | **`0` errors** (`14` source files checked by mypy) |

Full log: `docs/IMPROVEMENT_LOG.md`

## Not done / needs the owner
- Converting remaining SQLite integration files to the new `db_urls` fixture in `tests/integration/conftest.py` (CI step is wired).
- `argon2-cffi` bump from `21.3.0` (deferred pending Python 3.12 CI test run).
- `pip-audit` & `bandit` local runs (`bandit` not installed locally; enforced in CI).
- Moving existing tracked `.joblib` binaries out of Git history (see `docs/MODEL_ARTIFACTS.md` — **owner approval required**, no history rewrite performed).

## Simulation notice
All ML results are **simulation only**. `promotion_allowed` is **`false`**.
