# Drishya AI Labs — Engineering Instructions

## Key Project References

- `docs/ARCHITECTURE.md` — active layer decisions and system design
- `docs/ML_MODEL_CARD.md` — model targets, baselines, limitations, and negative results
- `docs/SECURITY.md` — auth, PostgreSQL RLS, and audit controls
- `docs/DATA_DICTIONARY.md` — canonical alarm schema and historical observation format

## Think Before Coding

Inspect existing source code and tests. Identify root causes before editing.
State material assumptions. Consider tradeoffs and simpler alternatives.
Do not guess API contracts, database schemas, dependency versions or external
service capabilities.

## Simplicity First

Implement the smallest maintainable solution. Reuse working application
functionality. Avoid speculative abstractions. Do not introduce unnecessary
frameworks, dependencies, services or configuration.

## Surgical Changes

Modify only files necessary for the assigned task. Preserve unrelated working
code. Do not perform unnecessary formatting. Do not delete existing tests.
Remove unused code introduced by your own changes.

## Goal-Driven Execution

Define measurable acceptance criteria. Reproduce defects with regression tests.
Implement a targeted fix. Execute targeted and broader regression tests. Review
the diff. Do not claim completion without evidence.

## Multi-Agent Coordination

Claim an assigned task before modifying code. Do not edit files owned by another
active task without coordination. Record assumptions, blockers and test results.
Keep development context attached to the task. Use an independent reviewer
before completion.

## Security

Never expose secrets or confidential industrial data. Never authorize paid
infrastructure independently. Never implement autonomous plant control. Never
bypass authentication or site authorization.

## Git

Never force-push. Never overwrite user changes. Never automatically merge into
main. Never bypass required CI checks.

## Machine Learning

Never fabricate metrics. Never enable unsupported predictions. Never use future
information in historical inference. Distinguish simulation from industrial
validation.
