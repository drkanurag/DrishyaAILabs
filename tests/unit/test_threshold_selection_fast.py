"""Unit tests for O(N log N) threshold selection, strict release gate, and fingerprinting."""

from __future__ import annotations

import time

import numpy as np
import pytest

from src.models.train_sagd_chattering import (
    deployment_eligible,
    feature_fingerprint,
    find_best_threshold,
    metrics_for,
    select_threshold,
)


def _exhaustive_oracle(y, probs, min_recall=0.90, min_specificity=0.70):
    best = None
    for t in np.unique(probs):
        m = metrics_for(y, probs, float(t))
        if m["recall"] >= min_recall and (m["specificity"] or 0.0) >= min_specificity:
            rank = (m["f1"], m["specificity"], -m["threshold"])
            if best is None or rank > best[0]:
                best = (rank, m)
    return None if best is None else best[1]


def test_find_best_threshold_validates_inputs() -> None:
    with pytest.raises(ValueError, match="Invalid"):
        find_best_threshold([0, 1], [0.5])
    with pytest.raises(ValueError, match="finite"):
        find_best_threshold([0, 1], [0.2, float("nan")])
    with pytest.raises(ValueError, match="finite"):
        find_best_threshold([0, 1], [0.2, float("inf")])
    with pytest.raises(ValueError, match="between 0 and 1"):
        find_best_threshold([0, 1], [-0.01, 0.9])
    with pytest.raises(ValueError, match="between 0 and 1"):
        find_best_threshold([0, 1], [0.1, 1.01])


def test_find_best_threshold_handles_edge_cases() -> None:
    assert (
        find_best_threshold([1, 1, 1], [0.5, 0.7, 0.9])["status"]
        == "INSUFFICIENT_CLASS_SUPPORT"
    )
    assert (
        find_best_threshold([0, 0, 1, 1], [0.5, 0.5, 0.5, 0.5])["status"]
        == "NO_ACCEPTABLE_THRESHOLD"
    )
    exact = find_best_threshold([0, 0, 1, 1], [0.0, 0.0, 1.0, 1.0])
    assert exact["status"] == "CANDIDATE_FOUND"
    assert exact["candidate"]["threshold"] == 1.0
    assert exact["candidate"]["recall"] == 1.0
    assert exact["candidate"]["specificity"] == 1.0

    zero_ok = find_best_threshold(
        [0, 1], [0.0, 0.0], minimum_recall=1.0, minimum_specificity=0.0
    )
    assert zero_ok["status"] == "CANDIDATE_FOUND"
    assert zero_ok["candidate"]["threshold"] == 0.0


def test_select_threshold_matches_exhaustive_oracle_on_random_trials() -> None:
    rng = np.random.default_rng(123)
    for _ in range(15):
        y = rng.integers(0, 2, size=80)
        p = np.round(rng.uniform(0.0, 1.0, size=80), 2)  # deliberate ties
        # Make positive class slightly separated on half the trials.
        p = np.clip(p + 0.35 * y - 0.15, 0.0, 1.0)
        oracle = _exhaustive_oracle(y, p)
        fast = select_threshold(y, p)
        if oracle is None:
            assert fast["status"] == "NO_ACCEPTABLE_THRESHOLD"
        else:
            assert fast["status"] == "CANDIDATE_FOUND"
            assert fast["candidate"]["threshold"] == pytest.approx(oracle["threshold"])
            assert fast["candidate"]["f1"] == pytest.approx(oracle["f1"])
            assert fast["candidate"]["specificity"] == pytest.approx(
                oracle["specificity"]
            )


def test_find_best_threshold_handles_100k_scores_quickly() -> None:
    rng = np.random.default_rng(7)
    n = 100_000
    y = rng.integers(0, 2, size=n)
    p = np.clip(rng.normal(loc=0.25 + 0.5 * y, scale=0.18, size=n), 0.0, 1.0)
    started = time.perf_counter()
    res = find_best_threshold(y, p)
    elapsed = time.perf_counter() - started
    assert res["status"] == "CANDIDATE_FOUND"
    assert elapsed < 5.0


def test_deployment_eligible_blocks_always_positive_and_simulated_models() -> None:
    ok_meta = {
        "independent_validation": True,
        "operational_data": True,
        "verified_artifact": True,
        "beats_required_baselines": True,
    }
    assert deployment_eligible({"recall": 0.92, "specificity": 0.75}, ok_meta) is True
    # Always-positive model has recall 1.0 but specificity 0.0 -> rejected.
    assert deployment_eligible({"recall": 1.0, "specificity": 0.0}, ok_meta) is False
    # Simulated model cannot pass operational gate.
    assert (
        deployment_eligible(
            {"recall": 0.95, "specificity": 0.85},
            {**ok_meta, "operational_data": False},
        )
        is False
    )


def test_feature_fingerprint_is_key_order_independent_and_rejects_nan() -> None:
    a = feature_fingerprint({"Flow": 1, "Level": 0})
    b = feature_fingerprint({"Level": 0, "Flow": 1})
    assert a == b
    with pytest.raises(ValueError):
        feature_fingerprint({"Flow": float("nan")})
