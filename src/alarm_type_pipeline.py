"""Alarm-type model built from the workbook's designated training/test sheets."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import classification_report, f1_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

TRAINING_SHEET = "Training Data 20000"
TEST_SHEET = "Test Data for LR and DT"
TARGET_COLUMN = "Alarm Tag Type"
TYPE_FEATURES = ["SO", "ATD", "CHB", "M", "H", "Week"]
TYPE_NUMERIC_FEATURES = ["ATD", "CHB", "M"]
TYPE_CATEGORICAL_FEATURES = ["SO", "H", "Week"]


def _normalise_type_sheet(frame: pd.DataFrame, is_test: bool) -> pd.DataFrame:
    data = frame.copy()
    if is_test:
        data = data.rename(columns={"D": "Week"})
    missing = sorted(set(TYPE_FEATURES + [TARGET_COLUMN]) - set(data.columns))
    if missing:
        raise ValueError(f"Alarm-type sheet is missing required columns: {missing}")
    data = data[TYPE_FEATURES + [TARGET_COLUMN]].dropna().copy()
    for column in TYPE_CATEGORICAL_FEATURES + [TARGET_COLUMN]:
        data[column] = data[column].astype(str).str.strip()
    for column in TYPE_NUMERIC_FEATURES:
        data[column] = pd.to_numeric(data[column], errors="coerce")
    return data.dropna().reset_index(drop=True)


def load_alarm_type_splits(workbook_path: str | Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    workbook_path = Path(workbook_path)
    train = _normalise_type_sheet(pd.read_excel(workbook_path, sheet_name=TRAINING_SHEET), is_test=False)
    test = _normalise_type_sheet(pd.read_excel(workbook_path, sheet_name=TEST_SHEET), is_test=True)
    return train, test


def _build_type_model() -> Pipeline:
    transformer = ColumnTransformer(
        [
            ("numeric", Pipeline([("imputer", SimpleImputer(strategy="median"))]), TYPE_NUMERIC_FEATURES),
            ("categorical", Pipeline([("imputer", SimpleImputer(strategy="most_frequent")), ("onehot", OneHotEncoder(handle_unknown="ignore"))]), TYPE_CATEGORICAL_FEATURES),
        ]
    )
    classifier = RandomForestClassifier(
        n_estimators=150, min_samples_leaf=2, class_weight="balanced_subsample",
        max_features="sqrt", n_jobs=-1, random_state=42,
    )
    return Pipeline([("preprocessor", transformer), ("classifier", classifier)])


def build_alarm_type_model(workbook_path: str | Path) -> dict[str, Any]:
    """Train on the workbook's training sheet and test only on its test sheet.

    The five one-hot columns that encode ``Alarm Tag Type`` are deliberately
    excluded. Including them would make the target leak into the features.
    """
    train, test = load_alarm_type_splits(workbook_path)
    labels = sorted(train[TARGET_COLUMN].unique())
    model = _build_type_model()
    model.fit(train[TYPE_FEATURES], train[TARGET_COLUMN])
    predictions = model.predict(test[TYPE_FEATURES])
    test_tag_overlap = float(test["SO"].isin(set(train["SO"])).mean())
    summary = {
        "model_type": "RandomForestClassifier",
        "source": {"workbook": Path(workbook_path).name, "training_sheet": TRAINING_SHEET, "test_sheet": TEST_SHEET},
        "target": TARGET_COLUMN,
        "features": TYPE_FEATURES,
        "evaluation": {
            "strategy": "workbook_designated_holdout",
            "train_rows": int(len(train)), "test_rows": int(len(test)),
            "accuracy": float((predictions == test[TARGET_COLUMN]).mean()),
            "macro_f1": float(f1_score(test[TARGET_COLUMN], predictions, labels=labels, average="macro", zero_division=0)),
            "classification_report": classification_report(test[TARGET_COLUMN], predictions, labels=labels, output_dict=True, zero_division=0),
            "test_tag_seen_in_training_rate": test_tag_overlap,
            "warning": "SO uniquely maps to one target class in the training sheet. This model is a tag-taxonomy classifier, not an independent physical-risk predictor.",
        },
        "leakage_controls": [
            "The target's one-hot indicator columns (Flow, Level, Pressure, Temperature and Others) are excluded.",
            "The P(Y=1), Z and Exp(Z) columns from the test sheet are excluded.",
            "Training and evaluation use separate workbook sheets.",
        ],
    }
    return {"model": model, "summary": summary, "labels": labels}


def predict_alarm_type(model: Pipeline, alarm: dict[str, Any]) -> dict[str, Any]:
    features = pd.DataFrame([alarm])[TYPE_FEATURES]
    probabilities = model.predict_proba(features)[0]
    labels = model.named_steps["classifier"].classes_
    return {"prediction": model.predict(features)[0], "probabilities": {label: round(float(value) * 100, 2) for label, value in zip(labels, probabilities)}}


def save_alarm_type_summary(summary: dict[str, Any], output_path: str | Path) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
