import numpy as np
import pandas as pd

from src.models.train_sagd_chattering import (
    FEATURE_COLUMNS,
    grouped_splits,
    metrics_for,
    overlap_audit,
    passes_gate,
)


def test_grouped_folds_have_no_shared_tags():
    groups = np.repeat(np.arange(10), 4)
    y = np.tile([0, 1, 0, 1], 10)
    splits = grouped_splits(y, groups)
    assert len(splits) == 5
    assert sorted(np.concatenate([val for _, val in splits])) == list(range(len(y)))
    for train, val in splits:
        assert not (set(groups[train]) & set(groups[val]))
        assert set(y[train]) == set(y[val]) == {0, 1}


def test_prospective_feature_allowlist_and_overlap_audit():
    assert not set(FEATURE_COLUMNS) & {"ATD", "CHB", "SO", "P(Y=1)", "Z", "Exp(Z)"}
    row = {column: 1 for column in FEATURE_COLUMNS}
    train = pd.DataFrame([dict(row, SO="A", CHB=0)])
    new_vector = dict(row, M=2)
    test = pd.DataFrame([
        dict(row, SO="A", CHB=1),
        dict(row, SO="B", CHB=0),
        dict(new_vector, SO="A", CHB=1),
        dict(new_vector, SO="C", CHB=0),
    ])
    findings, independent = overlap_audit(train, test)
    assert findings["feature_overlap_rows"] == 2
    assert findings["tag_and_feature_overlap_rows"] == 1
    assert findings["strict_independent_rows"] == 1
    assert independent.tolist() == [False, False, False, True]


def test_metrics_and_gates():
    scores = metrics_for(np.array([0, 0, 1, 1]), np.array([.1, .2, .8, .9]), .5)
    assert scores["pr_auc"] == 1
    assert np.isclose(scores["brier_score"], 0.025)
    assert passes_gate(scores)
    assert not passes_gate(None)
    assert not passes_gate({"recall": .90, "specificity": .69})


def test_tuned_model_returns_calibrated_probabilities():
    from sklearn.calibration import CalibratedClassifierCV

    from src.models.train_sagd_chattering import _fit_calibrated, model_candidates

    groups = np.repeat(np.arange(10), 4)
    label = np.tile([0, 1, 0, 1], 10)
    frame = pd.DataFrame({feature: label for feature in FEATURE_COLUMNS})
    name = "logistic_regression"
    model, params = _fit_calibrated(name, model_candidates()[name], frame, label, groups)
    assert isinstance(model, CalibratedClassifierCV)
    assert "logisticregression__C" in params
    probability = model.predict_proba(frame)
    np.testing.assert_allclose(probability.sum(axis=1), 1)
    assert probability[label == 1, 1].mean() > probability[label == 0, 1].mean()


def test_threshold_search_uses_actual_operating_points():
    from src.models.train_sagd_chattering import select_threshold

    scores = select_threshold(np.array([0, 0, 1, 1]), np.array([0.5001, 0.5002, 0.5003, 0.5004]))
    assert scores["candidate"]["threshold"] == 0.5003
    assert passes_gate(scores["candidate"])
