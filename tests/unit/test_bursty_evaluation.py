"""Regression tests for forward-looking bursty simulation evaluation & promotion gate."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.evaluation.model_comparison import assert_lower_ci_beats_baselines, bootstrap_ci
from src.models.train_v2 import run_bursty_simulation_evaluation


def test_bursty_simulation_runs_baseline_gate_and_stays_non_operational(
    tmp_path: Path,
) -> None:
    out = tmp_path / "bursty_report.json"
    summary = run_bursty_simulation_evaluation(
        n_tags=12, hours=96, seed=42, output_path=out
    )
    assert out.is_file()
    assert summary["provenance"] == "SIMULATION_ONLY"
    assert summary["promotion_allowed"] is False
    assert "promotion_gate_passed" in summary
    assert set(summary["baselines_pr_auc"]) == {
        "always_positive",
        "majority_class",
        "persistence_rule",
        "tag_frequency_rule",
    }


def test_bootstrap_ci_and_lower_ci_gate() -> None:
    ci = bootstrap_ci([0.30, 0.32, 0.34, 0.31, 0.33], seed=42)
    assert ci["ci_low"] is not None and ci["ci_high"] is not None
    assert ci["ci_low"] <= ci["mean"] <= ci["ci_high"]
    with pytest.raises(ValueError, match="lower 95% CI"):
        assert_lower_ci_beats_baselines(
            {"mean": 0.25, "ci_low": 0.08, "ci_high": 0.42},
            {"persistence_rule": {"mean": 0.09, "ci_low": 0.08, "ci_high": 0.10}},
        )
    # Must also fail when model lower CI beats baseline mean (0.09) but NOT baseline upper CI (0.12).
    with pytest.raises(ValueError, match="upper 95% CI"):
        assert_lower_ci_beats_baselines(
            {"mean": 0.20, "ci_low": 0.11, "ci_high": 0.29},
            {"persistence_rule": {"mean": 0.09, "ci_low": 0.06, "ci_high": 0.12}},
        )
    assert_lower_ci_beats_baselines(
        {"mean": 0.32, "ci_low": 0.27, "ci_high": 0.36},
        {"persistence_rule": {"mean": 0.09, "ci_low": 0.08, "ci_high": 0.10}},
    )
