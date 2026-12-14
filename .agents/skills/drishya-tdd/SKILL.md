---
name: drishya-tdd
description: Test-first change workflow for the Drishya backend, database and ML code. Use when a defect or a new behaviour must be proven with a failing test before the fix.
---

# Drishya TDD

Use this workflow for backend, database and machine-learning changes.

## Steps

1. **Reproduce.** Write or extend a test that fails for the reported reason.
   Run only that test and keep the failing output.
2. **Locate the cause.** Read the code path. Do not change a test to match a
   bug. For SQL, check both PostgreSQL and SQLite behaviour when the change is
   shared.
3. **Fix the cause.** Make the smallest edit. Do not reformat unrelated code.
4. **GREEN.** Run the same test. It must pass.
5. **Regression.** Run the wider suite:

   ```bash
   python -m pytest tests/test_temporal_features.py tests/unit tests/integration -q
   ```

   Set `DRISHYA_TEST_POSTGRES_URL` to a throwaway database for the PostgreSQL
   modules. Never point it at a database that holds records you want to keep.
6. **Report.** State the failing output, the passing output and the files
   changed. Do not claim a fix that you did not run.

## Rules

- Never delete or weaken an existing test to get a pass.
- Never skip a failing test without recording why in the tracker.
- Keep simulation results labelled as simulation.
- Do not add a dependency if the standard library or an installed package can
  do the job.
