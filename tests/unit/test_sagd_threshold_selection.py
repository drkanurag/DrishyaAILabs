import numpy as np

from src.models.train_sagd_chattering import metrics_for, select_threshold


def test_threshold_selection_requires_recall_and_specificity():
    y = np.array([0, 0, 0, 0, 1, 1, 1, 1])
    probabilities = np.array([0.1, 0.2, 0.3, 0.4, 0.6, 0.7, 0.8, 0.9])
    result = select_threshold(y, probabilities)
    assert result["status"] == "CANDIDATE_FOUND"
    assert result["candidate"]["recall"] >= 0.90
    assert result["candidate"]["specificity"] >= 0.70


def test_threshold_selection_abstains_without_class_support():
    result = select_threshold(np.zeros(4, dtype=int), np.array([0.1, 0.2, 0.3, 0.4]))
    assert result["status"] == "INSUFFICIENT_CLASS_SUPPORT"


def test_threshold_selection_reports_no_acceptable_threshold():
    # Constant low scores can never reach the recall target.
    y = np.array([0, 0, 0, 1, 1, 1])
    probabilities = np.full(6, 0.05)
    result = select_threshold(y, probabilities)
    assert result["status"] == "NO_ACCEPTABLE_THRESHOLD"


def test_metrics_are_computed_from_the_confusion_matrix():
    y = np.array([0, 0, 1, 1])
    scores = np.array([0.1, 0.9, 0.8, 0.2])
    result = metrics_for(y, scores, 0.5)
    assert result["confusion_matrix"] == {
        "true_negative": 1,
        "false_positive": 1,
        "false_negative": 1,
        "true_positive": 1,
    }
    assert result["recall"] == 0.5
    assert result["specificity"] == 0.5


def test_threshold_selection_finds_intermediate_distinct_score_boundary():
    y = np.array([0, 1])
    scores = np.array([0.501, 0.505])
    result = select_threshold(y, scores)
    assert result["status"] == "CANDIDATE_FOUND"
    assert result["candidate"]["threshold"] == 0.505
    assert result["candidate"]["recall"] == 1.0
    assert result["candidate"]["specificity"] == 1.0


def test_threshold_selection_handles_tied_unachievable_scores():
    y = np.array([0, 1])
    scores = np.array([0.5, 0.5])
    result = select_threshold(y, scores)
    assert result["status"] == "NO_ACCEPTABLE_THRESHOLD"
