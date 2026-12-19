# Project audit and repair prompts

## Scope

Reviewed the current working tree across API, security, database, import jobs, frontend, ML and deployment. This is a source review with local checks. PostgreSQL, Docker, browser E2E and industrial validation require separate verification. No application code was changed.

## Findings

### P1 — Late arrivals corrupt chronological feature history

In `src/features/chattering_features.py`, the delayed heap releases records in receipt order, then appends their occurrence timestamps to `History.times`. A late older event can follow a newer event. The history uses binary search and gap calculations that assume sorted timestamps.

With synthetic activations at 00:00 (received 00:20) and 00:10 (received 00:10), a 00:21 query returns a mean recurrence interval of -10 minutes and 21 minutes since the previous activation. The chronological answers are 10 and 11 minutes. Both batch and single-query paths share the error. Existing parity tests alone cannot establish correctness.

### P2 — Workbook queue writes still run synchronously inside an async route

`backend/api/routes/datasets.py` moves archive checking and file reads into a thread pool, but calls synchronous `get_conn`, `enqueue` and `record_audit` in the async handler. Slow database work can block the event loop. Latency impact was not benchmarked. Move the transaction into a thread-pool function and retain site scope and atomic audit recording.

### P2 — Historical Markov charts still display in-sample accuracy

`src/sagd_markov.py` computes a chronological holdout but passes `eval_chrono` and `eval_evap` to the charts. Those evaluations are explicitly marked in-sample in the returned report. Chart titles describing prediction accuracy can be misread. Label these charts as descriptive, or show separately computed holdout results where available. The holdout must use training-only probabilities and an explicit timestamp tie policy.

### P2 — Threshold selection has quadratic work

`src/models/train_sagd_chattering.py:select_threshold` evaluates full classification metrics for each unique probability. With N distinct scores this performs O(N²) work, including repeated ROC AUC calculations. This is a source-based performance risk, not a measured production slowdown. Use sorted cumulative confusion counts and preserve the current F1/specificity tie policy.

### P3 — Broader Python lint has seven findings

`ruff check backend src tests` reported one E401 in `src/models/train_v2.py`, five E402 imports in test scripts, and one E721 in `tests/unit/test_markov_matrix_validation.py`. Some imports intentionally follow environment/path setup. Review these individually before moving them. The narrower format check passed.

## Regression code to add

The following synthetic test exposes the late-arrival defect. Place it in a new unit test file.

```python
import pandas as pd
import pytest

from src.features.chattering_features import build_point_in_time_matrix


def test_late_arrival_preserves_occurrence_order():
    rows = [
        ("ACTIVE", "00:00:00", "00:20:00"),
        ("ACTIVE", "00:10:00", "00:10:00"),
        ("QUERY", "00:21:00", "00:21:00"),
    ]
    events = pd.DataFrame([
        dict(site_id="s", asset_id="a", console_id="c", tag_name="t",
             state=state, occurred_at=f"2025-01-01T{occurred}Z",
             received_at=f"2025-01-01T{received}Z")
        for state, occurred, received in rows
    ])
    result = build_point_in_time_matrix(events).iloc[-1]
    assert result["average_recurrence_interval"] == pytest.approx(10)
    assert result["minutes_since_previous"] == pytest.approx(11)
```

## Suggested code for moving the upload transaction

Adapt the following inside `backend/api/routes/datasets.py`. Call it through `run_in_threadpool` after archive validation and reading the payload. Keep the existing cleanup.

```python
def queue_import(actor, mode, version, replace, payload, filename):
    with get_conn(site_id=actor["site_id"]) as db:
        job = enqueue(
            db, site_id=actor["site_id"], user_id=actor["user_id"],
            mode=mode, version=version, replace_existing=replace,
            payload=payload, source_filename=safe_source_name(filename),
        )
        record_audit(
            db, actor["username"], actor["role"],
            "QUEUE_SAGD_DATASET_IMPORT", "dataset", job["job_id"],
            {"mode": mode, "version": version},
        )
    return job

# In upload(), after reading payload
job = await run_in_threadpool(
    queue_import, actor, mode, version, replace, payload, filename
)
```

## Copyable repair prompt

> Read AGENTS.md and reports/PROJECT_AUDIT_CURRENT.md. Verify each finding against the current revision. First add the synthetic late-arrival regression and fix chronological history for every cutoff without admitting records before receipt. Cover out-of-order clear events, tied timestamps and missing receipt times. Validate against an independent chronological reference. Next move the upload transaction off the event loop and test concurrent requests and rollback. Correct chart labels or use training-only holdout evaluations, then optimize threshold selection with parity tests for ties and class support. Resolve applicable lint findings without changing test initialization semantics. Run targeted and broader tests, inspect the diff, and document results and remaining blockers. Preserve site authorization, audit records and model release gates.

## Previous review

The earlier `reports/PROJECT_REVIEW_2026-12-19.md` lists 22 findings from a different snapshot. Several have corresponding fixes in the current source, including XLSX dependency support, migration Redis configuration, expired job sweeping and upload cancellation. Recheck its acceptance criteria before treating any remaining item as open. Shipping-image and PostgreSQL verification remain necessary.

## Local verification

Frontend lint, typecheck and Vitest passed (35 tests). Ruff formatting passed for backend and database. The broad Python pytest run was interrupted before completion after reaching approximately 68%; no full-suite pass is claimed. Docker, PostgreSQL and Playwright were not rerun. The synthetic late-arrival reproduction was executed locally.
