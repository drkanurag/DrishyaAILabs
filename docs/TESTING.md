# Verification record

## Verification branch

The final local revision passed all 41 Python tests, including eight workbook tests, in 147.72 seconds with 60% statement coverage and one Starlette TestClient deprecation warning. All seven Vitest cases passed. No tests failed or were skipped locally. Ruff, ESLint and TypeScript passed. The four freshly built or pulled Compose services were healthy on port 3317 through the frontend. The full Chrome journey with the activation-order panel passed in 32.5 seconds and saved 17 screenshots. [Hosted runs for this branch](https://github.com/drkanurag/DrishyaAILabs/actions/workflows/ci.yml?query=branch%3Afeat%2Fdrishya-intelligence-verification) give the result for each push.

The [application workflow at d21aa86](https://github.com/drkanurag/DrishyaAILabs/actions/runs/49109326925) passed all three hosted jobs with 33 Python tests, 54% coverage and a 14.7-second browser journey. A local PostgreSQL archive restored to a second database matched row counts and sorted row digests across all 31 tables, including 35 event rows. The legacy PostgreSQL upgrade and reconnect with three new events also passed.

A full npm audit exposed one moderate and two critical findings in the test dependencies despite a clean production audit. Upgrading to Vitest 4.1.12 cleared all three. Both component suites initially failed to load JSX after the upgrade. Configuring the Oxc JSX transform fixed collection and all seven tests passed. Vite warns that a future native configuration loader may need a module extension. CI now audits the full frontend dependency tree.

### Earlier checks

On Windows with Python 3.13 and the local licensed workbook, 40 tests passed on the first verified push with 59% statement coverage across backend and src. One Starlette TestClient deprecation warning remained. The first run of the new support checks failed two sequence tests because Pressure had zero observations. The API now maps that legacy input to Pressure_Alarm and rejects unsupported categories. A missing JSX delimiter was corrected before the production build. TypeScript, ESLint, four Vitest cases and the production npm audit passed. The earlier PostCSS audit findings cleared after dependency resolution was pinned.

Docker Desktop built both application images, started all four services and retained 32 records from Alembic 0001 to 0002. A second PostgreSQL database passed the legacy upgrade rehearsal. A transaction attempting an empty audit update was rejected. Redis returned PONG. Authenticated stream replay delivered three inserted records in order. Installed Chrome passed the extended Playwright journey including version selection, rollback and global search. The bundled Windows headless shell could not launch. Use DRISHYA_BROWSER=chrome for the installed browser. The hosted workflow uses bundled Chromium. The deployment job captures the simulation without exporting credentials. A stricter capture check then exposed proxy compression delaying events. The stream now requests identity encoding and forbids transformation. The browser must receive the connected event on each route.

The [first verification push](https://github.com/drkanurag/DrishyaAILabs/actions/runs/49108622353) passed all three hosted jobs. The backend ran 32 public tests with 54% coverage and pip-audit reported no known vulnerabilities. A separate read-only backup of the original local SQLite installation retained every original table count including 32 events after two initializations. The final refinement adds cases for incident links, registered-neighbor timing, client filter encoding, scope and timeout.

The second local browser capture attempt timed out while the proxy compressed the stream. With identity encoding the full journey passed in 12.5 seconds. A final pass also checks for the timing panel. The expected 401 and deliberately injected 503 remain part of the browser test.

## Previous branch evidence

The [integrated run at 2798231](https://github.com/drkanurag/DrishyaAILabs/actions/runs/49030148516) passed all three jobs. Later branch revisions also check independent proposal review, historical citations and additional browser routes. Check the [branch runs](https://github.com/drkanurag/DrishyaAILabs/actions/workflows/ci.yml?query=branch%3Afeat%2Fdrishya-intelligence-transformation) for the result tied to the exact revision.

| Environment | Observed result |
| --- | --- |
| Local Windows, Python 3.13 | 33 passed, no failures or skips. One Starlette TestClient deprecation warning about httpx. |
| Hosted Linux, Python 3.12 | 25 passed, 51% statement coverage across backend and src. Ruff formatting and selected correctness checks, high-severity Bandit check, dependency consistency, scikit-learn 1.7.2 bundle load and pip-audit completed. The dependency audit is advisory. |
| Local frontend | Four Vitest tests passed and TypeScript passed. |
| Hosted frontend, Node 24 | Clean install, ESLint, type checking, Vitest and Next.js production build passed. |
| Compose on hosted Linux | Built backend and frontend, started PostgreSQL 16 and Redis 7, verified service health, psycopg dialect, nonempty application event table, audit trigger and Redis PONG. |
| Legacy PostgreSQL | A second database loaded the repository's initial SQL, demo registry, a sample user and an offset timestamp. Two startups preserved five assets, membership, archive, normalized event and replay count. SQLite migration and rehash use a separate fixture. |
| Chromium | One combined workflow passed in 13.1 s on the linked run. It exercised the simulation from login through filtered alarm inspection, acknowledgement, incident investigation, evidence display, proposal, handover, site switch, injected 503 recovery, mobile navigation and logout. |
| Stream | An authenticated engineer disconnected, inserted three simulation events and reconnected with Last-Event-ID. The test compared all three IDs and checked increasing cursors and scope. |

## Reproduction

1. Follow [deployment](DEPLOYMENT.md) and install pytest and pytest-cov. Use an isolated environment without a configured operational test database. Run `python -m pytest --cov=backend --cov=src tests/test_temporal_features.py tests/unit tests/integration -v`.
2. With the licensed workbook available locally in `data/IM009B-XLS-ENG.xlsx`, run `python -m pytest -q`. CI excludes the eight tests in `tests/test_sagd_pipeline.py` because the workbook is private. Local checks cover dimensions, case counts, leakage, saved models, Markov reconciliation and orientation, charts and notebook outputs.
3. Inside `frontend`, run `npm ci`, `npm run lint`, `npm run typecheck`, `npm test` and `npm run build`.
4. Use a new local simulation with the demo password exported in the test process environment. In `frontend` run `npx playwright install chromium` and `npm run e2e`. This changes simulation records, creates QA-EMPTY and writes PNGs under `frontend/screens`. Run only against an isolated, freshly seeded instance at 127.0.0.1:3000 or set DRISHYA_PORT to match the mapped loopback port.
5. The [workflow](../.github/workflows/ci.yml) shows the two container-only checks. The legacy upgrade test requires its own second database. The stream test creates three additional events.

## Performance measurements

Run `python -m tests.benchmark_api` where the local tests directory resolves as a module, or set `PYTHONPATH` to the project root and run `python tests/benchmark_api.py`. The recorded run used Windows, Python 3.13, FastAPI TestClient, a temporary SQLite database with 32 simulation events, one signed-in user, five warmups and 50 sequential reads per endpoint. The p95 is the 48th ordered measurement. No network, Redis, caching layer or concurrent load was measured.

| Request | Median | p95 | Requested target |
| --- | ---: | ---: | ---: |
| 24-hour overview | 13.26 ms | 18.06 ms | 500 ms |
| Events, limit 50 | 3.86 ms | 5.25 ms | 1,000 ms |

A second measurement through the Next.js proxy on 127.0.0.1, Docker Desktop, PostgreSQL 16 and Redis 7 used 35 simulation rows and one signed-in operator with an HTTPX keep-alive client. The same sample design gave median/p95 of 45.39/53.99 ms for overview and 30.55/36.45 ms for events. All timings describe small local fixtures.

Both samples fall below the targets on this small fixture. Production latency and capacity remain unverified.

## Failures and exclusions

- The first hosted frontend lint failed on an obsolete suppression in AnimatedCounter. Replacing stateful animation bookkeeping with a ref cleared it. The initial browser run matched Next's route announcer as an application alert. A subsequent run found a hidden chart tooltip. Both assertions were scoped to the intended visible content. [First run](https://github.com/drkanurag/DrishyaAILabs/actions/runs/49028648082) and [second run](https://github.com/drkanurag/DrishyaAILabs/actions/runs/49029156087).
- A 401 on the signed-out profile request and the deliberate one-request 503 in the browser test are expected. The latter checks retry behavior.
- Hosted and local simulation tests exercise the Docker network. No end-to-end industrial adapter, remote RAG service, real plant data, long-duration failover, several concurrent workers, visual comparison in multiple browsers or production restore was tested. Screenshots are automated captures. The desktop and mobile overview and Twin were reviewed locally.
