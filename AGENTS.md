# Drishya AI Labs — Engineering Instructions

## Mandatory references

- https://github.com/ripienaar/free-for-dev
- https://github.com/multica-ai/andrej-karpathy-skills
- https://github.com/affaan-m/ECC

See `docs/ENGINEERING_REFERENCES.md` for the inspected revisions and decisions,
and `docs/ENGINEERING_WORKFLOW.md` for the gated workflow.

## Gated workflow

Every change follows the same order. Do not skip a gate silently.

1. **Plan.** Write a short plan: the problem, the change, the files, the test
   that proves it and the rollback. Use `.agents/skills/` when a workflow fits.
2. **RED.** Reproduce the defect or the missing behaviour with a failing test.
3. **GREEN.** Make the smallest fix. Run that test again.
4. **Verify.** Run `scripts/verify_all.sh`. It runs formatting, lint, the
   secret scan, the agent-skill check, the backend suite and the frontend
   gates.
5. **Review.** Read the diff in a fresh pass. Check the security list in
   `.agents/skills/drishya-security-review/SKILL.md` when the change touches
   authentication, site isolation, uploads or secrets.
6. **Record.** Update the tracker or the pull request with the commands you
   ran and their results.

Project skills are instructions, not executable policy. The check
`python scripts/check_agent_skills.py` validates their format and rejects
bypass or destructive instructions; it runs in CI.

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
