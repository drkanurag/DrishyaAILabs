"""Probability calibration, Brier score, ECE, and low-confidence abstention."""

from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.metrics import brier_score_loss


def compute_calibration_metrics(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    n_bins: int = 10,
) -> dict[str, Any]:
    """Compute Brier score, Expected Calibration Error (ECE), and bin breakdown."""
    y_arr = np.asarray(y_true).astype(int)
    p_arr = np.clip(np.asarray(y_prob).astype(float), 0.0, 1.0)
    brier = float(brier_score_loss(y_arr, p_arr))

    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    reliability_bins: list[dict[str, float | int]] = []
    n = max(len(y_arr), 1)

    for i in range(n_bins):
        lo, hi = bins[i], bins[i + 1]
        if i == n_bins - 1:
            mask = (p_arr >= lo) & (p_arr <= hi)
        else:
            mask = (p_arr >= lo) & (p_arr < hi)
        count = int(mask.sum())
        if count == 0:
            continue
        avg_conf = float(p_arr[mask].mean())
        emp_acc = float(y_arr[mask].mean())
        ece += (count / n) * abs(emp_acc - avg_conf)
        reliability_bins.append(
            {
                "bin_lower": float(round(lo, 2)),
                "bin_upper": float(round(hi, 2)),
                "count": count,
                "mean_predicted_prob": avg_conf,
                "empirical_positive_rate": emp_acc,
            }
        )

    return {
        "brier_score": brier,
        "ece": float(ece),
        "n_bins": n_bins,
        "bins": reliability_bins,
    }


def apply_abstention(
    class_probs: np.ndarray,
    class_labels: list[str],
    min_confidence: float = 0.55,
) -> list[dict[str, Any]]:
    """Return predictions with explicit abstention when max class probability is below threshold."""
    results: list[dict[str, Any]] = []
    probs = np.asarray(class_probs, dtype=float)
    for row in probs:
        best_idx = int(np.argmax(row))
        confidence = float(row[best_idx])
        abstained = confidence < min_confidence
        results.append(
            {
                "predicted_label": "ABSTAIN_REVIEW_REQUIRED"
                if abstained
                else class_labels[best_idx],
                "top_candidate": class_labels[best_idx],
                "confidence": confidence,
                "abstained": abstained,
                "abstention_threshold": min_confidence,
            }
        )
    return results
