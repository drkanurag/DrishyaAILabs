# Model Artifacts & Git History Options

All 8 tracked `.joblib` artifacts are registered with SHA-256 digests in `models/registry/registry.json`.
(`models/best_model.joblib`, 32.04 MB, was removed in commit `342278e`.)

## Current Tracked `.joblib` Inventory

| Path | Size | Status |
| --- | ---: | --- |
| `models/registry/alarm_type_model.joblib` | 10.58 MB | `RETIRED` |
| `models/chattering_random_forest.joblib` | 8.95 MB | `RESEARCH_ONLY` |
| `models/registry/external_severity_model.joblib` | 4.20 MB | `RETIRED` |
| `models/registry/chattering_pit_v2.joblib` | 0.74 MB | `RETIRED` |
| `models/chattering_xgboost.joblib` | 0.35 MB | `RESEARCH_ONLY` |
| `models/chattering_decision_tree.joblib` | 0.05 MB | `RESEARCH_ONLY` |
| `models/registry/sagd_chattering_3.0.0.joblib` | 0.03 MB | `EXPERIMENTAL` |
| `models/chattering_logistic_regression.joblib` | <0.01 MB | `RESEARCH_ONLY` |

**Total in working tree:** ~24.90 MB (down from ~56.94 MB after removing `best_model.joblib`).

## Migration Options (Out of Git History)

1. **Git LFS** — best for keeping clone speed fast while preserving seamless `git checkout` on developer machines.
2. **GitHub Release assets** — zero LFS quota cost; fetch artifacts in CI/setup via URL + SHA-256 verification.
3. **DVC** — best if datasets and retraining runs need versioned remote storage.

## OWNER APPROVAL REQUIRED. Do not run

```bash
# Rewrites every commit that touched the files and needs a force-push. Owner decision only.
git lfs install
git lfs migrate import --include="models/*.joblib,models/registry/*.joblib" --everything
git push --force-with-lease origin <branch>   # coordinate with every collaborator first
```
