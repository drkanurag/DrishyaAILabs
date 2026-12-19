"""Regression tests for forward-looking bursty simulation evaluation & promotion gate."""

from __future__ import annotations

from pathlib import Path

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
