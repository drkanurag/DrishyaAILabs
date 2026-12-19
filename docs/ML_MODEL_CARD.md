# Model card and evaluation decision

**Decision** | Keep forecasting disabled for chattering. No model was promoted. The observed-cadence endpoint returns a count-based result, null confidence and an explicit limitation. No equipment failure, remaining life or causal estimate is available.

## Target Definition & Proxy Hierarchy Disclosure

The operational chattering target of interest is **forward-looking**: an `ACTIVE` event at time $t$ for `(site_id, tag_name)` is positive (`1`) iff at least 3 `ACTIVE` activations of that same tag occur within $[t, t + 30\text{ min}]$ (i.e., ≥2 subsequent activations within 30 minutes), computed strictly from event order via `src/features/chattering_features.py::label_forward_chattering()` — never from a random counter. This label is for offline training/evaluation only, never inference.

> **Proxy Hierarchy Warning (`src/models/train_v2.py::load_canonical_training_frame`):** For the legacy synthetic CSV (`data/feature_engineered_alarm_data.csv`), `tag_name` is synthesized as `<Device_ID>-<Alarm_Type[:3]>` and `console_id` uses `Department`. Calling `load_canonical_training_frame()` now emits an explicit `UserWarning` (`PROXY_HIERARCHY`). Every per-tag, per-console, burst, and unseen-tag metric below depends on this synthetic proxy and does **not** represent real DCS tag or operator-console performance.

[Source CSV](../data/feature_engineered_alarm_data.csv) contains 5,000 unique synthetic events covering 365 dates in 2023 and 50 devices. The generator in `src/alarm_pipeline.py` draws a previous count from zero through four. The stored repeat flag equals `Previous_Alarm_Count > 0` on all 5,000 records. There are 3,975 positives (79.5%). Per-device prevalence ranges from 71.1% to 90.3%. See the [label audit](../reports/model_evaluation/label_audit.json).

Looking forward to the second subsequent activation of the same proxy tag yields **zero observed starts with two more activations within 30 minutes**. No supervised early-warning evaluation for that target is possible on the legacy CSV. A simulation-only bursty generator (`src/alarm_pipeline.py::generate_bursty_synthetic_alarm_data()`) is available to exercise the forward-looking label pipeline end to end; simulation results are **not** industrial validation. The following comparisons diagnose the old synthetic flag only. A real study needs original tag IDs, clear and receipt times, sufficient future observation, independently adjudicated incidents and maintenance outcomes.

## Reproduce the diagnostic

Run `python -m src.models.train_v2` from the project root with the research requirements. This regenerates research reports and leaves deployed artifacts untouched. Results can vary across library versions. The [comparison report](../reports/model_evaluation/chattering_comparison_report.json) includes class metrics, ROC and precision-recall points, permutation importance and grouped checks.

The feature pass uses strictly earlier observations, holding equal-time rows out of one another's histories. Features include tag counts at 1, 5, 10, 30 and 60 minutes, recurrence intervals, observed prior burst history, asset and console workload, tag diversity and UTC hour. The model excludes the generated count, target flag and unsupported clear durations. Time-ordered data split into 3,250 training rows, 750 validation rows and 1,000 final test rows. Calibration uses three forward splits and sigmoid calibration. Grouped training checks use earlier rows from different groups for fitting and later rows for evaluation. The winning estimator reached ROC-AUC 0.5015 on the held-out device folds within training. Stable input order breaks timestamp ties for sequence modeling. Ties remain together at data split boundaries.

For each candidate, choose a nonconstant validation decision with specificity at least 0.70. Cost weights are one per false positive and five per false negative. These are research assumptions. Rank eligible candidates by validation PR-AUC. The test set plays no role in choosing the threshold.

| Candidate | Validation PR-AUC | Specificity | Threshold |
| --- | ---: | ---: | ---: |
| Gradient boosting | 0.7934 | 0.8957 | 0.81 |
| Decision tree | 0.7921 | 0.8589 | 0.80 |
| Random forest | 0.7890 | 0.8957 | 0.80 |
| Scaled logistic regression | 0.7788 | 0.9939 | 0.80 |
| XGBoost | 0.7663 | 0.7853 | 0.80 |

## Holdout results

| Metric | Gradient boosting | Always positive |
| --- | ---: | ---: |
| PR-AUC | 0.7946 | 0.7980 |
| ROC-AUC | 0.5088 | 0.5000 |
| Balanced accuracy | 0.4939 | 0.5000 |
| Macro F1 | 0.3249 | 0.4438 |
| Precision | 0.7887 | 0.7980 |
| Recall | 0.2105 | 1.0000 |
| Specificity | 0.7772 | 0.0000 |

