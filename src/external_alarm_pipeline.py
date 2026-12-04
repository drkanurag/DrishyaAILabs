"""Training utilities for the supplied industrial alarm workbook.

The workbook uses numeric severity codes without defining their operational
ordering. This module predicts the original labels (``Level_1`` to
``Level_4``) rather than guessing that a particular code means "Critical".
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import balanced_accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

WORKBOOK_SHEET = "Data for Visualization"
TARGET_COLUMN = "Severity_Level"
EXTERNAL_FEATURE_COLUMNS = ["TagName", "Alarm_Group", "Alarm_Type", "Hour", "Day_Of_Week", "Month", "Weekend"]
CATEGORICAL_FEATURES = ["TagName", "Alarm_Group", "Alarm_Type"]
NUMERIC_FEATURES = ["Hour", "Day_Of_Week", "Month", "Weekend"]


def load_external_alarm_events(workbook_path: str | Path) -> pd.DataFrame:
    """Load the labelled event sheet and normalise it to a stable schema."""
    raw = pd.read_excel(Path(workbook_path), sheet_name=WORKBOOK_SHEET)
    required = {"Date Timestamp", "TagName", "Severity", "Grouping of Alarms", "Naming"}
    missing = sorted(required - set(raw.columns))
    if missing:
        raise ValueError(f"{WORKBOOK_SHEET!r} is missing required columns: {missing}")
    events = raw.rename(columns={"Date Timestamp": "Timestamp", "Grouping of Alarms": "Alarm_Group", "Naming": "Alarm_Type"}).copy()
    events["Timestamp"] = pd.to_datetime(events["Timestamp"], errors="coerce")
    events["Severity"] = pd.to_numeric(events["Severity"], errors="coerce")
    events = events.dropna(subset=["Timestamp", "Severity", "TagName", "Alarm_Group", "Alarm_Type"])
    events["Severity"] = events["Severity"].astype(int)
    events[TARGET_COLUMN] = "Level_" + events["Severity"].astype(str)
    for column in CATEGORICAL_FEATURES:
        events[column] = events[column].astype(str).str.strip()
    return events[["Timestamp", "TagName", "Alarm_Group", "Alarm_Type", TARGET_COLUMN]].sort_values(["Timestamp", "TagName"], kind="stable").reset_index(drop=True)


def engineer_external_features(events: pd.DataFrame) -> pd.DataFrame:
    """Create only event-time features available when an alarm is raised."""
    featured = events.copy()
    featured["Timestamp"] = pd.to_datetime(featured["Timestamp"], errors="coerce")
    if featured["Timestamp"].isna().any():
        raise ValueError("Timestamp contains invalid values.")
    featured["Hour"] = featured["Timestamp"].dt.hour
    featured["Day_Of_Week"] = featured["Timestamp"].dt.dayofweek
    featured["Month"] = featured["Timestamp"].dt.month
    featured["Weekend"] = (featured["Day_Of_Week"] >= 5).astype(int)
    return featured


def _build_model() -> Pipeline:
    preprocessor = ColumnTransformer(
        transformers=[
            ("numeric", Pipeline([("imputer", SimpleImputer(strategy="median"))]), NUMERIC_FEATURES),
            ("categorical", Pipeline([("imputer", SimpleImputer(strategy="most_frequent")), ("onehot", OneHotEncoder(handle_unknown="ignore"))]), CATEGORICAL_FEATURES),
        ]
    )
    classifier = RandomForestClassifier(
        n_estimators=120, class_weight="balanced_subsample", min_samples_leaf=3,
        max_depth=24, max_features="sqrt", n_jobs=-1, random_state=42,
    )
    return Pipeline([("preprocessor", preprocessor), ("classifier", classifier)])


def build_external_severity_model(workbook_path: str | Path, test_fraction: float = 0.2) -> dict[str, Any]:
    """Train and evaluate with a chronological hold-out, never a random split."""
    if not 0 < test_fraction < 0.5:
        raise ValueError("test_fraction must be between 0 and 0.5")
    events = engineer_external_features(load_external_alarm_events(workbook_path))
    split_at = int(len(events) * (1 - test_fraction))
    train, test = events.iloc[:split_at].copy(), events.iloc[split_at:].copy()
    X_train, y_train = train[EXTERNAL_FEATURE_COLUMNS], train[TARGET_COLUMN]
    X_test, y_test = test[EXTERNAL_FEATURE_COLUMNS], test[TARGET_COLUMN]
    labels = sorted(events[TARGET_COLUMN].unique(), key=lambda value: int(value.split("_")[1]))
    model = _build_model()
    model.fit(X_train, y_train)
    predictions = model.predict(X_test)
    train_tags = set(train["TagName"])
    summary = {
        "model_type": "RandomForestClassifier",
        "source": {"workbook": Path(workbook_path).name, "sheet": WORKBOOK_SHEET, "rows": int(len(events)), "time_range": {"start": events["Timestamp"].min().isoformat(), "end": events["Timestamp"].max().isoformat()}},
        "target": {"column": "Severity", "labels": labels, "note": "The source does not define the ordinal meaning of numeric severity codes; labels are preserved as Level_n."},
        "evaluation": {
            "strategy": "chronological_holdout", "train_rows": int(len(train)), "test_rows": int(len(test)),
            "train_end": train["Timestamp"].max().isoformat(), "test_start": test["Timestamp"].min().isoformat(),
            "accuracy": float((predictions == y_test).mean()), "balanced_accuracy": float(balanced_accuracy_score(y_test, predictions)),
            "macro_f1": float(f1_score(y_test, predictions, labels=labels, average="macro", zero_division=0)),
            "weighted_f1": float(f1_score(y_test, predictions, labels=labels, average="weighted", zero_division=0)),
            "classification_report": classification_report(y_test, predictions, labels=labels, output_dict=True, zero_division=0),
            "confusion_matrix": confusion_matrix(y_test, predictions, labels=labels).tolist(),
            "test_unseen_tag_rate": float((~test["TagName"].isin(train_tags)).mean()),
            "classes_missing_from_train": sorted(set(labels) - set(y_train)), "classes_missing_from_test": sorted(set(labels) - set(y_test)),
        },
        "features": EXTERNAL_FEATURE_COLUMNS,
        "leakage_controls": ["Severity is excluded from features.", "Evaluation uses future events only.", "No whole-dataset severity rate or target-derived score is used."],
    }
    return {"model": model, "events": events, "summary": summary, "y_test": y_test, "predictions": predictions, "labels": labels}


def predict_external_severity(model: Pipeline, alarm: dict[str, Any]) -> dict[str, Any]:
    """Predict a source severity level from event-time information."""
    featured = engineer_external_features(pd.DataFrame([alarm]))
    features = featured[EXTERNAL_FEATURE_COLUMNS]
    probabilities = model.predict_proba(features)[0]
    classes = model.named_steps["classifier"].classes_
    return {"prediction": model.predict(features)[0], "probabilities": {label: round(float(score) * 100, 2) for label, score in zip(classes, probabilities)}}


def save_external_summary(summary: dict[str, Any], output_path: str | Path) -> None:
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as file:
        json.dump(summary, file, indent=2)
