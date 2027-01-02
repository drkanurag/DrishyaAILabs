"""Regression tests for Finding 08: in-sample labeling and chronological Markov holdout."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.sagd_markov import STATES, _build_transition_matrices, run_markov_analysis


def _make_synthetic_viz(holdout_tail_states: list[str]) -> pd.DataFrame:
    # 16 early rows spanning all 5 states with distinct timestamps, 4 tied at the 80% boundary,
    # and 4 final holdout rows strictly after the boundary.
    rows = []
    base = pd.Timestamp("2025-01-01T00:00:00")
    early_states = [
        "Others", "Level", "Flow", "Pressure", "Temperature",
        "Level", "Flow", "Pressure", "Temperature", "Others",
        "Flow", "Pressure", "Temperature", "Others", "Level",
        "Pressure",
    ]
    for i, state in enumerate(early_states):
        rows.append(
            {
                "Date Timestamp": base + pd.Timedelta(minutes=i),
                "Sheet_Order": i,
                "Naming": state,
                "Is_Evaporator": (i % 2 == 0),
            }
        )
    # 4 tied timestamps straddling the 80% index (16..19 -> all kept on train side)
    tie_ts = base + pd.Timedelta(minutes=100)
    for j, state in enumerate(["Others", "Level", "Flow", "Pressure"]):
        rows.append(
            {
                "Date Timestamp": tie_ts,
                "Sheet_Order": 16 + j,
                "Naming": state,
                "Is_Evaporator": True,
            }
        )
    # 5 strict holdout rows
    for k, state in enumerate(holdout_tail_states):
        rows.append(
            {
                "Date Timestamp": base + pd.Timedelta(minutes=200 + k),
                "Sheet_Order": 20 + k,
                "Naming": state,
                "Is_Evaporator": (k % 2 == 0),
            }
        )
    return pd.DataFrame(rows)


def test_markov_analysis_labels_in_sample_and_keeps_holdout_isolated(
    tmp_path: Path,
) -> None:
    viz_a = _make_synthetic_viz(["Temperature", "Temperature", "Temperature", "Temperature", "Temperature"])
    viz_b = _make_synthetic_viz(["Flow", "Level", "Others", "Pressure", "Flow"])
    counts_a, probs_a = _build_transition_matrices(viz_a["Naming"], wrap_around=True)
    counts_b, probs_b = _build_transition_matrices(viz_b["Naming"], wrap_around=True)

    res_a = run_markov_analysis(viz_a, counts_a, probs_a, tmp_path / "a")
    res_b = run_markov_analysis(viz_b, counts_b, probs_b, tmp_path / "b")

    for section in (
        "published_workbook_matrix",
        "chronological_full_plant",
        "chronological_evaporator_only",
    ):
        ev = res_a[section]["evaluation"]
        assert ev["evaluation_type"] == "IN_SAMPLE_DESCRIPTIVE_ONLY"

    holdout_a = res_a["holdout_chronological_evaluation"]
    holdout_b = res_b["holdout_chronological_evaluation"]
    assert holdout_a is not None
    assert holdout_a["evaluation_type"] == "CHRONOLOGICAL_HOLDOUT"
    assert holdout_a["tie_policy"] == "equal_timestamps_kept_together_on_train_side"
    assert holdout_a["transitions_evaluated"] == 4
    assert holdout_b["transitions_evaluated"] == 4
    # Changing held-out outcomes must leave the training probabilities identical.
    assert holdout_a["train_probabilities"] == holdout_b["train_probabilities"]
    assert list(probs_a.loc[STATES, STATES].columns) == STATES