| Actual class | Predicted negative | Predicted positive |
| --- | ---: | ---: |
| Negative | 157 | 45 |
| Positive | 630 | 168 |

The diagnostic missed 630 of 798 positives. Brier score was 0.16135 and expected calibration error was 0.00150. Only two of ten probability bins were populated, so calibration near the base rate gives little discrimination. Three test rows came from one unseen tag. ROC-AUC and PR-AUC for this subset were unavailable. The estimated 0.0121 false alerts per operator-hour assumes two operators and sparse synthetic coverage. Lead time is unavailable. No operator workload reduction has been demonstrated.

## Forward-Looking Target Evaluation (SIMULATION ONLY)

To exercise the forward-looking `>=3 ACTIVE activations within [t, t+30m]` target end to end without relying on the legacy random counter, `src/models/train_v2.py::run_bursty_simulation_evaluation()` trains candidates on `generate_bursty_synthetic_alarm_data(n_tags=16, hours=168, seed=42)` (`790` rows, `84` positives = `10.63%`, chronological split `513 / 119 / 158`) and explicitly invokes `assert_beats_baselines()`. Full output: [bursty_simulation_report.json](../reports/model_evaluation/bursty_simulation_report.json).

> **SIMULATION ONLY — NOT industrial validation.** Bursty arrivals are injected by a synthetic generator; these metrics do **not** satisfy the operational release gate (recall ≥90%, specificity ≥70% on prospective plant data). `promotion_allowed` remains **`false`**.

| Model / Baseline | PR-AUC | Balanced Accuracy |
| --- | ---: | ---: |
| Random forest (validation-selected, thr `0.21`) | **0.3812** | **0.7105** |
| Tag-frequency rule | 0.1441 | 0.5000 |
| Always positive | 0.1076 | 0.5000 |
| Majority class | 0.1076 | 0.5000 |
| Persistence rule (`repeat_30m >= 3`) | 0.1076 | 0.4681 |

Holdout confusion matrix: `TN=134, FP=7, FN=9, TP=8` (ROC-AUC `0.7055`, macro F1 `0.7218`, binary F1 `0.5000`, recall `47.1%` — misses 9 of 17 positives, well below the 90% release recall gate). Operational forecasting stays **disabled**.

## Next alarm and artifact policy

The [sequence experiment](../reports/model_evaluation/markov_evaluation_report.json) fits the first 4,000 rows. It conditions the next plant event on current asset, UTC shift and plant context with support checks. The final 1,000 rows yield 999 adjacent transitions, excluding wraparound. Top-1 and persistence each achieved **144/999 (14.41%)**. Top-3 reached 40.74%. Switch-only accuracy was 17.31% over 855 changes. Top-1 Brier score was 0.15148.

**Statistical significance check (exact two-sided McNemar sign test):**

| Metric | Value |
| --- | ---: |
| Transitions evaluated | 999 |
| Markov top-1 accuracy | 14.41% (144/999) |
| Self-persistence baseline accuracy | 14.41% (144/999) |
| Difference (Markov − persistence) | 0.00% (`0.0000`) |
| Discordant pairs (Markov right only) | 125 |
| Discordant pairs (persistence right only) | 125 |
| Exact McNemar p-value | **1.0000** |
| Statistically significant (α = 0.05) | **No** |

Conclusion: **negative result** — Markov v2.1.0 shows zero gain over self-persistence and remains strictly `EXPERIMENTAL` / `operational: false`. Promotion of any future model is blocked by `src/evaluation/model_comparison.py::assert_beats_baselines()` unless it strictly beats always-positive, majority-class, persistence, and tag-frequency baselines on the held-out period.

Version 2.1.0 is an experimental artifact with recorded runtime versions, calibration and independent validation and test results. Validation uses a fit on training only. The final fit includes validation rows. Use `python -m src.models.train_v2 --register-sequence MAJOR.MINOR.PATCH` with a new numeric version to register another simulation candidate. The CLI accepts --minimum-specificity, --fp-cost and --fn-cost. Routine training updates research reports without selecting a model.

The default simulation comparison retains 2.0.0. Its original test report is historical. Use Model Performance to select 2.1.0, disable or restore an experiment with an audit reason. The service checks normalized text hashes, manifest schema and support. The legacy Pressure request maps to Pressure_Alarm. Unsupported categories have no estimate. Historical artifacts lack verified training environments and the severity classifier has no distributed training source. Production promotion is disabled for all three tasks.
