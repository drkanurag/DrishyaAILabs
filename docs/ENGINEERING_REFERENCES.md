# Engineering references

Inspected on 2026-12-13. Reference repositories were cloned with `--depth 1`
into a temporary directory. They are not copied into this repository.

| Repository | Inspected commit | License | What we use |
| --- | --- | --- | --- |
| https://github.com/multica-ai/andrej-karpathy-skills | `2c606141936f1eeef17fa3043a72095b4765b9c2` | Skill front-matter states MIT. No root LICENSE file in this revision. | Coding behaviour: think before coding, simplicity, surgical changes, goal-driven verification. |
| https://github.com/paperclipai/paperclip | `53f8bc13a5edc587f26faf97df1e607cc76b8a30` | MIT | Development-work coordination model: tasks, ownership, approvals, budgets, independent review. Not an application dependency. |
| https://github.com/ripienaar/free-for-dev | `c2c5233545599ffdfd98840bc1c126c76a4804b3` | No root LICENSE file in this revision. Content is a curated service list. | Candidate list for `docs/FREE_RESOURCE_EVALUATION.md`. No service is required. |

The Karpathy and Paperclip revisions match the previously recorded revisions, so
no upstream drift was found for those two.

## Karpathy guidelines

Adopted as the project baseline in `AGENTS.md`, `CLAUDE.md`,
`.cursor/rules/karpathy-guidelines.mdc` and `.github/copilot-instructions.md`.
The rules are behavioural. No external code was copied.

## Paperclip

Paperclip manages development work. It does not manage industrial equipment and
must not execute plant-control operations. Drishya keeps its FastAPI backend and
Next.js frontend; Paperclip is not a replacement for either.

Feasibility findings from `doc/INSTALLING.md` at the inspected revision:

- Paperclip requires Node.js 24.11 or newer.
- The documented install path targets macOS, Linux or WSL2. Native Windows is
  not listed as a supported host; WSL2 is the documented Windows option.
- This machine has Node `v24.22.1`, npm and git, and 13-day-old Docker tooling
  status is unverified. WSL2 availability was not established.

Decision: **not installed**. Installing and running a third-party multi-agent
service needs owner approval, a reviewed release version, credentials and a
spending limit. The repository does not contain credentials, and unattended
agent execution must remain disabled until the owner approves the configuration.
Once approved, the documented isolated tryout is:

```bash
npx paperclipai@<reviewed-version> test-drive \
  --company-name "Drishya AI Labs" \
  --agent-name "Engineering Lead" \
  --harness codex
```

Replace `<reviewed-version>` with a version the owner approves. Keep the test
drive isolated from any operational database. The task-based workflow in
`docs/V4_1_IMPLEMENTATION_TRACKER.md` is used until Paperclip is approved.

## Free-for-dev

Used only to shortlist free tiers. Each candidate still needs a check of current
pricing, commercial terms, quotas, privacy, region and compatibility before use.
See `docs/FREE_RESOURCE_EVALUATION.md`.

## ECC (agent engineering workflow)

Inspected: https://github.com/affaan-m/ECC (MIT licence, repository README and
the skills and hooks documentation). It is a coding-agent toolkit: agents,
skills, hooks, rules, a memory format and a configuration scanner. It is not an
application library, so no package from it is installed here.

Adopted, as repository practice:

- the gated plan -> test -> implement -> verify -> review loop in
  `docs/ENGINEERING_WORKFLOW.md` and `AGENTS.md`;
- three project skills under `.agents/skills/` with a checked format;
- `scripts/check_agent_skills.py`, which rejects bypass and destructive
  instructions and values shaped like secrets, plus its unit test;
- `scripts/verify_all.sh`, one command for every local gate;
- a fresh-pass review list and a security checklist.

Not adopted: the ECC plugin, hook runtime, memory vault, hosted GitHub App and
paid tier. This repository keeps its checks in CI, and no agent may merge,
deploy or change plant data on its own.
