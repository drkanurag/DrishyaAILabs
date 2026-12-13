# V4.1 implementation tracker

Working branch: `feat/drishya-v4-integration`.
Baseline commit at inspection: `8cb20be` (clean working tree).

Status values: DONE (implemented and checked), IN_PROGRESS, BLOCKED, PENDING.
A status of DONE needs actual test output or a passed build. A UI change that
was not opened in a browser is not called verified.

| ID | Requirement | Priority | Status | Evidence or blocker |
| --- | --- | --- | --- | --- |
| DR-001 | Mobile layout correctness | P0 | IN_PROGRESS | Added `.dashboard-grid`, `.responsive-table`, `.responsive-text`; chart uses `min-w-0` and `ResponsiveContainer minWidth={0}`; e2e loops widths 320–1440. Lint, typecheck, build pass. Playwright not run (needs the full Compose stack). |
| DR-002 | Historical receipt-time leakage | P0 | DONE | Query now excludes `received_at > cutoff`; shared feature builder filters late arrivals. 22 targeted tests pass, including 3 new regression tests. |
| DR-003 | Main branch protection | P0 | BLOCKED | No GitHub admin credentials in this environment; `gh` is not installed. |
| DR-004 | Centralized alarm policies | P1 | PENDING | — |
| DR-005 | Alarm lifecycle correctness | P1 | PENDING | — |
| DR-006 | Verified model monitoring | P1 | PENDING | — |
| DR-007 | Model artifact optimization | P1 | PENDING | — |
| DR-008 | PostgreSQL RLS | P1 | PENDING | — |
| DR-009 | Restricted database roles | P1 | PENDING | — |
| DR-010 | Durable background workers | P1 | PENDING | — |
| DR-011 | Backup and restoration | P1 | PENDING | — |
| DR-012 | Blocking security scans | P1 | PENDING | `pip-audit` is `continue-on-error` in CI. Changing it needs a clean audit first. |
| DR-013 | Data Quality Center | P1 | PENDING | — |
| DR-014 | Incident Fingerprinting | P1 | PENDING | — |
| DR-015 | Alarm Episode Intelligence | P1 | PENDING | — |
| DR-016 | Evidence Explorer | P1 | PENDING | — |
| DR-017 | AI Copilot enhancements | P1 | PENDING | — |
| DR-018 | Shift calendars | P1 | PENDING | — |
| DR-019 | Historical replay pagination | P2 | PENDING | Replay is capped at 500 events. |
| DR-020 | Workload Intelligence | P2 | PENDING | — |
| DR-021 | Alarm Fatigue Heatmap | P2 | PENDING | — |
| DR-022 | Business Value Dashboard | P2 | PENDING | — |
| DR-023 | Plant Memory Graph | P2 | PENDING | — |
| DR-024 | Digital Twin timeline | P2 | PENDING | — |
| DR-025 | Dashboard customization | P2 | PENDING | — |
| DR-026 | Accessibility | P2 | PENDING | — |
| DR-027 | Cross-browser testing | P2 | PENDING | e2e uses Chromium only. |
| DR-028 | Industrial-scale benchmarks | P2 | PENDING | Benchmarks use small fixtures. |
| DR-029 | Aggregated observability | P2 | PENDING | — |
| DR-030 | ML dataset improvement | P2 | PENDING | — |
| DR-031 | API contract verification | P1 | DONE (existing) | CI regenerates OpenAPI and TypeScript types and fails on a diff. |
| DR-032 | SSE multi-worker reliability | P1 | PENDING | — |
| DR-033 | Free resource evaluation | P1 | DONE | `docs/FREE_RESOURCE_EVALUATION.md`. |
| DR-034 | Optional provider integration | P2 | PENDING | Disabled by default. |
| DR-035 | What-if simulation improvements | P2 | PENDING | — |
| DR-036 | Industrial adapter readiness | P2 | PENDING | — |
| DR-037 | Documentation and release review | P1 | IN_PROGRESS | Reference, evaluation and instruction documents added. |

## Coordination rules

- One active writer per overlapping file group.
- No competing migrations or API contracts.
- Every integrated diff gets an independent review.
- `main` is not modified directly.

## Task handoff format

```yaml
requirement_id: DR-002
status: DONE
base_commit: 8cb20be
implementation_commit: <pending commit>
modified_files:
  - backend/services/prediction_service.py
  - src/features/chattering_features.py
  - tests/unit/test_receipt_time_leakage.py
tests_executed:
  - python -m pytest tests/unit/test_receipt_time_leakage.py tests/test_temporal_features.py tests/unit -q
test_results:
  - 22 passed
remaining_blockers: []
next_action: Independent review
```
