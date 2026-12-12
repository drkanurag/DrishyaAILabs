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
    precision_score,
    recall_score,
    roc_auc_score,
)


def deduplicate_events(
    df: pd.DataFrame,
    subset: list[str] | None = None,
) -> tuple[pd.DataFrame, int]:
    """Remove exact/feature duplicates prior to splitting to prevent leakage."""
    if df.empty:
        return df.copy(), 0
    cols = subset or [c for c in ["site_id", "tag_name", "occurred_at", "alarm_type", "state"] if c in df.columns]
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
    ordered = ordered.dropna(subset=[time_col]).sort_values(time_col).reset_index(drop=True)

    n = len(ordered)
    train_end = max(1, int(n * train_frac))
    val_end = max(train_end + 1, int(n * (train_frac + val_frac)))
    val_end = min(val_end, n - 1) if n >= 3 else n

    train_df = ordered.iloc[:train_end].copy()
    val_df = ordered.iloc[train_end:val_end].copy()
    test_df = ordered.iloc[val_end:].copy()
    return train_df, val_df, test_df


def select_threshold_on_validation(
    y_val: np.ndarray,
    y_prob_val: np.ndarray,
    min_thr: float = 0.15,
    max_thr: float = 0.85,
    step: float = 0.01,
) -> tuple[float, list[dict[str, float]]]:
    """Select decision threshold strictly on validation predictions (never test)."""
    y_arr = np.asarray(y_val).astype(int)
    p_arr = np.asarray(y_prob_val).astype(float)
    best_thr = 0.5
    best_f1 = -1.0
    sweep: list[dict[str, float]] = []

    for thr in np.round(np.arange(min_thr, max_thr + 1e-9, step), 2):
        preds = (p_arr >= thr).astype(int)
        f1 = float(f1_score(y_arr, preds, zero_division=0))
        prec = float(precision_score(y_arr, preds, zero_division=0))
        rec = float(recall_score(y_arr, preds, zero_division=0))
        sweep.append({"threshold": float(thr), "f1": f1, "precision": prec, "recall": rec})
        if f1 > best_f1:
            best_f1 = f1
            best_thr = float(thr)
    return best_thr, sweep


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
    pr_auc = float(average_precision_score(y_arr, p_arr)) if len(np.unique(y_arr)) > 1 else None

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
        "macro_f1": float(f1_score(y_arr, y_pred, average="macro", zero_division=0)),
        "binary_f1": float(f1_score(y_arr, y_pred, zero_division=0)),
        "roc_auc": roc_auc,
        "pr_auc": pr_auc,
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "per_class": {
            "0": report.get("0", {}),
            "1": report.get("1", {}),
        },
        "false_alerts_per_operator_hour": false_alerts_per_op_hr,
        "mean_prediction_lead_time_minutes": avg_lead_time_min,
    }
