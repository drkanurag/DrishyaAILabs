"""Leakage-free evaluation, group validation, calibration, and model comparison."""

from src.evaluation.calibration import apply_abstention, compute_calibration_metrics
from src.evaluation.group_evaluation import evaluate_grouped_cv, evaluate_unseen_tags
from src.evaluation.model_comparison import compare_and_select_model
from src.evaluation.temporal_evaluation import (
    chronological_split,
    compute_operator_metrics,
    deduplicate_events,
    select_threshold_on_validation,
)

__all__ = [
    "apply_abstention",
    "chronological_split",
    "compare_and_select_model",
    "compute_calibration_metrics",
    "compute_operator_metrics",
    "deduplicate_events",
    "evaluate_grouped_cv",
    "evaluate_unseen_tags",
    "select_threshold_on_validation",
]
