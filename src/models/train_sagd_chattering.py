"""Retrain SAGD chattering classifiers on the authorized IM009B workbook.

The workbook sheets contain no complete event timestamps, so this is a
grouped cross-sectional evaluation, not chronological validation. Rows are
grouped by alarm tag for the validation split, the designated test sheet is
evaluated once, and thresholds are selected on validation data only.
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
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier
from xgboost import XGBClassifier

from src.sagd_data import load_sagd_workbook

ROOT = Path(__file__).resolve().parents[2]
REPORT_DIR = ROOT / "reports" / "sagd_retraining"
REGISTRY_DIR = ROOT / "models" / "registry"
VERSION = "3.0.0"

# `CHB` is the target. `SO` is an identifier, and the test sheet also holds
# target-derived columns (Z, Exp(Z), P(Y=1), S NO). None of them are features.
FEATURE_COLUMNS = [
    "ATD",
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
        "confusion_matrix": {
            "true_negative": int(tn),
            "false_positive": int(fp),
            "false_negative": int(fn),
            "true_positive": int(tp),
        },
        "predicted_positive_rate": float(predicted.mean()),
    }


def feature_fingerprint(values: dict[str, Any] | list[Any]) -> str:
    """Deterministic SHA-256 fingerprint for checking feature-vector overlap."""
    canonical = json.dumps(
        values,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def deployment_eligible(
    metrics: dict[str, Any], metadata: dict[str, Any]
) -> bool:
    """Strict release gate: operational validation + verified artifact + recall/specificity."""
    return bool(
        metadata.get("independent_validation") is True
        and metadata.get("operational_data") is True
        and metadata.get("verified_artifact") is True
        and metadata.get("beats_required_baselines") is True
        and (metrics.get("recall") or 0.0) >= MINIMUM_RECALL
        and (metrics.get("specificity") or 0.0) >= MINIMUM_SPECIFICITY
    )


def find_best_threshold(
    y_true,
    probabilities,
    minimum_recall: float = MINIMUM_RECALL,
    minimum_specificity: float = MINIMUM_SPECIFICITY,
) -> dict[str, Any]:
    """O(N log N) sorted cumulative confusion-matrix sweep over distinct scores."""
    y = np.asarray(y_true)
    p = np.asarray(probabilities, dtype=float)
    if y.ndim != 1 or p.ndim != 1 or len(y) != len(p):
        raise ValueError("Invalid labels or probabilities")
    if set(np.unique(y)) != {0, 1}:
        return {"status": "INSUFFICIENT_CLASS_SUPPORT"}
    if not np.isfinite(p).all():
        raise ValueError("Probabilities must be finite")
    if ((p < 0.0) | (p > 1.0)).any():
        raise ValueError("Probabilities must be between 0 and 1")

    order = np.argsort(-p, kind="stable")
    scores = p[order]
    labels = y[order]

    total_positive = int(np.sum(labels == 1))
    total_negative = int(np.sum(labels == 0))
    tp = np.cumsum(labels == 1)
    fp = np.cumsum(labels == 0)
    boundaries = np.flatnonzero(np.r_[scores[:-1] != scores[1:], True])

    best: tuple[tuple[float, float, float], dict[str, float]] | None = None
    for index in boundaries:
        true_positive = int(tp[index])
        false_positive = int(fp[index])
        true_negative = total_negative - false_positive
        recall = true_positive / total_positive
        specificity = true_negative / total_negative
        if recall < minimum_recall or specificity < minimum_specificity:
            continue
        precision = true_positive / max(true_positive + false_positive, 1)
        f1 = (
            2.0 * precision * recall / (precision + recall)
            if (precision + recall)
            else 0.0
        )
        candidate = {
            "threshold": float(scores[index]),
            "recall": recall,
            "specificity": specificity,
            "precision": precision,
            "f1": f1,
        }
        rank = (f1, specificity, -candidate["threshold"])
        if best is None or rank > best[0]:
            best = (rank, candidate)

    if best is None:
        return {"status": "NO_ACCEPTABLE_THRESHOLD"}
    return {"status": "CANDIDATE_FOUND", "candidate": best[1]}


def select_threshold(
    y_validation,
    probabilities,
    minimum_recall: float = MINIMUM_RECALL,
    minimum_specificity: float = MINIMUM_SPECIFICITY,
) -> dict[str, Any]:
    """Select the highest-(F1, specificity) threshold meeting both gates in O(N log N)."""
    result = find_best_threshold(
        y_validation,
        probabilities,
        minimum_recall=minimum_recall,
        minimum_specificity=minimum_specificity,
    )
    if result["status"] != "CANDIDATE_FOUND":
        return result
    chosen = result["candidate"]["threshold"]
    y = np.asarray(y_validation)
    probs = np.asarray(probabilities, dtype=float)
    return {"status": "CANDIDATE_FOUND", "candidate": metrics_for(y, probs, chosen)}


def prepare(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """Remove exact repeats and feature vectors with conflicting labels."""
    original = len(frame)
    cleaned = frame[FEATURE_COLUMNS + ["CHB", "SO"]].copy()
    cleaned = cleaned.dropna(subset=FEATURE_COLUMNS + ["CHB"])
    labels = cleaned.groupby(FEATURE_COLUMNS, dropna=False)["CHB"].nunique()
    conflicting = labels[labels > 1].index
    conflicting_rows = 0
    if len(conflicting):
        key = cleaned.set_index(FEATURE_COLUMNS).index
        conflicting_rows = int(key.isin(conflicting).sum())
        cleaned = cleaned[~key.isin(conflicting)]
    before = len(cleaned)
    cleaned = cleaned.drop_duplicates(subset=FEATURE_COLUMNS + ["CHB"])
    stats = {
        "rows_before": original,
        "rows_with_missing_fields": original - before - conflicting_rows,
        "rows_with_conflicting_labels": conflicting_rows,
        "exact_duplicate_rows_removed": before - len(cleaned),
        "rows_after": len(cleaned),
    }
    return cleaned.reset_index(drop=True), stats


def run(workbook_path: str | None = None) -> dict[str, Any]:
    bundle = load_sagd_workbook(workbook_path)
    audit = bundle.audit
    train, train_cleaning = prepare(bundle.train_df)
    test, test_cleaning = prepare(bundle.test_df)

    splitter = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=42)
    train_idx, val_idx = next(
        splitter.split(train[FEATURE_COLUMNS], train["CHB"], groups=train["SO"])
    )
    x_train = train.iloc[train_idx][FEATURE_COLUMNS]
    y_train = train.iloc[train_idx]["CHB"].to_numpy()
    x_val = train.iloc[val_idx][FEATURE_COLUMNS]
    y_val = train.iloc[val_idx]["CHB"].to_numpy()
    x_test = test[FEATURE_COLUMNS]
    y_test = test["CHB"].to_numpy()

    results: dict[str, Any] = {}
    fitted: dict[str, Any] = {}
    for name, candidate in model_candidates().items():
        model = clone(candidate).fit(x_train, y_train)
        val_prob = model.predict_proba(x_val)[:, 1]
        test_prob = model.predict_proba(x_test)[:, 1]
        selection = select_threshold(y_val, val_prob)
        chosen = selection.get("candidate")
        results[name] = {
            "validation_default_threshold": metrics_for(y_val, val_prob, 0.5),
            "threshold_selection": selection,
            "test_default_threshold": metrics_for(y_test, test_prob, 0.5),
            "test_selected_threshold": metrics_for(
                y_test, test_prob, chosen["threshold"] if chosen else 0.5
            ),
        }
        fitted[name] = model
        print(
            f"{name}: val recall={results[name]['validation_default_threshold']['recall']:.3f} "
            f"test recall={results[name]['test_default_threshold']['recall']:.3f} "
            f"selected={'yes' if chosen else 'no'}"
        )

    # Ranking uses validation data only. The test sheet is reported, never used
    # to pick the winner.
    ranked = sorted(
        results,
        key=lambda name: (
            results[name]["threshold_selection"]["status"] == "CANDIDATE_FOUND",
            results[name]["validation_default_threshold"]["balanced_accuracy"],
        ),
        reverse=True,
    )
    winner = ranked[0]

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)

    dataset_sha = sha256_file(bundle.workbook_path)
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
        "excluded_columns": ["SO", "CHB", "Z", "Exp(Z)", "P(Y=1)", "S NO"],
        "target_definition": "CHB: chattering behaviour label supplied by the workbook",
        "training_rows": int(len(bundle.train_df)),
        "testing_rows": int(len(bundle.test_df)),
        "training_rows_after_cleaning": int(len(train)),
        "testing_rows_after_cleaning": int(len(test)),
        "duplicate_handling": {
            "policy": "Drop exact repeats and feature vectors with conflicting labels; keep repeated valid events.",
            "training": train_cleaning,
            "testing": test_cleaning,
        },
        "duplicate_findings": {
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
        "protocol": {
            "validation_split": "GroupShuffleSplit by alarm tag (SO), 25%",
            "threshold_selection": "validation only",
            "test_evaluation": "designated workbook test sheet, evaluated once",
            "minimum_recall": MINIMUM_RECALL,
            "minimum_specificity": MINIMUM_SPECIFICITY,
        },
        "models": results,
        "ranking": ranked,
        "recommended_model": winner,
    }
    (REPORT_DIR / "model_comparison.json").write_text(
        json.dumps(report, indent=2, allow_nan=False), encoding="utf8"
    )

    bundle_out = {
        "model": fitted[winner],
        "feature_columns": FEATURE_COLUMNS,
        "threshold": (
            results[winner]["threshold_selection"].get("candidate", {}).get("threshold", 0.5)
        ),
        "version": VERSION,
        "algorithm": winner,
        "target_definition": manifest["target_definition"],
        "dataset_sha256": dataset_sha,
    }
    artifact_path = REGISTRY_DIR / f"sagd_chattering_{VERSION}.joblib"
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
        if not (m["model_name"] == name and m["model_version"] == VERSION)
    ]
    registry["models"].insert(
        0,
        {
            "model_name": name,
            "model_version": VERSION,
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
