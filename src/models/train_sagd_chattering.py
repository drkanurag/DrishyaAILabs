"""Retrain SAGD chattering classifiers on the authorized IM009B workbook.

The workbook sheets contain no complete event timestamps, so this is a
grouped cross-sectional evaluation, not chronological validation. Rows are
grouped by alarm tag for tuning, calibration and threshold selection. The
designated test sheet is evaluated separately; this never enables forecasting.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier
from xgboost import XGBClassifier

from src.sagd_data import load_sagd_workbook

ROOT = Path(__file__).resolve().parents[2]
REPORT_DIR = ROOT / "reports" / "sagd_retraining"
REGISTRY_DIR = ROOT / "models" / "registry"
VERSION = "3.2.0"

# `CHB` is the target. `SO` is an identifier, and the test sheet also holds
# target-derived columns (Z, Exp(Z), P(Y=1), S NO). None of them are features.
FEATURE_COLUMNS = [
    "M",
    "Flow",
    "Level",
    "Pressure",
    "Temperature",
    "Others",
    "Hour:0-6",
    "Hour:7-12",
    "Hour:13-18",
    "Hour:19-24",
    "1st Week",
    "2nd week",
    "3rd week",
    "4th week",
]

MINIMUM_RECALL = 0.90
MINIMUM_SPECIFICITY = 0.70


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def model_candidates() -> dict[str, Any]:
    return {
        "logistic_regression": make_pipeline(
            StandardScaler(),
            LogisticRegression(
                max_iter=2000, class_weight="balanced", random_state=42
            ),
        ),
        "decision_tree": DecisionTreeClassifier(
            max_depth=8, class_weight="balanced", random_state=42
        ),
        "random_forest": RandomForestClassifier(
            n_estimators=200,
            max_depth=12,
            class_weight="balanced_subsample",
            random_state=42,
            n_jobs=-1,
        ),
        "gradient_boosting": GradientBoostingClassifier(
            n_estimators=150, max_depth=3, random_state=42
        ),
        "xgboost": XGBClassifier(
            n_estimators=150,
            max_depth=4,
            learning_rate=0.05,
            eval_metric="logloss",
            random_state=42,
            n_jobs=1,
        ),
    }


def metrics_for(y_true, probabilities, threshold: float) -> dict[str, Any]:
    predicted = (probabilities >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, predicted, labels=[0, 1]).ravel()
    specificity = float(tn / (tn + fp)) if (tn + fp) else None
    return {
        "threshold": float(threshold),
        "accuracy": float((predicted == y_true).mean()),
        "recall": float(recall_score(y_true, predicted, zero_division=0)),
        "precision": float(precision_score(y_true, predicted, zero_division=0)),
        "specificity": specificity,
        "f1": float(f1_score(y_true, predicted, zero_division=0)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, predicted)),
        "roc_auc": float(roc_auc_score(y_true, probabilities)),
        "pr_auc": float(average_precision_score(y_true, probabilities)),
        "brier_score": float(brier_score_loss(y_true, probabilities)),
        "confusion_matrix": {
            "true_negative": int(tn),
            "false_positive": int(fp),
            "false_negative": int(fn),
            "true_positive": int(tp),
        },
        "predicted_positive_rate": float(predicted.mean()),
    }


def select_threshold(
    y_validation, probabilities, minimum_recall=MINIMUM_RECALL, minimum_specificity=MINIMUM_SPECIFICITY
) -> dict[str, Any]:
    y = np.asarray(y_validation)
    if set(np.unique(y)) != {0, 1}:
        return {"status": "INSUFFICIENT_CLASS_SUPPORT"}
    fpr, tpr, thresholds = roc_curve(y, probabilities, drop_intermediate=False)
    specificities = 1.0 - fpr
    eligible = np.flatnonzero(
        np.isfinite(thresholds)
        & (tpr >= minimum_recall)
        & (specificities >= minimum_specificity)
    )
    if not len(eligible):
        return {"status": "NO_ACCEPTABLE_THRESHOLD"}
    tp = tpr * np.count_nonzero(y == 1)
    fp = fpr * np.count_nonzero(y == 0)
    fn = (1 - tpr) * np.count_nonzero(y == 1)
    f1 = 2 * tp / (2 * tp + fp + fn)
    best = max(eligible, key=lambda idx: (f1[idx], specificities[idx], thresholds[idx]))
    return {
        "status": "CANDIDATE_FOUND",
        "candidate": metrics_for(y, probabilities, float(thresholds[best])),
    }


def prepare(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """Deduplicate within each tag; keep real ambiguity in the target."""
    original = len(frame)
    cleaned = frame[FEATURE_COLUMNS + ["CHB", "SO"]].copy()
    cleaned = cleaned.dropna(subset=FEATURE_COLUMNS + ["CHB", "SO"])
    conflicting_rows = int(
        (cleaned.groupby(FEATURE_COLUMNS, dropna=False)["CHB"].transform("nunique") > 1).sum()
    )
    before = len(cleaned)
    cleaned = cleaned.drop_duplicates(subset=["SO", *FEATURE_COLUMNS, "CHB"])
    stats = {
        "rows_before": original,
        "rows_with_missing_fields": original - before,
        "rows_with_ambiguous_feature_vectors": conflicting_rows,
        "exact_duplicate_rows_removed": before - len(cleaned),
        "rows_after": len(cleaned),
    }
    return cleaned.reset_index(drop=True), stats



def grouped_splits(y, groups, max_folds: int = 5):
    """Require both labels on each side of every tag-disjoint fold."""
    for folds in range(min(max_folds, len(np.unique(groups))), 1, -1):
        splitter = StratifiedGroupKFold(n_splits=folds, shuffle=True, random_state=42)
        splits = list(splitter.split(np.zeros(len(y)), y, groups))
        if all(set(y[fit]) == set(y[val]) == {0, 1} for fit, val in splits):
            return splits
    raise ValueError("Insufficient independent alarm-tag groups with both CHB classes.")


def overlap_audit(train: pd.DataFrame, test: pd.DataFrame):
    def matches(columns):
        return pd.MultiIndex.from_frame(test[columns]).isin(
            pd.MultiIndex.from_frame(train[columns])
        )

    same_tag_features = matches(["SO", *FEATURE_COLUMNS])
    feature_overlap = matches(FEATURE_COLUMNS)
    tag_overlap = test["SO"].isin(train["SO"]).to_numpy()
    independent = ~(feature_overlap | tag_overlap)
    return {
        "feature_overlap_rows": int(feature_overlap.sum()),
        "tag_overlap_rows": int(tag_overlap.sum()),
        "tag_and_feature_overlap_rows": int(same_tag_features.sum()),
        "tag_feature_label_overlap_rows": int(matches(["SO", *FEATURE_COLUMNS, "CHB"]).sum()),
        "strict_independent_rows": int(independent.sum()),
    }, independent


def passes_gate(scores):
    return bool(
        scores
        and scores["recall"] >= MINIMUM_RECALL
        and scores["specificity"] is not None
        and scores["specificity"] >= MINIMUM_SPECIFICITY
    )


def _fit_calibrated(name, candidate, x, y, groups):
    grids = {
        "logistic_regression": {"logisticregression__C": [0.1, 1.0, 5.0]},
        "decision_tree": {"max_depth": [4, 8], "min_samples_leaf": [5, 25]},
        "random_forest": {"max_depth": [6, 12], "min_samples_leaf": [5, 25]},
        "gradient_boosting": {"max_depth": [2, 3], "n_estimators": [75, 150]},
        "xgboost": {"max_depth": [3, 5], "learning_rate": [0.05, 0.1], "scale_pos_weight": [1.0, 3.0]},
    }
    splits = grouped_splits(y, groups, max_folds=3)
    search = GridSearchCV(candidate, grids[name], scoring="average_precision", cv=splits, refit=False)
    # Tune and calibrate with the same tag-disjoint inner fold definitions.
    params = search.fit(x, y).best_params_
    estimator = clone(candidate).set_params(**params)
    model = CalibratedClassifierCV(estimator, method="sigmoid", cv=splits)
    return model.fit(x, y), params


def run(workbook_path: str | None = None) -> dict[str, Any]:
    bundle = load_sagd_workbook(workbook_path)
    audit = bundle.audit
    train, train_cleaning = prepare(bundle.train_df)
    test, test_cleaning = prepare(bundle.test_df)

    overlap, independent_mask = overlap_audit(train, test)
    x_train = train[FEATURE_COLUMNS]
    y_train = train["CHB"].to_numpy()
    groups = train["SO"].to_numpy()
    x_test = test[FEATURE_COLUMNS]
    y_test = test["CHB"].to_numpy()
    if set(np.unique(y_test)) != {0, 1}:
        raise ValueError("The designated CHB holdout must contain both classes.")
    outer = grouped_splits(y_train, groups)

    results: dict[str, Any] = {}
    fitted: dict[str, Any] = {}
    for name, candidate in model_candidates().items():
        oof = np.zeros(len(train))
        fold_params = []
        for fit_idx, val_idx in outer:
            fold, params = _fit_calibrated(
                name, candidate, x_train.iloc[fit_idx], y_train[fit_idx], groups[fit_idx]
            )
            oof[val_idx] = fold.predict_proba(x_train.iloc[val_idx])[:, 1]
            fold_params.append(params)
        model, params = _fit_calibrated(name, candidate, x_train, y_train, groups)
        test_prob = model.predict_proba(x_test)[:, 1]
        selection = select_threshold(y_train, oof)
        chosen = selection.get("candidate")
        holdout = metrics_for(y_test, test_prob, chosen["threshold"]) if chosen else None
        independent = (
            metrics_for(y_test[independent_mask], test_prob[independent_mask], chosen["threshold"])
            if chosen and set(np.unique(y_test[independent_mask])) == {0, 1}
            else None
        )
        results[name] = {
            "outer_fold_params": fold_params,
            "final_params": params,
            "validation_default_threshold": metrics_for(y_train, oof, 0.5),
            "threshold_selection": selection,
            "test_default_threshold": metrics_for(y_test, test_prob, 0.5),
            "test_selected_threshold": holdout,
            "test_selected_threshold_strict_independent": independent,
            "test_gate_passed": passes_gate(holdout),
            "strict_independent_gate_passed": passes_gate(independent),
        }
        fitted[name] = model

    ranked = sorted(
        results,
        key=lambda name: (
            results[name]["threshold_selection"]["status"] == "CANDIDATE_FOUND",
            results[name]["validation_default_threshold"]["pr_auc"],
        ),
        reverse=True,
    )
    winner = ranked[0]

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)

    dataset_sha = sha256_file(bundle.workbook_path)
    model_version = f"{VERSION}+{dataset_sha[:12]}"
    manifest = {
        "dataset_version": f"SAGD-IM009B-{dataset_sha[:12]}",
        "source": "IM009B-XLS-ENG.xlsx (authorized local workbook)",
        "workbook_sha256": dataset_sha,
        "sheets": {
            "training": "Training Data 20000",
            "testing": "Test Data for LR and DT",
            "visualization": "Data for Visualization",
        },
        "feature_columns": FEATURE_COLUMNS,
        "excluded_columns": ["SO", "CHB", "Z", "Exp(Z)", "P(Y=1)", "S NO", "ATD"],
        "target_definition": "CHB: chattering behaviour label supplied by the workbook",
        "training_rows": int(len(bundle.train_df)),
        "testing_rows": int(len(bundle.test_df)),
        "training_rows_after_cleaning": int(len(train)),
        "testing_rows_after_cleaning": int(len(test)),
        "duplicate_handling": {
            "policy": "Modeling copies collapse tag/feature/label repeats; ambiguous labels are kept and counted. Raw inputs unchanged.",
            "training": train_cleaning,
            "testing": test_cleaning,
        },
        "duplicate_findings": {
            "prospective_feature_overlap": overlap,
            "train_exact_duplicates": audit["train_exact_duplicates"],
            "train_feature_duplicates": audit["train_feature_duplicates"],
            "test_feature_overlap_with_train_rows": audit[
                "train_test_feature_overlap_rows"
            ],
        },
        "label_counts": {
            "training": {str(k): int(v) for k, v in train["CHB"].value_counts().items()},
            "testing": {str(k): int(v) for k, v in test["CHB"].value_counts().items()},
        },
        "time_coverage": "None. The labelled sheets have no event timestamps.",
        "known_limitations": [
            "Tag overlap between the training and test sheets is high.",
            "Chronological validation is impossible on the labelled sheets.",
            "The label is a workbook classification label, not a future forecast.",
        ],
    }
    (REPORT_DIR / "dataset_manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf8"
    )

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_version": manifest["dataset_version"],
        "model_version": model_version,
        "protocol": {
            "validation_split": "Nested stratified group CV by alarm tag (SO)",
            "calibration": "sigmoid, with tag-disjoint training folds",
            "threshold_selection": "outer grouped out-of-fold predictions only",
            "test_evaluation": "designated workbook test sheet, with a separate holdout sharing neither tags nor feature vectors",
            "strict_independent_class_counts": {
                str(label): int((y_test[independent_mask] == label).sum())
                for label in (0, 1)
            },
            "calibration_metric": "Brier score (lower is better)",
            "minimum_recall": MINIMUM_RECALL,
            "minimum_specificity": MINIMUM_SPECIFICITY,
        },
        "models": results,
        "ranking": ranked,
        "recommended_model": (
            winner
            if results[winner]["test_gate_passed"] and results[winner]["strict_independent_gate_passed"]
            else None
        ),
        "prospective_forecasting_enabled": False,
    }
    (REPORT_DIR / "model_comparison.json").write_text(
        json.dumps(report, indent=2, allow_nan=False), encoding="utf8"
    )

    if report["recommended_model"] is None:
        return report

    bundle_out = {
        "model": fitted[winner],
        "feature_columns": FEATURE_COLUMNS,
        "threshold": (
            results[winner]["threshold_selection"].get("candidate", {}).get("threshold", 0.5)
        ),
        "version": model_version,
        "algorithm": winner,
        "target_definition": manifest["target_definition"],
        "dataset_sha256": dataset_sha,
    }
    artifact_path = REGISTRY_DIR / f"sagd_chattering_{model_version}.joblib"
    joblib.dump(bundle_out, artifact_path)

    registry_path = REGISTRY_DIR / "registry.json"
    registry = (
        json.loads(registry_path.read_text(encoding="utf8"))
        if registry_path.exists()
        else {"models": []}
    )
    name = "sagd_chattering_classifier"
    registry["models"] = [
        m
        for m in registry["models"]
        if not (m["model_name"] == name and m["model_version"] == model_version)
    ]
    registry["models"].insert(
        0,
        {
            "model_name": name,
            "model_version": model_version,
            "algorithm": winner,
            "training_dataset": "SAGD workbook (not committed; see dataset manifest)",
            "dataset_sha256": dataset_sha,
            "artifact_path": artifact_path.relative_to(ROOT).as_posix(),
            "artifact_sha256": sha256_file(artifact_path),
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "training_environment": {
                "python": platform.python_version(),
                "libraries": {
                    pkg: version(pkg)
                    for pkg in ("pandas", "numpy", "scikit-learn", "xgboost")
                },
            },
            "feature_schema": FEATURE_COLUMNS,
            "target_definition": manifest["target_definition"],
            "threshold": bundle_out["threshold"],
            "validation_metrics": results[winner]["validation_default_threshold"],
            "test_metrics": results[winner]["test_selected_threshold"],
            "deployment_status": "EXPERIMENTAL",
            "operational": False,
            "limitations": "Workbook labels only. No timestamps. High tag overlap between sheets. Not a prospective forecast.",
            "reviewed_by": None,
        },
    )
    registry["updated_at"] = datetime.now(timezone.utc).isoformat()
    registry_path.write_text(
        json.dumps(registry, indent=2, allow_nan=False), encoding="utf8"
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workbook")
    arguments = parser.parse_args()
    result = run(arguments.workbook)
    print("Recommended model:", result["recommended_model"])
