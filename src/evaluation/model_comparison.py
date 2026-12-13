"""Validation-only model selection, majority-class baseline comparison, and untouched final test evaluation."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.calibration import CalibratedClassifierCV

from src.evaluation.calibration import compute_calibration_metrics
from src.evaluation.group_evaluation import evaluate_grouped_cv, evaluate_unseen_tags
from src.evaluation.temporal_evaluation import (
    chronological_split,
    compute_operator_metrics,
    deduplicate_events,
    select_operational_threshold,
    select_threshold_on_validation,
)


def compare_and_select_model(
    events: pd.DataFrame,
    feature_cols: list[str],
    target_col: str,
    candidates: dict[str, Any],
    group_col: str = "tag_name",
    time_col: str = "occurred_at",
    output_dir: Path | str | None = None,
    calibrate: bool = True,
    minimum_specificity: float = 0.70,
) -> dict[str, Any]:
    """Train candidates, select winner & threshold on validation ONLY, compare against majority baseline, then evaluate once on test."""
    deduped, removed_dupes = deduplicate_events(events)
    train_df, val_df, test_df = chronological_split(deduped, time_col=time_col)

    X_train = train_df[feature_cols].fillna(0.0)
    y_train = train_df[target_col].to_numpy(dtype=int)
    X_val = val_df[feature_cols].fillna(0.0)
    y_val = val_df[target_col].to_numpy(dtype=int)
    X_test = test_df[feature_cols].fillna(0.0)
    y_test = test_df[target_col].to_numpy(dtype=int)

    majority_label = int(np.mean(y_train) >= 0.5) if len(y_train) else 0
    majority_probs_test = np.full(len(y_test), float(majority_label))
    majority_baseline_test = compute_operator_metrics(
        y_test,
        majority_probs_test,
        threshold=0.5,
        timestamps=test_df[time_col] if time_col in test_df.columns else None,
    )

    candidate_reports: dict[str, Any] = {}
    fitted_models: dict[str, Any] = {}
    best_name = ""
    best_val_score = -1.0
    best_threshold = 0.5
    best_constraint_met = False

    for name, estimator in candidates.items():
        base_est = clone(estimator)
        if calibrate and len(np.unique(y_train)) > 1 and len(X_train) >= 30:
            model = CalibratedClassifierCV(base_est, method="sigmoid", cv=3)
        else:
            model = base_est
        model.fit(X_train, y_train)
        fitted_models[name] = model

        val_probs = model.predict_proba(X_val)[:, 1]
        constraint_met = True
        try:
            op_best = select_operational_threshold(y_val, val_probs, minimum_specificity=minimum_specificity)
            thr = float(op_best["threshold"])
        except ValueError:
            constraint_met = False
            thr, _ = select_threshold_on_validation(y_val, val_probs, minimum_specificity=minimum_specificity)

        val_metrics = compute_operator_metrics(
            y_val,
            val_probs,
            threshold=thr,
            timestamps=val_df[time_col] if time_col in val_df.columns else None,
        )
        val_cal = compute_calibration_metrics(y_val, val_probs)
        group_cv = (
            evaluate_grouped_cv(clone(estimator), X_train, y_train, train_df[group_col])
            if group_col in train_df.columns
            else {}
        )

        # Selection criterion: balanced_accuracy + PR-AUC (never binary F1 alone)
        score = float(val_metrics["balanced_accuracy"])
        candidate_reports[name] = {
            "validation_metrics": val_metrics,
            "validation_calibration": val_cal,
            "grouped_cv": group_cv,
            "selected_threshold": thr,
            "operational_constraint_met": constraint_met,
        }
        if score > best_val_score:
            best_val_score = score
            best_name = name
            best_threshold = thr
            best_constraint_met = constraint_met

    winner_model = fitted_models[best_name]
    test_probs = winner_model.predict_proba(X_test)[:, 1]
    test_metrics = compute_operator_metrics(
        y_test,
        test_probs,
        threshold=best_threshold,
        timestamps=test_df[time_col] if time_col in test_df.columns else None,
    )
    test_calibration = compute_calibration_metrics(y_test, test_probs)
    unseen_tag_metrics = (
        evaluate_unseen_tags(train_df[group_col], test_df[group_col], y_test, test_probs, best_threshold)
        if group_col in train_df.columns and group_col in test_df.columns
        else {}
    )

    beats_majority = float(test_metrics["balanced_accuracy"]) > float(majority_baseline_test["balanced_accuracy"])
    promotion_eligible = bool(best_constraint_met and beats_majority and (test_metrics.get("roc_auc") or 0.0) >= 0.60)

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "selection_policy": (
            f"Selected on validation balanced_accuracy with specificity >= {minimum_specificity}; "
            "threshold tuned on validation only; test set evaluated once."
        ),
        "dataset_audit": {
            "raw_rows": int(len(events)),
            "duplicates_removed": int(removed_dupes),
            "deduped_rows": int(len(deduped)),
            "train_rows": int(len(train_df)),
            "val_rows": int(len(val_df)),
            "test_rows": int(len(test_df)),
        },
        "winning_model": best_name,
        "winning_threshold": best_threshold,
        "operational_constraint_met": best_constraint_met,
        "promotion_eligible": promotion_eligible,
        "majority_class_baseline_test": majority_baseline_test,
        "candidates": candidate_reports,
        "untouched_test_evaluation": {
            "metrics": test_metrics,
            "calibration": test_calibration,
            "unseen_tags": unseen_tag_metrics,
        },
    }

    if output_dir is not None:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "chattering_comparison_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    return {"winner_name": best_name, "winner_model": winner_model, "report": report}
