# Drishya AI Labs — Copilot Instructions

Follow `AGENTS.md`. In short:

- Inspect existing code and tests before editing. Find the root cause.
- Make the smallest maintainable change. Do not add speculative abstractions.
- Touch only files needed for the task. Keep unrelated code and tests.
- Add a regression test for each defect fix. Run targeted tests.
- Never expose secrets or industrial data.
- Never bypass authentication, site authorization or CI checks.
- Never use future information in historical inference.
- Do not claim completion without actual test output.
