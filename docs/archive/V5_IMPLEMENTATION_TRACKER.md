# V5 Implementation Tracker

Last updated: 2026-12-13.

Status values: NOT_STARTED, READY, IN_PROGRESS, IMPLEMENTED, IN_REVIEW, TESTED,
VERIFIED, BLOCKED. A task is VERIFIED only with code plus passing tests or
measured evidence recorded here.

## Repository management

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| DR-001 | Reconcile and remove overlapping branches | VERIFIED (deletion pending approval) | `docs/BRANCH_CONSOLIDATION_REPORT.md`; no unique commits except the two carried over |
| DR-002 | Main branch protection | BLOCKED | `gh` not installed; no GitHub token in the environment |
| DR-032 | Paperclip control plane | BLOCKED | Needs owner approval, reviewed release and WSL2 |

## Machine learning

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| DR-003 | Receipt-time leakage in training features | VERIFIED | cutoff filter in `prediction_service.py`; `tests/unit/test_receipt_time_leakage.py` |
| DR-004 | Recover and validate the SAGD workbook | VERIFIED | workbook found and loaded; digest in `reports/sagd_retraining/dataset_manifest.json` |
| DR-005 | Historical freshness uses the cutoff | VERIFIED | `predict_chattering_for_tag`; `tests/unit/test_historical_freshness.py` (2 tests) |
| DR-034 | Model registry and promotion gate | PARTIALLY_IMPLEMENTED | `sagd_chattering_classifier` 3.0.0 registered as EXPERIMENTAL with dataset and artifact digests |
| ML-1 | SAGD retraining | TESTED | `src/models/train_sagd_chattering.py`; report in `docs/SAGD_RETRAINING_REPORT.md` |
| ML-2 | 90% recall objective | TESTED (not met) | every model returned `NO_ACCEPTABLE_THRESHOLD` on validation |
| ML-3 | Future-outcome labels for chattering | NOT_STARTED | synthetic repeat flag still not used as a forecast target |

## Backend correctness

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| DR-006 | Centralised alarm policy | PARTIALLY_IMPLEMENTED | `backend/services/alarm_policy.py` holds window and threshold defaults; the `policies` table still holds site values |
| DR-009 | Threshold-crossing notifications | VERIFIED | `crossed_threshold` used for chattering and flood notices; `tests/unit/test_alarm_policy.py` |
| DR-010 | Unverified feedback is not model drift | VERIFIED | `model_status` in `prediction_service.py`; `tests/unit/test_model_monitoring.py` |
| DR-011 | Repeated artifact hashing | VERIFIED | `file_digest` cache keyed by path, size and mtime |
| DR-035 (brief DR-007) | Canonical alarm identity with separate activation instances | TESTED on SQLite; PostgreSQL run not executed here | `backend/services/alarm_lifecycle.py`; table `alarm_instances` in `backend/core/models.py` and migration `0004_alarm_instances`; legacy events are backfilled |
| DR-036 (brief DR-008) | Acknowledgement targets only the current uncleared activation | TESTED on SQLite; PostgreSQL run not executed here | guarded update on `alarm_instances` in `backend/api/routes/alarms.py`; `tests/integration/test_alarm_lifecycle.py` covers duplicate acknowledgement, reactivation, cleared activation, reused tag and cross-site access |
| DR-012 | In-process report jobs | NOT_STARTED | |
| DR-013 | PostgreSQL row-level security | NOT_STARTED | |
| DR-014 | Restricted database roles | NOT_STARTED | |
| DR-015 | Backup restoration | NOT_STARTED | |
| DR-017 | Historical replay cap | NOT_STARTED | |
| DR-018 | Real shift calendars | NOT_STARTED | |

## Security and reliability

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| DR-016 | Blocking Python security audit | IMPLEMENTED (CI unverified) | `pip-audit --local` no longer has `continue-on-error`; local run exits 0 |
| DR-031 | Aggregated observability | NOT_STARTED | |
| DR-033 | Optional provider integrations | NOT_STARTED | |

## Product intelligence

| ID | Requirement | Status |
|---|---|---|
| DR-019 | Data Quality Center | NOT_STARTED |
| DR-020 | Incident fingerprinting | NOT_STARTED |
| DR-021 | Alarm episode intelligence | NOT_STARTED |
| DR-022 | Evidence explorer | NOT_STARTED |
| DR-023 | AI copilot retrieval | NOT_STARTED |
| DR-024 | Workload intelligence | NOT_STARTED |
| DR-025 | Business value dashboard | NOT_STARTED |
| DR-026 | Plant memory graph | NOT_STARTED |
| DR-027 | Digital twin playback | NOT_STARTED |

## Product quality

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| DR-028 | Cross-browser verification | PARTIALLY_IMPLEMENTED | Playwright project has Chromium only; not run this session |
| DR-029 | Accessibility verification | NOT_STARTED | |
| DR-030 | Industrial-scale benchmarks | NOT_STARTED | |

## Test baseline

Backend and ML suites as run in this session:

```bash
python -m pytest tests/test_temporal_features.py tests/unit tests/integration
```

Frontend: `npm run lint`, `npm run typecheck`, `npm test`, `npm run build`.

Results are recorded in the final session report and in
`docs/IMPLEMENTATION_REPORT.md`.
