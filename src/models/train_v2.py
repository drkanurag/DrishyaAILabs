"""V2 leakage-free training & evaluation pipeline for Drishya Plant Intelligence."""

from __future__ import annotations

import hashlib
import json
import platform
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import pandas as pd
import sklearn
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.tree import DecisionTreeClassifier
from xgboost import XGBClassifier

from src.evaluation.model_comparison import compare_and_select_model
from src.evaluation.temporal_evaluation import chronological_split, deduplicate_events
from src.features.chattering_features import build_point_in_time_matrix
from src.sequence.markov_engine import fit_hierarchical_markov_artifact, save_markov_artifact
from src.sequence.sequence_evaluator import evaluate_future_sequence

ROOT = Path(__file__).resolve().parents[2]
DATA_PATH = ROOT / "data" / "feature_engineered_alarm_data.csv"
REGISTRY_DIR = ROOT / "models" / "registry"
EVAL_DIR = ROOT / "reports" / "model_evaluation"

POINT_IN_TIME_FEATURES = [
    "repeat_1m",
    "repeat_5m",
    "repeat_10m",
    "repeat_30m",
    "repeat_60m",
    "asset_alarms_5m",
    "asset_alarms_10m",
    "asset_recurrence_rate_60m",
    "console_alarms_10m",
    "console_alarms_60m",
    "console_recurrence_rate_60m",
    "flood_intensity_10m",
    "unique_tags_asset",
    "minutes_since_previous",
    "average_recurrence_interval",
    "recurrence_interval_std",
    "consecutive_repeat_count",
    "active_alarm_duration",
]


def load_canonical_training_frame(csv_path: Path = DATA_PATH) -> pd.DataFrame:
    """Adapt the repository's synthetic CSV into canonical event columns."""
    raw = pd.read_csv(csv_path)
    df = pd.DataFrame({
        "source_event_id": raw["Alarm_ID"].astype(str),
        "site_id": "sagd-demo-01",
        "asset_id": raw["Device_ID"].astype(str),
        "console_id": raw["Department"].astype(str),
        "tag_name": raw["Device_ID"].astype(str) + "-" + raw["Alarm_Type"].astype(str).str[:3].str.upper(),
        "alarm_type": raw["Alarm_Type"].astype(str),
        "state": "ACTIVE",
        "priority": raw["Severity"].astype(str),
        "occurred_at": pd.to_datetime(raw["Timestamp"], errors="coerce", utc=True),
        "is_chattering": raw["Repeated_Alarm_Flag"].astype(int),
    })
    return df.dropna(subset=["occurred_at"]).sort_values("occurred_at").reset_index(drop=True)


