# Engineering workflow

The project follows the plan, test, implement, verify and review loop used by
the [ECC](https://github.com/affaan-m/ECC) agent toolkit. Only the working
parts are adopted. No ECC plugin, hook runtime or paid service is installed.

## Gates

| Gate | Command | Must pass |
|---|---|---|
| Format | `ruff format --check backend database tests` | yes |
| Lint | `ruff check backend database tests` | yes |
| Secrets | `detect-secrets` + `python scripts/check_secrets.py <findings> .secrets.baseline` | yes |
| Agent skills | `python scripts/check_agent_skills.py` | yes |
| Backend tests | `python -m pytest tests/test_temporal_features.py tests/unit tests/integration -q` | yes |
| Frontend typecheck | `npm --prefix frontend run typecheck` | yes |
| Frontend lint | `npm --prefix frontend run lint` | yes |
| Frontend tests | `npm --prefix frontend test` | yes |
| Frontend build | `npm --prefix frontend run build` | yes |
| Browser workflow | `npm --prefix frontend run e2e` against a running stack | yes before a release |

Run every gate in one command:

```bash
scripts/verify_all.sh
```

Set `DRISHYA_TEST_POSTGRES_URL` to a throwaway database to include the
PostgreSQL isolation and lifecycle modules. Set `SKIP_FRONTEND=1` for a
Python-only run.

## Evidence

A change is complete only with:

- the failing output before the fix and the passing output after it;
- the list of changed files;
- the command names and their results;
- a note of anything that was not run, and why.

Do not mark a task VERIFIED without execution evidence. Do not use a synthetic
fixture to claim large-data performance.

## Project skills

`.agents/skills/` holds three short workflows:

- `drishya-tdd`: reproduce, fix the cause, run the suite.
- `drishya-security-review`: authentication, site isolation, uploads, secrets.
- `drishya-browser-check`: start a Compose stack and run the browser workflow.

`python scripts/check_agent_skills.py` validates the front matter and rejects
force pushes, hook bypass, piped remote shell, a root deletion and values
shaped like secrets. `tests/unit/test_agent_skills.py` covers the checker.

## Review from a fresh pass

Before you review, close the working notes and read the diff alone. Look for:

- a change to behaviour that the request did not ask for;
- a query without `site_id`;
- a test weakened to pass;
- a label that hides the data source;
- an operator action that happens without confirmation.

## What is not adopted

- ECC hooks and memory runtime: this repository keeps its checks in CI.
- Autonomous agents that can merge, deploy or change plant data.
- Any paid tier of the ECC hosted service.
- Prompt files that replace the checks. The checks run as commands.
