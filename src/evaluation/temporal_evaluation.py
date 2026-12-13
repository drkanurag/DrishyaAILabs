"""Chronological evaluation, deduplication, operational threshold selection, and operator-focused metrics."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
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
    cols = subset or [c for c in ["site_id", "source_event_id", "tag_name", "occurred_at", "alarm_type", "state"] if c in df.columns]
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


def select_operational_threshold(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    false_positive_cost: float = 1.0,
    false_negative_cost: float = 5.0,
    minimum_specificity: float = 0.70,
) -> dict[str, Any]:
    """Select threshold on validation data minimizing operational cost subject to minimum specificity."""
    y_arr = np.asarray(y_true).astype(int)
    p_arr = np.asarray(y_prob).astype(float)
    best: dict[str, Any] | None = None

    for threshold in np.linspace(0.01, 0.99, 99):
        predictions = (p_arr >= threshold).astype(int)
        tn, fp, fn, tp = confusion_matrix(y_arr, predictions, labels=[0, 1]).ravel()
        specificity = tn / (tn + fp) if (tn + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        if specificity < minimum_specificity or recall <= 0.0:
            continue
        cost = false_positive_cost * fp + false_negative_cost * fn
        candidate = {
            "threshold": float(round(threshold, 2)),
            "specificity": float(specificity),
            "recall": float(recall),
            "cost": float(cost),
            "macro_f1": float(f1_score(y_arr, predictions, average="macro", zero_division=0)),
        }
        if best is None or cost < best["cost"]:
            best = candidate

    if best is None:
        raise ValueError(f"No threshold satisfies operational constraints (minimum_specificity={minimum_specificity})")
    return best


def select_threshold_on_validation(
    y_val: np.ndarray,
    y_prob_val: np.ndarray,
    min_thr: float = 0.15,
    max_thr: float = 0.85,
    step: float = 0.01,
    minimum_specificity: float = 0.70,
    false_positive_cost: float = 1.0,
    false_negative_cost: float = 5.0,
) -> tuple[float, list[dict[str, float]]]:
    """Select decision threshold strictly on validation predictions, avoiding all-positive collapse."""
    y_arr = np.asarray(y_val).astype(int)
    p_arr = np.asarray(y_prob_val).astype(float)
    sweep: list[dict[str, float]] = []

    for thr in np.round(np.arange(min_thr, max_thr + 1e-9, step), 2):
        preds = (p_arr >= thr).astype(int)
        tn, fp, fn, tp = confusion_matrix(y_arr, preds, labels=[0, 1]).ravel()
        spec = float(tn / (tn + fp)) if (tn + fp) > 0 else 0.0
        f1 = float(f1_score(y_arr, preds, average="macro", zero_division=0))
        prec = float(precision_score(y_arr, preds, zero_division=0))
        rec = float(recall_score(y_arr, preds, zero_division=0))
        cost = float(false_positive_cost * fp + false_negative_cost * fn)
        sweep.append({"threshold": float(thr), "macro_f1": f1, "precision": prec, "recall": rec, "specificity": spec, "cost": cost})

    try:
        best = select_operational_threshold(
            y_arr,
            p_arr,
            false_positive_cost=false_positive_cost,
            false_negative_cost=false_negative_cost,
            minimum_specificity=minimum_specificity,
        )
        return float(best["threshold"]), sweep
    except ValueError:
        # Fallback: pick non-degenerate threshold maximizing balanced_accuracy / macro_f1 (never all-positive)
        valid = [s for s in sweep if 0.0 < s["specificity"] < 1.0 and 0.0 < s["recall"] < 1.0]
        pool = valid or sweep
        best_row = max(pool, key=lambda r: (r["macro_f1"], r["specificity"]))
        return float(best_row["threshold"]), sweep


def compute_operator_metrics(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    threshold: float,
    timestamps: pd.Series | None = None,
    operator_count: int = 2,
    lead_time_minutes: np.ndarray | None = None,
) -> dict[str, Any]:
    """Compute binary classification + operational metrics (specificity, balanced accuracy, false alerts/op-hr)."""
    y_arr = np.asarray(y_true).astype(int)
    p_arr = np.asarray(y_prob).astype(float)
    y_pred = (p_arr >= threshold).astype(int)

    tn, fp, fn, tp = confusion_matrix(y_arr, y_pred, labels=[0, 1]).ravel()
    report = classification_report(y_arr, y_pred, output_dict=True, zero_division=0)
    specificity = float(tn / (tn + fp)) if (tn + fp) > 0 else 0.0
    precision = float(precision_score(y_arr, y_pred, zero_division=0))
    recall = float(recall_score(y_arr, y_pred, zero_division=0))
    bal_acc = float(balanced_accuracy_score(y_arr, y_pred)) if len(np.unique(y_arr)) > 1 else 0.0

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
        "precision": precision,
        "recall": recall,
        "specificity": specificity,
        "balanced_accuracy": bal_acc,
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
