# SAGD Retraining Report

Date: 2026-12-13. Script: `src/models/train_sagd_chattering.py`.
Command:

```bash
export DRISHYA_SAGD_DATASET_PATH=".../IM009B-XLS-ENG.xlsx"
python -m src.models.train_sagd_chattering
```

## Dataset

| Item | Value |
|---|---|
| Workbook | `IM009B-XLS-ENG.xlsx` (authorized local copy) |
| SHA-256 | `5db25e4f4b62bc9e3cf1233582c6fe51bbb7baadf1effab32a26acd520cbf921` |
| Training sheet | `Training Data 20000`, 20,000 rows |
| Test sheet | `Test Data for LR and DT`, 2,000 rows |
| Visualization sheet | `Data for Visualization`, 85,397 rows (not used as a label source) |
| Target | `CHB` (workbook chattering label) |
| Excluded columns | `SO`, `S NO`, `Z`, `Exp(Z)`, `P(Y=1)` |

The workbook is not committed. `.gitignore` excludes `*.xlsx`.

## Data quality findings (reproduced)

| Finding | Count |
|---|---:|
| Training exact duplicates | 4,049 |
| Training feature duplicates | 5,930 |
| Test rows whose features also appear in training | 1,485 |
| Test rows with a tag seen in training | 99% |

Cleaning before training: drop exact repeats and feature vectors with
conflicting labels. Repeated valid events are kept.

| Set | Rows in | Conflicting labels | Exact duplicates removed | Rows out |
|---|---:|---:|---:|---:|
| Training | 20,000 | 3,526 | 2,926 | 13,548 |
| Test | 2,000 | 331 | 542 | 1,127 |

Label rate after cleaning: training 1,260 / 13,548 (9.3%), test 133 / 1,127
(11.8%).

## Protocol

- Validation split: `GroupShuffleSplit` by alarm tag (`SO`), 25%. No tag is
  in both sides.
- Threshold selection: validation set only. Criterion: recall >= 0.90 and
  specificity >= 0.70.
- Model choice: highest validation balanced accuracy.
- Test sheet: the designated workbook test sheet, evaluated once.

The labelled sheets have no timestamps. This is a grouped cross-sectional
evaluation. It is not chronological validation and not a prospective forecast.

## Results at threshold 0.5

Validation:

| Model | Balanced accuracy | Recall |
|---|---:|---:|
| Logistic Regression | 0.6990 | 0.703 |
| Decision Tree | 0.7040 | 0.630 |
| Random Forest | 0.6626 | 0.377 |
| Gradient Boosting | 0.5894 | 0.196 |
| XGBoost | 0.5711 | 0.159 |

Test sheet:

| Model | Balanced accuracy | Recall | Precision | Specificity | ROC-AUC |
|---|---:|---:|---:|---:|---:|
| Decision Tree | 0.7813 | 0.955 | 0.246 | 0.608 | 0.8744 |
| Random Forest | 0.8472 | 0.812 | 0.480 | 0.882 | 0.9269 |
| Gradient Boosting | 0.7620 | 0.586 | 0.557 | 0.938 | 0.8971 |
| XGBoost | 0.7342 | 0.519 | 0.580 | 0.950 | 0.8953 |
| Logistic Regression | 0.6565 | 0.827 | 0.177 | 0.486 | 0.7360 |

## 90% recall objective

No model reached 90% recall with at least 70% specificity on the validation
split. Every model returned `NO_ACCEPTABLE_THRESHOLD`. The 90% recall target
is therefore **not met**, and the result is recorded as such.

The gap between validation and test recall (for example Decision Tree 0.630
versus 0.955) shows that the two sheets do not share one distribution. The
high tag overlap between the sheets is the likely cause. Test figures are
reported for transparency and are not treated as independent evidence.

## Registry

`sagd_chattering_classifier` version `3.0.0` is registered with
`deployment_status: EXPERIMENTAL`, `operational: false` and
`reviewed_by: null`. The artifact is `models/registry/sagd_chattering_3.0.0.joblib`.
The registry entry stores the dataset digest and the artifact digest.

The decision-tree proxy is not deployed. Dashboard chattering output still
uses the observable cadence rule.

## Limitations

- The label is a workbook classification label, not a future outcome.
- No timestamps, so no point-in-time or chronological validation.
- Heavy tag overlap between the sheets.
- Class imbalance is high after cleaning.
- No prospective plant data was used.
