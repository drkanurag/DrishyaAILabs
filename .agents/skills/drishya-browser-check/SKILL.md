---
name: drishya-browser-check
description: Run the Drishya browser workflow against a local Compose stack, including small screens and the operator pages. Use after a frontend change that affects layout, navigation or an alarm workflow.
---

# Drishya browser check

The browser test logs in as the seeded demo administrator, then walks the
operator workflows at several widths.

## Start a stack

```bash
DRISHYA_PORT=3324 \
DRISHYA_CORS_ORIGINS="http://127.0.0.1:3324,http://localhost:3324" \
docker compose -p drishya_browser_check up -d --build --wait
```

The CORS value must match the port. A mismatch gives "Untrusted origin" on the
sign-in request.

## Run the workflow

From `frontend`:

```bash
npm ci
npx playwright install --with-deps chromium
DRISHYA_BASE=http://127.0.0.1:3324 \
DRISHYA_DEMO_PASSWORD="<demo password>" \
npx playwright test e2e --reporter=line
```

On a Windows host without a local browser, run the same command inside
`mcr.microsoft.com/playwright:v1.66.0-noble` with `--network host`.

## Rules

- Use a fresh Compose project (`down -v`) before a run that acknowledges
  alarms. A repeated run finds the demo alarms already acknowledged.
- Leave the rate limiter alone. If you see 429, wait one minute; do not reuse
  the same stack for many runs in a row.
- Read the screenshot in `frontend/screens/` before you say the page looks
  right.
- Fix the layout cause, not the measurement. Do not hide overflow.
