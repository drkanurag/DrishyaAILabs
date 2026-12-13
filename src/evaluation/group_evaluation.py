"""Group-based validation by equipment/tag and unseen-tag evaluation."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score
from sklearn.model_selection import GroupKFold


def evaluate_grouped_cv(
    estimator: Any,
    X: pd.DataFrame,
    y: np.ndarray,
    groups: pd.Series,
    n_splits: int = 5,
    timestamps=None,
) -> dict[str, Any]:
    """Run GroupKFold CV so no tag or equipment appears in both train and val folds."""
    unique_groups = pd.Series(groups).nunique()
    splits = min(n_splits, int(unique_groups))
    if splits < 2:
        return {"folds": 0, "warning": "Insufficient distinct groups for GroupKFold."}

    gkf = GroupKFold(n_splits=splits)
    y_arr = np.asarray(y).astype(int)
    oof_probs = np.full(len(X), np.nan)
    if timestamps is not None:
        times = pd.to_datetime(timestamps, utc=True).reset_index(drop=True)
        boundary = times.quantile(0.7)
    fold_metrics: list[dict[str, Any]] = []

    for fold_idx, (tr_idx, va_idx) in enumerate(gkf.split(X, y_arr, groups=groups)):
        if timestamps is not None:
            tr_idx = tr_idx[(times.iloc[tr_idx] < boundary).to_numpy()]
            va_idx = va_idx[(times.iloc[va_idx] >= boundary).to_numpy()]
        if not len(va_idx) or len(np.unique(y_arr[tr_idx])) < 2:
            continue
        model = clone(estimator)
        model.fit(X.iloc[tr_idx], y_arr[tr_idx])
        probs = model.predict_proba(X.iloc[va_idx])[:, 1]
        oof_probs[va_idx] = probs
        y_va = y_arr[va_idx]
        fold_metrics.append(
            {
                "fold": fold_idx + 1,
                "samples": int(len(va_idx)),
                "positive_rate": float(np.mean(y_va)),
                "roc_auc": float(roc_auc_score(y_va, probs))
                if len(np.unique(y_va)) > 1
                else None,
                "pr_auc": float(average_precision_score(y_va, probs))
                if len(np.unique(y_va)) > 1
                else None,
                "f1_at_0_5": float(
                    f1_score(y_va, (probs >= 0.5).astype(int), zero_division=0)
                ),
            }
        )

    valid = np.isfinite(oof_probs)
    if not valid.any():
        return {"folds": 0, "warning": "No supported validation folds"}
    y_arr, oof_probs = y_arr[valid], oof_probs[valid]
    return {
        "folds": len(fold_metrics),
        "evaluated_rows": len(y_arr),
        "oof_roc_auc": float(roc_auc_score(y_arr, oof_probs))
        if len(np.unique(y_arr)) > 1
        else None,
        "oof_pr_auc": float(average_precision_score(y_arr, oof_probs))
        if len(np.unique(y_arr)) > 1
        else None,
        "oof_macro_f1_at_0_5": float(
            f1_score(
                y_arr, (oof_probs >= 0.5).astype(int), average="macro", zero_division=0
            )
        ),
        "fold_details": fold_metrics,
    }


def evaluate_unseen_tags(
    train_tags: pd.Series,
    eval_tags: pd.Series,
    y_true: np.ndarray,
    y_prob: np.ndarray,
    threshold: float,
) -> dict[str, Any]:
    """Measure model generalization specifically on tags never seen during training."""
    seen_set = set(train_tags.astype(str).unique())
    unseen_mask = ~eval_tags.astype(str).isin(seen_set)
    n_unseen = int(unseen_mask.sum())
    if n_unseen == 0:
        return {
            "unseen_row_count": 0,
            "unseen_row_rate": 0.0,
            "warning": "No unseen tags present in evaluation slice.",
        }

    y_u = np.asarray(y_true)[unseen_mask.to_numpy()].astype(int)
    p_u = np.asarray(y_prob)[unseen_mask.to_numpy()].astype(float)
    pred_u = (p_u >= threshold).astype(int)
    return {
        "unseen_row_count": n_unseen,
        "unseen_row_rate": float(n_unseen / max(len(eval_tags), 1)),
        "unseen_unique_tags": int(eval_tags[unseen_mask].nunique()),
        "macro_f1": float(f1_score(y_u, pred_u, average="macro", zero_division=0)),
        "roc_auc": float(roc_auc_score(y_u, p_u)) if len(np.unique(y_u)) > 1 else None,
        "pr_auc": float(average_precision_score(y_u, p_u))
        if len(np.unique(y_u)) > 1
        else None,
    }
