"""Chronological evaluation, deduplication, and operator-focused metrics."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import (
    average_precision_score,
    classification_report,
    confusion_matrix,
    f1_score,
    roc_auc_score,
)


def deduplicate_events(
    df: pd.DataFrame,
    subset: list[str] | None = None,
) -> tuple[pd.DataFrame, int]:
    """Remove exact/feature duplicates prior to splitting to prevent leakage."""
    if df.empty:
        return df.copy(), 0
    cols = subset or [
        c
        for c in ["site_id", "tag_name", "occurred_at", "alarm_type", "state"]
        if c in df.columns
    ]
    if subset is None and "source_event_id" in df:
        cols = [k for k in ("site_id", "source_event_id") if k in df]
    if not cols:
        cols = list(df.columns)
    before = len(df)
    deduped = df.drop_duplicates(subset=cols, keep="first").reset_index(drop=True)
    return deduped, before - len(deduped)


def chronological_split(
    df: pd.DataFrame,
    time_col: str = "occurred_at",
    train_frac: float = 0.65,
    val_frac: float = 0.15,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Split strictly by time into train, validation, and untouched test sets."""
    if df.empty:
        return df.copy(), df.copy(), df.copy()
    ordered = df.copy()
    ordered[time_col] = pd.to_datetime(ordered[time_col], errors="coerce", utc=True)
    ordered = (
        ordered.dropna(subset=[time_col])
        .sort_values(time_col, kind="stable")
        .reset_index(drop=True)
    )

    n = len(ordered)
    train_end = max(1, int(n * train_frac))
    val_end = max(train_end + 1, int(n * (train_frac + val_frac)))
    val_end = min(val_end, n - 1) if n >= 3 else n

    for boundary in [train_end, val_end]:
        if (
            boundary < n
            and ordered[time_col].iloc[boundary - 1] == ordered[time_col].iloc[boundary]
        ):
            first = int(
                ordered[time_col].searchsorted(ordered[time_col].iloc[boundary])
            )
            if boundary == train_end:
                train_end = first
            else:
                val_end = first
    train_df = ordered.iloc[:train_end].copy()
    val_df = ordered.iloc[train_end:val_end].copy()
    test_df = ordered.iloc[val_end:].copy()
    return train_df, val_df, test_df


def select_threshold_on_validation(
    y_val: np.ndarray,
    y_prob_val: np.ndarray,
    min_thr=0.01,
    max_thr=0.99,
    step=0.01,
    minimum_specificity=0.70,
    false_positive_cost=1.0,
    false_negative_cost=5.0,
):
    y = np.asarray(y_val)
    p = np.asarray(y_prob_val)
    if set(y) != {0, 1} or not np.isfinite(p).all() or (p < 0).any() or (p > 1).any():
        raise ValueError("Validation needs both classes and finite probabilities")
    sweep = []
    for thr in np.arange(min_thr, max_thr + 1e-9, step):
        preds = p >= thr
        tn, fp, fn, tp = map(int, confusion_matrix(y, preds, labels=[0, 1]).ravel())
        specificity = tn / (tn + fp)
        valid = bool(
            preds.any()
            and not preds.all()
            and specificity >= minimum_specificity
            and tp > 0
        )
        sweep.append(
            dict(
                threshold=float(thr),
                specificity=specificity,
                recall=tp / (tp + fn),
                eligible=valid,
                cost=fp * false_positive_cost + fn * false_negative_cost,
            )
        )
    eligible = [x for x in sweep if x["eligible"]]
    if not eligible:
        raise ValueError("No non-degenerate threshold meets operational constraints")
    return min(eligible, key=lambda x: (x["cost"], -x["specificity"]))[
        "threshold"
    ], sweep


def select_operational_threshold(
    y_true: np.ndarray,
    y_probability: np.ndarray,
    minimum_specificity: float = 0.70,
) -> dict[str, float]:
    """RESEARCH ONLY: selects a threshold meeting specificity and TP > 0.

    Does NOT enforce the operational release recall gate (>= 90%). Do not use
    this helper to declare a model eligible for operational deployment.
    """
    threshold, sweep = select_threshold_on_validation(
        y_true,
        y_probability,
        minimum_specificity=minimum_specificity,
    )
    selected = dict(
        next(candidate for candidate in sweep if candidate["threshold"] == threshold)
    )
    selected["research_only"] = True
    selected["enforces_release_recall_gate"] = False
    return selected


def compute_operator_metrics(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    threshold: float,
    timestamps: pd.Series | None = None,
    operator_count: int = 2,
    lead_time_minutes: np.ndarray | None = None,
) -> dict[str, Any]:
    """Compute binary classification + operational metrics (false alerts/op-hr, lead time)."""
    y_arr = np.asarray(y_true).astype(int)
    p_arr = np.asarray(y_prob).astype(float)
    y_pred = (p_arr >= threshold).astype(int)

    tn, fp, fn, tp = confusion_matrix(y_arr, y_pred, labels=[0, 1]).ravel()
    report = classification_report(y_arr, y_pred, output_dict=True, zero_division=0)

    roc_auc = float(roc_auc_score(y_arr, p_arr)) if len(np.unique(y_arr)) > 1 else None
    pr_auc = (
        float(average_precision_score(y_arr, p_arr))
        if len(np.unique(y_arr)) > 1
        else None
    )

    false_alerts_per_op_hr: float | None = None
    if timestamps is not None and len(timestamps) >= 2:
        ts = pd.to_datetime(timestamps, errors="coerce", utc=True).dropna()
        if len(ts) >= 2:
            span_hours = max((ts.max() - ts.min()).total_seconds() / 3600.0, 1e-6)
            false_alerts_per_op_hr = float(fp / (span_hours * max(operator_count, 1)))

    avg_lead_time_min: float | None = None
    if lead_time_minutes is not None:
        mask = (y_arr == 1) & (y_pred == 1)
        if np.any(mask):
            avg_lead_time_min = float(np.mean(np.asarray(lead_time_minutes)[mask]))

    return {
        "threshold": float(threshold),
        "specificity": float(tn / max(1, tn + fp)),
        "recall": float(tp / max(1, tp + fn)),
        "precision": float(tp / max(1, tp + fp)),
        "balanced_accuracy": float((tn / max(1, tn + fp) + tp / max(1, tp + fn)) / 2),
        "degenerate": len(set(y_pred)) < 2,
        "macro_f1": float(f1_score(y_arr, y_pred, average="macro", zero_division=0)),
        "binary_f1": float(f1_score(y_arr, y_pred, zero_division=0)),
        "roc_auc": roc_auc,
        "pr_auc": pr_auc,
        "confusion_matrix": {
            "tn": int(tn),
            "fp": int(fp),
            "fn": int(fn),
            "tp": int(tp),
        },
        "per_class": {
            "0": report.get("0", {}),
            "1": report.get("1", {}),
        },
        "false_alerts_per_operator_hour": false_alerts_per_op_hr,
        "mean_prediction_lead_time_minutes": avg_lead_time_min,
    }
