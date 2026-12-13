# Branch Consolidation Report

Date: 2026-12-13. Remote: `https://github.com/drkanurag/DrishyaAILabs.git`.

## Method

`git fetch origin --prune`, then for each remote branch:

```bash
git log --left-right --cherry-pick --oneline origin/main...<branch>
git diff --stat origin/main <branch>
```

A left-only list (`<`) means main has all the branch patches. A right-only
list (`>`) means the branch has unique work.

## Branches inspected

| Branch | Head | Unique work | Decision |
|---|---|---|---|
| `main` | `f326421` | — | Permanent branch |
| `feat/drishya-product-transformation` | `8fda1ee` | None (merged in PR #1) | Superseded |
| `feat/drishya-intelligence-transformation` | `ef06747` | None (merged) | Superseded |
| `feat/drishya-intelligence-transformation-v2` | `fc4412b` | None (merged in PR #2) | Superseded |
| `feat/drishya-intelligence-verification` | `3e8406b` | None (merged) | Superseded |
| `feat/drishya-v4-integration` | `69ef46b` | PR #6 work plus the V5 session | Merged into main |
| `feat/drishya-v4.1-reliability-intelligence` | `a12d02e` | Two commits | Preserved, then superseded |

## Unique work preserved from `feat/drishya-v4.1-reliability-intelligence`

1. `min-w-0` on the app shell and main content area. This stops the flex
   layout from pushing the page wider than the viewport. Applied manually to
   `frontend/src/components/layout/AppShell.tsx`.
2. The late-arrival path is already covered by
   `tests/unit/test_receipt_time_leakage.py` and by the cutoff filter in
   `backend/services/prediction_service.py`. The branch's
   `tests/integration/test_platform.py` case was not copied because the unit
   tests cover the same rule without a second database fixture.

The branch also removed `tests/unit/test_receipt_time_leakage.py` and used an
older layout fix. Those parts were rejected.

## Pull requests

- PR #1, #2, #4 and #6 are merged.
- PR #5 was never merged. Its changes are already in main through PR #4 and
  PR #6 (no unique commits remain on the branch that PR #5 pointed to).

## Recovery references

Annotated tags are created before any deletion:

```bash
backup/pre-consolidation-<UTC stamp>            -> origin/main
backup/branch-feat-drishya-v4.1-reliability-... -> a12d02e
```

## Deletions

No branch was deleted in this session. Deleting remote branches needs an
explicit maintainer decision, and no GitHub token or `gh` CLI is available in
this environment. After approval, run:

```bash
git push origin --delete feat/drishya-product-transformation \
  feat/drishya-intelligence-transformation \
  feat/drishya-intelligence-transformation-v2 \
  feat/drishya-intelligence-verification \
  feat/drishya-v4.1-reliability-intelligence
```

Keep `main` and `feat/drishya-v4-integration` until PR review is complete.

## Result

`main` holds the reviewed code. The feature branches above contain no work
that is absent from `main`.
