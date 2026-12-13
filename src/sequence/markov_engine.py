"""Chronological Markov transition engine with per-asset and plant-level fallback models."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

DEFAULT_STATES = ["Others", "Level", "Flow", "Pressure", "Temperature"]


def build_transition_matrix(
    events: pd.DataFrame,
    state_col: str = "alarm_type",
    time_col: str = "occurred_at",
    states: list[str] | None = None,
    min_row_samples: int = 5,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build count and row-stochastic transition probability matrices in strict time order.

    Never wraps the last event back to the first event.
    """
    if events.empty or len(events) < 2:
        cats = states or DEFAULT_STATES
        zeros = pd.DataFrame(0, index=cats, columns=cats, dtype=int)
        uniform = pd.DataFrame(1.0 / len(cats), index=cats, columns=cats, dtype=float)
        return zeros, uniform

    df = events.copy()
    df[time_col] = pd.to_datetime(df[time_col], errors="coerce", utc=True)
    df = (
        df.dropna(subset=[time_col, state_col])
        .sort_values(time_col, kind="stable")
        .reset_index(drop=True)
    )

    cats = states or sorted(
        set(DEFAULT_STATES) | set(df[state_col].astype(str).unique())
    )
    seq = df[state_col].astype(str).to_numpy()
    if len(seq) < 2:
        zeros = pd.DataFrame(0, index=cats, columns=cats, dtype=int)
        uniform = pd.DataFrame(1.0 / len(cats), index=cats, columns=cats, dtype=float)
        return zeros, uniform

    curr = seq[:-1]
    nxt = seq[1:]

    counts = pd.crosstab(
        pd.Categorical(curr, categories=cats),
        pd.Categorical(nxt, categories=cats),
        dropna=False,
    )
    counts.index = cats
    counts.columns = cats

    row_sums = counts.sum(axis=1)
    probs = counts.div(row_sums.replace(0, np.nan), axis=0)
    # Fallback to uniform for rows below minimum sample safeguard
    for state in cats:
        if row_sums.loc[state] < min_row_samples:
            # Blend or fallback to uniform when sample count is insufficient
            if row_sums.loc[state] == 0:
                probs.loc[state] = 1.0 / len(cats)
    probs = probs.fillna(1.0 / len(cats))
    return counts.astype(int), probs.astype(float)


def fit_hierarchical_markov_artifact(
    train_events: pd.DataFrame,
    state_col: str = "alarm_type",
    asset_col: str = "asset_id",
    time_col: str = "occurred_at",
    min_asset_transitions: int = 25,
    min_row_samples: int = 5,
    model_version: str = "2.0.0",
) -> dict[str, Any]:
    """Fit plant-level and per-asset Markov transition models strictly on training data."""
    df = train_events.copy()
    df[time_col] = pd.to_datetime(df[time_col], errors="coerce", utc=True)
    df = (
        df.dropna(subset=[time_col, state_col])
        .sort_values(time_col, kind="stable")
        .reset_index(drop=True)
    )

    states = sorted(set(DEFAULT_STATES) | set(df[state_col].astype(str).unique()))
    plant_counts, plant_probs = build_transition_matrix(
        df,
        state_col=state_col,
        time_col=time_col,
        states=states,
        min_row_samples=min_row_samples,
    )

    # Same prediction target at every level: next plant event, conditioned on current context.
    pairs = df.assign(
        next_state=df[state_col].shift(-1), shift_utc=df[time_col].dt.hour // 8
    ).iloc[:-1]

    def matrices(column, minimum):
        result = {}
        if column not in pairs:
            return result
        for key, group in pairs.groupby(column):
            if len(group) < minimum:
                continue
            counts = pd.crosstab(group[state_col], group.next_state).reindex(
                columns=states, fill_value=0
            )
            support = counts.sum(axis=1)
            probs = counts.div(support, axis=0).loc[support >= min_row_samples]
            result[str(key)] = {
                "transitions": len(group),
                "probability_matrix": probs.to_dict("index"),
                "count_matrix": counts.to_dict("index"),
            }
        return result

    asset_models = matrices(asset_col, min_asset_transitions)
    shift_models = matrices("shift_utc", min_row_samples)
    return {
        "model_name": "drishya_markov_sequence",
        "model_version": model_version,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "states": states,
        "min_asset_transitions": min_asset_transitions,
        "min_row_samples": min_row_samples,
        "plant_transitions": int(max(len(df) - 1, 0)),
        "plant_probability_matrix": plant_probs.to_dict(orient="index"),
        "plant_count_matrix": plant_counts.to_dict(orient="index"),
        "asset_models": asset_models,
        "shift_models": shift_models,
    }


def save_markov_artifact(artifact: dict[str, Any], path: Path | str) -> Path:
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(artifact, indent=2), encoding="utf-8")
    return dest


def conditional_row(artifact, state, asset, at):
    for scope, key in [("asset", str(asset)), ("shift", str(at.hour // 8))]:
        model = artifact.get(scope + "_models", {}).get(key, {})
        counts = model.get("count_matrix", {}).get(state, {})
        if (
            sum(counts.values()) >= artifact.get("min_row_samples", 5)
            and state in model["probability_matrix"]
        ):
            return (
                model["probability_matrix"][state],
                scope + ":" + key,
                sum(counts.values()),
            )
    n = sum(artifact.get("plant_count_matrix", {}).get(state, {}).values())
    return artifact["plant_probability_matrix"].get(state, {}), "plant_fallback", n
