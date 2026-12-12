# Model card and evaluation decision

**Decision** | Keep forecasting disabled for chattering. No model was promoted. The observed-cadence endpoint returns a count-based result, null confidence and an explicit limitation. No equipment failure, remaining life or causal estimate is available.

## What the labels measure

[Source CSV](../data/feature_engineered_alarm_data.csv) contains 5,000 unique synthetic events covering 365 dates in 2023 and 50 devices. The generator in `src/alarm_pipeline.py` draws a previous count from zero through four. The stored repeat flag equals `Previous_Alarm_Count > 0` on all 5,000 records. There are 3,975 positives (79.5%). Per-device prevalence ranges from 71.1% to 90.3%. See the [label audit](../reports/model_evaluation/label_audit.json).

The training adapter uses device as asset, department as console and device plus the first three category letters as a proxy tag. Every row represents activation. Looking forward to the second subsequent activation of the same tag yields **zero observed starts with two more activations within 30 minutes**. No supervised early-warning evaluation for that target is possible. The following comparisons diagnose the old synthetic flag only. A real study needs original tag IDs, clear and receipt times, sufficient future observation, independently adjudicated incidents and maintenance outcomes.

## Reproduce the diagnostic

Run `python -m src.models.train_v2` from the project root with the research requirements. This regenerates research reports and leaves deployed artifacts untouched. Results can vary across library versions. The [comparison report](../reports/model_evaluation/chattering_comparison_report.json) includes class metrics, ROC and precision-recall points, permutation importance and grouped checks.

The feature pass uses strictly earlier observations, holding equal-time rows out of one another's histories. Features include tag counts at 1, 5, 10, 30 and 60 minutes, recurrence intervals, observed prior burst history, asset and console workload, tag diversity and UTC hour. The model excludes the generated count, target flag and unsupported clear durations. Time-ordered data split into 3,250 training rows, 750 validation rows and 1,000 final test rows. Calibration uses three forward splits and sigmoid calibration. Grouped training checks measure tag transfer separately.

For each candidate, choose a nonconstant validation decision with specificity at least 0.70. Cost weights are one per false positive and five per false negative. These are research assumptions. Rank eligible candidates by validation PR-AUC. The test set plays no role in choosing the threshold.

| Candidate | Validation PR-AUC | Specificity | Threshold |
| --- | ---: | ---: | ---: |
| Gradient boosting | 0.7934 | 0.8957 | 0.81 |
| Decision tree | 0.7921 | 0.8589 | 0.80 |
| Random forest | 0.7837 | 0.9080 | 0.80 |
| Scaled logistic regression | 0.7788 | 0.9939 | 0.80 |
| XGBoost | 0.7686 | 0.7791 | 0.80 |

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

## Next alarm and artifact policy

The [sequence experiment](../reports/model_evaluation/markov_evaluation_report.json) fits the first 4,000 rows. It conditions the next plant event on current asset, UTC shift and plant context with support checks. The final 1,000 rows yield 999 adjacent transitions, excluding wraparound. Top-1 was 146/999 (14.61%) versus 145/999 (14.51%) for persistence. Top-3 was 40.94%. Switch-only accuracy was 17.80% over 854 changes. Top-1 Brier score was 0.1524. A single additional correct transition cannot justify deployment.

The API serves the existing experimental sequence artifact separately from this research rerun. It verifies the file hash and rejects an unavailable or changed sequence file. The [registry](../models/registry/registry.json) distinguishes file presence, training data availability and operational status. Text digests use normalized line endings. The retired classifier is checked for compatibility in CI only. The older severity artifact lacks its distributed training source. Never use the historical metrics to infer present plant performance.
