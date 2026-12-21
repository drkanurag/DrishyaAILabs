"""Validation-only model selection and untouched final test evaluation."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.calibration import CalibratedClassifierCV
from sklearn.model_selection import TimeSeriesSplit

from src.evaluation.calibration import compute_calibration_metrics
from src.evaluation.group_evaluation import evaluate_grouped_cv, evaluate_unseen_tags
from src.evaluation.temporal_evaluation import (
    chronological_split,
    compute_operator_metrics,
    deduplicate_events,
    select_threshold_on_validation,
)


def compute_chattering_baselines(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    *,
    target_col: str,
    group_col: str = "tag_name",
    persistence_col: str = "repeat_30m",
    persistence_threshold: float = 3.0,
) -> dict[str, dict[str, Any]]:
    """Compute trivial reference baselines on the held-out split."""
    y_train = train_df[target_col].to_numpy(dtype=int)
    y_test = test_df[target_col].to_numpy(dtype=int)

    always_positive_prob = np.ones(len(y_test), dtype=float)
    baselines: dict[str, dict[str, Any]] = {
        "always_positive": compute_operator_metrics(y_test, always_positive_prob, 0.5),
        "majority_class": compute_operator_metrics(
            y_test, np.full(len(y_test), float(y_train.mean() >= 0.5)), 0.5
        ),
    }

    if persistence_col in test_df.columns:
        persist_pred = (
            test_df[persistence_col].fillna(0.0).to_numpy(dtype=float)
            >= persistence_threshold
        ).astype(float)
        baselines["persistence_rule"] = compute_operator_metrics(
            y_test, persist_pred, 0.5
        )
    else:
        baselines["persistence_rule"] = compute_operator_metrics(
            y_test, np.zeros(len(y_test), dtype=float), 0.5
        )

    if group_col in train_df.columns and group_col in test_df.columns:
        prior = float(y_train.mean()) if len(y_train) else 0.0
        tag_rate = train_df.groupby(group_col)[target_col].mean().to_dict()
        tag_probs = (
            test_df[group_col].map(tag_rate).fillna(prior).to_numpy(dtype=float)
        )
        baselines["tag_frequency_rule"] = compute_operator_metrics(
            y_test, tag_probs, 0.5
        )
    return baselines


def assert_beats_baselines(
    model_metrics: dict[str, Any],
    baselines: dict[str, dict[str, Any]],
    *,
    metric: str = "pr_auc",
    fallback_metric: str = "balanced_accuracy",
) -> None:
    """Fail promotion if a candidate model does not strictly beat every baseline."""
    key = metric if model_metrics.get(metric) is not None else fallback_metric
    model_score = model_metrics.get(key)
    if model_score is None:
        raise ValueError(f"Model is missing required metric '{key}' for promotion gate.")
    failures = []
    for name, bmetrics in baselines.items():
        bscore = bmetrics.get(key)
        if bscore is not None and model_score <= bscore:
            failures.append(f"{name}={bscore:.4f}")
    if failures:
        raise ValueError(
            f"Promotion blocked: model {key}={model_score:.4f} does not beat "
            f"baseline(s): {', '.join(failures)}."
        )


def bootstrap_ci(
    values: list[float],
    *,
    n_bootstrap: int = 1000,
    alpha: float = 0.05,
    seed: int = 42,
) -> dict[str, float | None]:
    """Return mean and percentile bootstrap (1 - alpha) confidence interval."""
    arr = np.asarray([v for v in values if v is not None and np.isfinite(v)], dtype=float)
    if len(arr) == 0:
        return {"mean": None, "ci_low": None, "ci_high": None, "n": 0}
    if len(arr) == 1:
        val = float(arr[0])
        return {"mean": val, "ci_low": val, "ci_high": val, "n": 1}
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(arr), size=(n_bootstrap, len(arr)))
    means = arr[idx].mean(axis=1)
    lo = float(np.percentile(means, 100 * (alpha / 2)))
    hi = float(np.percentile(means, 100 * (1 - alpha / 2)))
    return {"mean": float(arr.mean()), "ci_low": lo, "ci_high": hi, "n": int(len(arr))}


def assert_lower_ci_beats_baselines(
    model_ci: dict[str, float | None],
    baseline_cis: dict[str, dict[str, float | None]],
    *,
    metric: str = "pr_auc",
) -> None:
    """Require the model's lower 95% CI bound to strictly exceed every baseline upper 95% CI."""
    lo = model_ci.get("ci_low")
    if lo is None:
        raise ValueError(f"Promotion blocked: model {metric} lower CI is unavailable.")
    failures = []
    for name, bci in baseline_cis.items():
        b_upper = bci.get("ci_high")
        ref = b_upper if b_upper is not None else bci.get("mean")
        if ref is not None and lo <= ref:
            failures.append(f"{name}={ref:.4f}")
    if failures:
        raise ValueError(
            f"Promotion blocked: model {metric} lower 95% CI={lo:.4f} does not beat "
            f"baseline upper 95% CI(s): {', '.join(failures)}."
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
    threshold_options=None,
) -> dict[str, Any]:
    """Train candidates, select winner & threshold on validation ONLY, then evaluate once on test."""
    deduped, removed_dupes = deduplicate_events(events)
    train_df, val_df, test_df = chronological_split(deduped, time_col=time_col)

    X_train = train_df[feature_cols].fillna(0.0)
    y_train = train_df[target_col].to_numpy(dtype=int)
    X_val = val_df[feature_cols].fillna(0.0)
    y_val = val_df[target_col].to_numpy(dtype=int)
    X_test = test_df[feature_cols].fillna(0.0)
    y_test = test_df[target_col].to_numpy(dtype=int)

    candidate_reports: dict[str, Any] = {}
    fitted_models: dict[str, Any] = {}
    best_name = ""
    best_val_score = -1.0
    best_threshold = 0.5

    for name, estimator in candidates.items():
        base_est = clone(estimator)
        if calibrate and len(np.unique(y_train)) > 1 and len(X_train) >= 30:
            model = CalibratedClassifierCV(
                base_est,
                method="sigmoid",
                cv=[
                    (
                        tr[
                            train_df[time_col].iloc[tr].to_numpy()
                            < train_df[time_col].iloc[va[0]]
                        ],
                        va,
                    )
                    for tr, va in TimeSeriesSplit(n_splits=3).split(X_train)
                ],
                ensemble=True,
            )
        else:
            model = base_est
        model.fit(X_train, y_train)
        fitted_models[name] = model

        val_probs = model.predict_proba(X_val)[:, 1]
        try:
            thr, _ = select_threshold_on_validation(
                y_val, val_probs, **(threshold_options or {})
            )
        except ValueError as exc:
            candidate_reports[name] = {"rejected": str(exc)}
            continue
        val_metrics = compute_operator_metrics(
            y_val,
            val_probs,
            threshold=thr,
            timestamps=val_df[time_col] if time_col in val_df.columns else None,
        )
        val_cal = compute_calibration_metrics(y_val, val_probs)
        group_cv = (
            evaluate_grouped_cv(
                clone(estimator),
                X_train,
                y_train,
                train_df[group_col],
                timestamps=train_df[time_col],
            )
            if group_col in train_df.columns
            else {}
        )

        # Selection criterion: validation PR-AUC (fallback to macro_f1)
        score = (
            val_metrics["pr_auc"]
            if val_metrics["pr_auc"] is not None
            else val_metrics["macro_f1"]
        )
        candidate_reports[name] = {
            "validation_metrics": val_metrics,
            "validation_calibration": val_cal,
            "grouped_cv": group_cv,
            "selected_threshold": thr,
        }
        if score > best_val_score:
            best_val_score = score
            best_name = name
            best_threshold = thr

    # Single untouched evaluation on test set for the validation-selected winner
    if not best_name:
        raise ValueError("All candidates rejected. No deployment permitted.")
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
        evaluate_unseen_tags(
            train_df[group_col], test_df[group_col], y_test, test_probs, best_threshold
        )
        if group_col in train_df.columns and group_col in test_df.columns
        else {}
    )

    from sklearn.inspection import permutation_importance
    from sklearn.metrics import precision_recall_curve, roc_curve

    fpr, tpr, _ = roc_curve(y_test, test_probs)
    precision, recall, _ = precision_recall_curve(y_test, test_probs)

    def points(x, y):
        idx = np.unique(np.linspace(0, len(x) - 1, min(101, len(x)), dtype=int))
        return [{"x": round(float(x[i]), 5), "y": round(float(y[i]), 5)} for i in idx]

    importance = permutation_importance(
        winner_model,
        X_val,
        y_val,
        scoring="average_precision",
        n_repeats=3,
        random_state=42,
    )
    report = {
        "diagnostics": {
            "roc": points(fpr, tpr),
            "pr": points(recall, precision),
            "validation_permutation_importance": dict(
                zip(feature_cols, importance.importances_mean.tolist())
            ),
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "selection_policy": "Selected strictly on validation PR-AUC; threshold tuned on validation only; test set evaluated once.",
        "dataset_audit": {
            "raw_rows": int(len(events)),
            "duplicates_removed": int(removed_dupes),
            "deduped_rows": int(len(deduped)),
            "train_rows": int(len(train_df)),
            "val_rows": int(len(val_df)),
            "test_rows": int(len(test_df)),
        },
        "winning_model": best_name,
        "equipment_holdout": evaluate_grouped_cv(
            clone(candidates[best_name]),
            X_train,
            y_train,
            train_df["asset_id"],
            timestamps=train_df[time_col],
        )
        if "asset_id" in train_df
        else {},
        "threshold_options": threshold_options or {},
        "majority_baseline": compute_operator_metrics(
            y_test, np.full(len(y_test), float(y_train.mean() >= 0.5)), 0.5
        ),
        "baselines": compute_chattering_baselines(
            train_df,
            test_df,
            target_col=target_col,
            group_col=group_col,
        ),
        "promotion_allowed": False,
        "label_warning": "Synthetic random previous count, not a future outcome. Research diagnostic only.",
        "winning_threshold": best_threshold,
        "candidates": candidate_reports,
        "untouched_test_evaluation": {
            "metrics": test_metrics,
            "calibration": test_calibration,
            "unseen_tags": unseen_tag_metrics,
        },
    }

    if output_dir is not None:
        out_path = Path(output_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        (out_path / "chattering_comparison_report.json").write_text(
            json.dumps(report, indent=2), encoding="utf-8"
        )

    return {"report": report, "winner_model": winner_model, "winner_name": best_name}