def run_v2_training(csv_path: Path = DATA_PATH) -> dict[str, Any]:
    events = load_canonical_training_frame(csv_path)
    pit_features = build_point_in_time_matrix(events)
    modeling_df = pd.concat([events, pit_features], axis=1)

    candidates = {
        "logistic_regression": LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42),
        "decision_tree": DecisionTreeClassifier(max_depth=6, class_weight="balanced", random_state=42),
        "random_forest": RandomForestClassifier(
            n_estimators=150, max_depth=8, class_weight="balanced", random_state=42
        ),
        "gradient_boosting": GradientBoostingClassifier(
            n_estimators=120, max_depth=4, random_state=42
        ),
        "xgboost": XGBClassifier(
            n_estimators=120, max_depth=4, learning_rate=0.08, eval_metric="logloss", random_state=42
        ),
    }

    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)

    comparison = compare_and_select_model(
        events=modeling_df,
        feature_cols=POINT_IN_TIME_FEATURES,
        target_col="is_chattering",
        candidates=candidates,
        group_col="tag_name",
        time_col="occurred_at",
        output_dir=EVAL_DIR,
        calibrate=True,
    )

    chattering_model_path = REGISTRY_DIR / "chattering_pit_v2.joblib"
    training_environment = {
        "python_version": platform.python_version(),
        "scikit_learn_version": sklearn.__version__,
        "pandas_version": pd.__version__,
        "joblib_version": joblib.__version__,
    }
    joblib.dump(
        {
            "model": comparison["winner_model"],
            "model_name": comparison["winner_name"],
            "threshold": comparison["report"]["winning_threshold"],
            "feature_columns": POINT_IN_TIME_FEATURES,
            "version": "2.0.0",
            "training_environment": training_environment,
        },
        chattering_model_path,
    )

    # Train & evaluate chronological Markov v2 on training-only split
    deduped, _ = deduplicate_events(events)
    train_df, val_df, test_df = chronological_split(deduped, time_col="occurred_at")
    markov_train = pd.concat([train_df, val_df], ignore_index=True)
    markov_artifact = fit_hierarchical_markov_artifact(
        markov_train,
        state_col="alarm_type",
        asset_col="asset_id",
        time_col="occurred_at",
        min_asset_transitions=20,
        model_version="2.0.0",
    )
    markov_path = save_markov_artifact(markov_artifact, REGISTRY_DIR / "markov_sequence_v2.json")
    markov_eval = evaluate_future_sequence(test_df, markov_artifact)
    (EVAL_DIR / "markov_evaluation_report.json").write_text(
        json.dumps(markov_eval, indent=2), encoding="utf-8"
    )

    # Write model registry index with honest operational gating & artifact verification
    dataset_hash = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    now_iso = datetime.now(timezone.utc).isoformat()
    test_metrics = comparison["report"]["untouched_test_evaluation"]["metrics"]
    test_cal = comparison["report"]["untouched_test_evaluation"]["calibration"]
    chatter_status = "STAGING_SIMULATION" if comparison["report"].get("promotion_eligible") else "EXPERIMENTAL"
    markov_beats_persistence = float(markov_eval.get("top1_accuracy") or 0.0) > float(
        markov_eval.get("persistence_baseline_accuracy") or 0.0
    )
    markov_status = "STAGING_SIMULATION" if markov_beats_persistence else "EXPERIMENTAL"

    models_list = [
        {
            "model_name": "chattering_early_warning",
            "model_version": "2.0.0",
            "algorithm": comparison["winner_name"],
            "artifact_path": str(chattering_model_path.relative_to(ROOT)).replace("\\", "/"),
            "training_dataset": str(csv_path.relative_to(ROOT)).replace("\\", "/"),
            "dataset_hash": dataset_hash,
            "trained_at": now_iso,
            "last_evaluation_date": now_iso,
            "feature_schema": POINT_IN_TIME_FEATURES,
            "threshold": comparison["report"]["winning_threshold"],
            "validation_metrics": comparison["report"]["candidates"][comparison["winner_name"]]["validation_metrics"],
            "test_metrics": test_metrics,
            "majority_class_baseline_test": comparison["report"]["majority_class_baseline_test"],
            "calibration": test_cal,
            "deployment_status": chatter_status,
            "training_environment": training_environment,
            "known_limitations": (
                "Trained on synthetic plant alarm data (79.5% positive prevalence). "
                "Requires site-specific labeled chattering sequences and operational constraint verification before promotion."
            ),
            "limitations": "Trained on synthetic plant alarm data; requires site-specific recalibration before production plant deployment.",
            "model_card": "docs/ML_MODEL_CARD.md",
        },
        {
            "model_name": "next_alarm_markov_sequence",
            "model_version": "2.0.0",
            "algorithm": "Hierarchical First-Order Markov (Per-Asset + Plant Fallback)",
            "artifact_path": str(markov_path.relative_to(ROOT)).replace("\\", "/"),
            "training_dataset": str(csv_path.relative_to(ROOT)).replace("\\", "/"),
            "dataset_hash": dataset_hash,
            "trained_at": markov_artifact["trained_at"],
            "last_evaluation_date": now_iso,
            "feature_schema": ["alarm_type", "asset_id", "occurred_at"],
            "threshold": None,
            "validation_metrics": None,
            "test_metrics": markov_eval,
            "calibration": {"top1_brier": markov_eval.get("top1_calibration_brier")},
            "deployment_status": markov_status,
            "known_limitations": markov_eval.get("interpretive_note"),
            "limitations": markov_eval.get("interpretive_note"),
            "model_card": "docs/ML_MODEL_CARD.md",
        },
        {
            "model_name": "severity_classifier",
            "model_version": "1.1.0",
            "algorithm": "RandomForestClassifier (with Abstention Policy)",
            "artifact_path": "models/external_severity_model.joblib",
            "training_dataset": "IM009B-XLS-ENG (Data for Visualization)",
            "dataset_hash": None,
            "trained_at": "2026-01-01T00:00:00+00:00",
            "last_evaluation_date": "2026-01-01T00:00:00+00:00",
            "feature_schema": ["TagName", "Alarm_Group", "Alarm_Type", "Hour", "Day_Of_Week", "Month", "Weekend"],
            "threshold": 0.55,
            "validation_metrics": {"macro_f1": 0.578, "accuracy": 0.9289},
            "test_metrics": {"macro_f1": 0.578, "level_4_support": 3, "level_4_precision": 0.0508},
            "calibration": {"note": "Abstains below 0.55 confidence; never makes autonomous safety escalations."},
            "deployment_status": "EXPERIMENTAL",
            "known_limitations": "External dataset IM009B-XLS-ENG is not bundled in repo; heavily imbalanced target (Level_4 support=3).",
            "limitations": "Heavily imbalanced target (Level_4 support=3). Level_1..Level_4 ordinal meaning is undefined in source.",
            "model_card": "docs/ML_MODEL_CARD.md",
        },
    ]
    for m in models_list:
        m["artifact_exists"] = (ROOT / m["artifact_path"]).is_file()
        if not m["artifact_exists"]:
            m["deployment_status"] = "ARTIFACT_MISSING"

    registry = {
        "updated_at": now_iso,
        "models": models_list,
    }
    (REGISTRY_DIR / "registry.json").write_text(json.dumps(registry, indent=2), encoding="utf-8")
    return {"comparison": comparison["report"], "markov_eval": markov_eval, "registry": registry}


if __name__ == "__main__":
    result = run_v2_training()
    print("Winning chattering model:", result["comparison"]["winning_model"])
    print("Markov top-1 vs persistence:", result["markov_eval"]["top1_accuracy"], "vs", result["markov_eval"]["persistence_baseline_accuracy"])
