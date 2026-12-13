# Drishya Intelligence 4.1 implementation tracker

## Starting point

- Verified `origin/main` at `1596663a6324abd517d245dac1ae95957f98a4ba`, the merge of pull request 4.
- Reproduced the reported workflow result by inspecting run `49117483101`. Backend and frontend jobs succeeded. Deployment failed in the browser workflow at the 390 px document-width assertion.
- Work is isolated on `feat/drishya-v4.1-reliability-intelligence`. Existing checkouts and uncommitted work are preserved.

## Release blockers

| Item | State | Evidence |
| --- | --- | --- |
| Diagnose and fix 390 px horizontal overflow | Complete | The overview's alarm table is 620 px wide. Its table container scrolls horizontally. Constrained the shell flex children and clipped root-level overflow. |
| Add responsive regression coverage and useful overflow diagnostics | Complete | The existing browser journey now reports viewport, root and offending elements on failure. A fresh 390 px Chrome journey passed. |
| Main branch protection | Blocked pending repository permissions | Inspect available repository settings before claiming protection. |
| Point in time receipt-time filtering | Complete for chattering history | Prediction lookup now excludes records received after its historical cutoff and uses stable timestamp and event ordering. A regression with 10:00 occurrence, 10:20 receipt and 10:10 cutoff passed. Other model training and evaluation ingestion paths still need a full point in time audit. |

## Reliability and product scope

| Area | State | Notes |
| --- | --- | --- |
| Canonical alarm policy | Not started | Consolidate recurrence and flood policy definitions only after mapping current callers. |
| Drift categories and registry | Not started | Separate input, prediction, label, calibration and artifact health. Preserve prior registry rows. |
| Durable background jobs | Not started | Evaluate PostgreSQL claiming, leases, idempotency and recovery. |
| PostgreSQL row level security | Not started | Must be compatible with connection pooling, table ownership and the SQLite test path. |
| Recovery and secret scanning | Not started | Add repeatable tests and run full dependency and secret checks. |
| Data quality, evidence, episodes and incident fingerprinting | Not started | Only report source-backed fields. Similarity must not be presented as risk probability or cause. |
| Calendars, replay, graph, Twin, workload and business value | Not started | Mark observed, scenario and verified outcomes separately. |
| Accessibility, OpenAPI, SSE, performance and observability | Not started | Verify claims with executed checks and representative fixtures. |

## Engineering coordination and references

- `AGENTS.md` records the reviewed, minimal Karpathy-inspired coding and review rules for agents working in the repository.
- `docs/ENGINEERING_REFERENCES.md` records the exact shallow-clone revisions and decisions for free-for-dev, Karpathy skills and Paperclip.
- Paperclip remains uninstalled because no approved isolated agent runtime, permission boundary or spend budget is configured. No external agent execution was started.
- Pull request 5 is the review vehicle for the mobile fix. The initial CI run passed all three jobs. Subsequent commits for the point in time correction and references require a fresh run before merge.

## Completion evidence

Track implementation, tests, deployment checks, screenshots, workflow and pull request here. Main backend and ML tests passed locally (37 tests). Frontend lint, TypeScript and seven unit tests passed. An isolated PostgreSQL 16 and Redis 7 Docker simulation started successfully. Chrome passed the full operations journey in 14.5 seconds, including the previously failing mobile viewport. A feature with an unavailable external prerequisite remains blocked and is described in the final report. The development branch must not be merged until mandatory checks pass.
