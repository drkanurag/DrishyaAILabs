"""Unit and ML tests for leakage-free evaluation, calibration, Markov sequence, and tag registry."""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.evaluation.calibration import apply_abstention, compute_calibration_metrics
from src.evaluation.group_evaluation import evaluate_unseen_tags
from src.evaluation.temporal_evaluation import (
    chronological_split,
    deduplicate_events,
    select_threshold_on_validation,
)
from src.models.tag_registry import resolve_alarm_type
from src.sequence.markov_engine import (
    build_transition_matrix,
    fit_hierarchical_markov_artifact,
)
from src.sequence.sequence_evaluator import evaluate_future_sequence


def test_deduplicate_and_chronological_split_order() -> None:
    df = pd.DataFrame(
        {
            "site_id": ["s1", "s1", "s1", "s1", "s1"],
            "tag_name": ["PI-1", "PI-1", "TI-2", "FI-3", "LI-4"],
            "alarm_type": ["Pressure", "Pressure", "Temperature", "Flow", "Level"],
            "state": ["ACTIVE"] * 5,
            "occurred_at": [
                "2026-01-01T00:00:00Z",
                "2026-01-01T00:00:00Z",  # duplicate
                "2026-01-01T02:00:00Z",
                "2026-01-01T01:00:00Z",  # out of order
                "2026-01-01T03:00:00Z",
            ],
        }
    )
    deduped, removed = deduplicate_events(df)
    assert removed == 1
    assert len(deduped) == 4

    tr, va, te = chronological_split(deduped, train_frac=0.5, val_frac=0.25)
    assert tr["occurred_at"].max() <= va["occurred_at"].min()
    assert va["occurred_at"].max() <= te["occurred_at"].min()


def test_validation_threshold_and_unseen_tags() -> None:
    y_val = np.array([0, 0, 1, 1, 0, 1])
    p_val = np.array([0.1, 0.2, 0.8, 0.7, 0.3, 0.9])
    thr, sweep = select_threshold_on_validation(y_val, p_val)
    assert 0.15 <= thr <= 0.85
    assert len(sweep) > 10

    unseen = evaluate_unseen_tags(
        pd.Series(["PI-1", "TI-2"]),
        pd.Series(["PI-1", "NEW-TAG"]),
        np.array([0, 1]),
        np.array([0.2, 0.85]),
        threshold=0.5,
    )
    assert unseen["unseen_row_count"] == 1


def test_calibration_and_abstention() -> None:
    cal = compute_calibration_metrics(
        np.array([0, 1, 0, 1]), np.array([0.1, 0.9, 0.2, 0.8])
    )
    assert 0.0 <= cal["brier_score"] < 0.1
    assert 0.0 <= cal["ece"] <= 1.0

    abstained = apply_abstention(
        np.array([[0.4, 0.35, 0.25], [0.85, 0.1, 0.05]]),
        ["L1", "L2", "L3"],
        min_confidence=0.55,
    )
    assert abstained[0]["abstained"] is True
    assert abstained[0]["predicted_label"] == "ABSTAIN_REVIEW_REQUIRED"
    assert abstained[1]["abstained"] is False
    assert abstained[1]["predicted_label"] == "L1"


def test_markov_no_wraparound_and_future_eval() -> None:
    df = pd.DataFrame(
        {
            "alarm_type": ["Pressure", "Level", "Flow", "Temperature"],
            "asset_id": ["P-1", "P-1", "P-1", "P-1"],
            "occurred_at": [
                "2026-01-01T00:00:00Z",
                "2026-01-01T00:05:00Z",
                "2026-01-01T00:10:00Z",
                "2026-01-01T00:15:00Z",
            ],
        }
    )
    counts, probs = build_transition_matrix(df, min_row_samples=1)
    # Exactly 3 transitions (no wrap-around from Temperature -> Pressure)
    assert int(counts.to_numpy().sum()) == 3
    assert int(counts.loc["Temperature", "Pressure"]) == 0
    assert np.allclose(probs.sum(axis=1), 1.0)

    artifact = fit_hierarchical_markov_artifact(
        df, min_asset_transitions=2, min_row_samples=1
    )
    ev = evaluate_future_sequence(df, artifact)
    assert ev["transitions_evaluated"] == 3
    assert "persistence_baseline_accuracy" in ev


def test_deterministic_tag_registry() -> None:
    res = resolve_alarm_type("PI-204A")
    assert res["alarm_type"] == "Pressure"
    assert res["is_uncertain"] is False


def test_operational_threshold_prevents_all_positive_collapse() -> None:
    import pytest
    from src.evaluation.temporal_evaluation import select_operational_threshold

    y_true = np.array([0, 0, 0, 0, 1, 1, 1, 1, 1, 1])
    y_prob = np.array([0.2, 0.3, 0.4, 0.85, 0.6, 0.7, 0.75, 0.8, 0.9, 0.95])
    best = select_operational_threshold(y_true, y_prob, minimum_specificity=0.75)
    assert best["specificity"] >= 0.75
    assert best["threshold"] > 0.40

    # When all probabilities are >= 0.90, minimum_specificity=0.75 cannot be satisfied
    with pytest.raises(ValueError, match="operational constraints"):
        select_operational_threshold(
            y_true, np.full(10, 0.95), minimum_specificity=0.75
        )


def test_flood_hysteresis_and_chattering_definition() -> None:
    from backend.services.analytics import (
        compute_chattering_tags,
        compute_flood_windows,
    )

    base = pd.Timestamp("2026-01-01T23:55:00Z")
    # 11 events on CONSOLE-A across midnight, plus 2 on CONSOLE-B
    rows = [
        {
            "tag_name": "PI-204A",
            "asset_id": "P-204",
            "console_id": "CONSOLE-A",
            "priority": "HIGH",
            "occurred_at_dt": base + pd.Timedelta(seconds=30 * i),
        }
        for i in range(11)
    ] + [
        {
            "tag_name": "TI-1",
            "asset_id": "HX-1",
            "console_id": "CONSOLE-B",
            "priority": "LOW",
            "occurred_at_dt": base + pd.Timedelta(minutes=i),
        }
        for i in range(2)
    ]
    df = pd.DataFrame(rows)
    floods = compute_flood_windows(df, entry_threshold=10, exit_threshold=5)
    assert len(floods) == 1
    assert floods[0]["console_id"] == "CONSOLE-A"
    assert floods[0]["alarm_count"] == 11

    chatter = compute_chattering_tags(df, min_repeats_30m=3)
    assert len(chatter) == 1
    assert chatter[0]["total_events"] == 11
    assert chatter[0]["repeated_occurrences"] == 10


def test_operational_repetition_does_not_imply_case_repetition():
    from datetime import timedelta

    import pandas as pd

    from backend.services.analytics import compute_chattering_tags
    from backend.services.sagd_windows import repeated_episodes

    base = pd.Timestamp("2026-12-14T12:00:00Z")
    times = [base + pd.Timedelta(minutes=n) for n in (0, 10, 20)]
    events = pd.DataFrame(
        [
            {"tag_name": "P-1", "asset_id": "A", "console_id": "B", "occurred_at_dt": t}
            for t in times
        ]
    )
    operational = compute_chattering_tags(events)
    assert len(operational) == 1
    assert operational[0]["peak_30m_repeats"] == 2
    assert repeated_episodes(times, timedelta(seconds=60), 3) == (0, 0, 0)
