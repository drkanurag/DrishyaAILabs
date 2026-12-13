"""Future-only evaluation of Markov sequence models against persistence baseline."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def evaluate_future_sequence(
    future_events: pd.DataFrame,
    artifact: dict[str, Any],
    state_col: str = "alarm_type",
    asset_col: str = "asset_id",
    time_col: str = "occurred_at",
) -> dict[str, Any]:
    """Evaluate a training-only Markov artifact on strictly future events."""
    df = future_events.copy()
    df[time_col] = pd.to_datetime(df[time_col], errors="coerce", utc=True)
    df = (
        df.dropna(subset=[time_col, state_col])
        .sort_values(time_col, kind="stable")
        .reset_index(drop=True)
    )

    if len(df) < 2:
        return {
            "transitions_evaluated": 0,
            "warning": "Insufficient future events for evaluation.",
        }

    curr_states = df[state_col].astype(str).to_numpy()[:-1]
    next_states = df[state_col].astype(str).to_numpy()[1:]
    assets = (
        df[asset_col].astype(str).to_numpy()[:-1]
        if asset_col in df.columns
        else np.array([""] * len(curr_states))
    )

    top1_hits = 0
    top3_hits = 0
    persistence_hits = 0
    switch_total = 0
    switch_hits = 0
    confidences: list[float] = []
    brier_terms: list[float] = []

    from src.sequence.markov_engine import conditional_row

    for curr, nxt, asset, at in zip(curr_states, next_states, assets, df[time_col]):
        values, _, support = conditional_row(artifact, curr, asset, at)
        if not values or support < artifact.get("min_row_samples", 5):
            continue
        row = pd.Series(values).sort_values(ascending=False)
        top1 = str(row.index[0])
        top3 = [str(s) for s in row.index[:3]]
        conf = float(row.iloc[0])
        confidences.append(conf)
        brier_terms.append((conf - float(top1 == nxt)) ** 2)

        if top1 == nxt:
            top1_hits += 1
        if nxt in top3:
            top3_hits += 1
        if curr == nxt:
            persistence_hits += 1
        else:
            switch_total += 1
            non_self = row.drop(labels=[curr], errors="ignore")
            if not non_self.empty and str(non_self.index[0]) == nxt:
                switch_hits += 1

    if not confidences:
        return {"transitions_evaluated": 0, "warning": "No supported transitions"}
    n = len(confidences)
    top1_acc = float(top1_hits / n)
    top3_acc = float(top3_hits / n)
    persistence_acc = float(persistence_hits / n)
    switch_acc = float(switch_hits / switch_total) if switch_total > 0 else 0.0
    beats_persistence = top1_acc > persistence_acc

    return {
        "transitions_evaluated": len(confidences),
        "abstentions": len(curr_states) - len(confidences),
        "top1_accuracy": top1_acc,
        "top3_accuracy": top3_acc,
        "persistence_baseline_accuracy": persistence_acc,
        "beats_persistence_baseline": beats_persistence,
        "switch_only_count": switch_total,
        "switch_only_accuracy": switch_acc,
        "mean_top1_confidence": float(np.mean(confidences)) if confidences else 0.0,
        "top1_calibration_brier": float(np.mean(brier_terms)) if brier_terms else 0.0,
        "interpretive_note": (
            "Model outperforms persistence baseline on future transitions."
            if beats_persistence
            else "Top-1 accuracy does not exceed self-persistence; use top-3 distribution and switch-only predictions for operator context."
        ),
    }
