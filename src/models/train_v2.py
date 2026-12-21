"""V2 leakage-free training & evaluation pipeline for Drishya Plant Intelligence."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from src.alarm_pipeline import generate_bursty_synthetic_alarm_data
from src.evaluation.model_comparison import (
    assert_beats_baselines,
    assert_lower_ci_beats_baselines,
    bootstrap_ci,
    compare_and_select_model,
)
from src.evaluation.temporal_evaluation import chronological_split, deduplicate_events
from src.features.chattering_features import (
    build_point_in_time_matrix,
    label_forward_chattering,
)
from src.sequence.markov_engine import (
    fit_hierarchical_markov_artifact,
)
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
    "historical_chattering_frequency",
    "unique_tags_console",
    "utc_hour",
]


HIERARCHY_PROVENANCE = (
    "PROXY_HIERARCHY: tag_name is synthesized as '<Device_ID>-<Alarm_Type[:3]>' "
    "and console_id is mapped from 'Department'. These are NOT real DCS tags or "
    "operator consoles; any metrics depending on tag_name or console_id reflect "
    "this synthetic proxy only."
)


def load_canonical_training_frame(csv_path: Path = DATA_PATH) -> pd.DataFrame:
    """Adapt the repository's synthetic CSV into canonical event columns.

    WARNING: ``tag_name`` is fabricated from ``Device_ID`` + the first 3 letters
    of ``Alarm_Type``, and ``console_id`` uses ``Department``. Do not treat
    per-tag or per-console metrics from this adapter as real plant hierarchy results.
    """
    import warnings

    warnings.warn(HIERARCHY_PROVENANCE, UserWarning, stacklevel=2)
    raw = pd.read_csv(csv_path)
    df = pd.DataFrame(
        {
            "source_event_id": raw["Alarm_ID"].astype(str),
            "site_id": "synthetic",
            "asset_id": raw["Device_ID"].astype(str),
            "console_id": raw["Department"].astype(str),
            "tag_name": raw["Device_ID"].astype(str)
            + "-"
            + raw["Alarm_Type"].astype(str).str[:3].str.upper(),
            "alarm_type": raw["Alarm_Type"].astype(str),
            "state": "ACTIVE",
            "priority": raw["Severity"].astype(str),
            "occurred_at": pd.to_datetime(raw["Timestamp"], errors="coerce", utc=True),
            "is_chattering": raw["Repeated_Alarm_Flag"].astype(int),
        }
    )
    return (
        df.dropna(subset=["occurred_at"])
        .sort_values("occurred_at", kind="stable")
        .reset_index(drop=True)
    )


def run_v2_training(
    csv_path: Path = DATA_PATH, *, register_sequence=None, threshold_options=None
) -> dict[str, Any]:
    events, _ = deduplicate_events(load_canonical_training_frame(csv_path))
    pit_features = build_point_in_time_matrix(events)
    modeling_df = pd.concat([events, pit_features], axis=1)

    from sklearn.tree import DecisionTreeClassifier

    candidates = {
        "decision_tree": DecisionTreeClassifier(
            max_depth=5, class_weight="balanced", random_state=42
        ),
        "logistic_regression": make_pipeline(
            StandardScaler(),
            LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42),
        ),
        "random_forest": RandomForestClassifier(
            n_estimators=150, max_depth=8, class_weight="balanced", random_state=42
        ),
        "gradient_boosting": GradientBoostingClassifier(
            n_estimators=120, max_depth=4, random_state=42
        ),
        "xgboost": XGBClassifier(
            n_estimators=120,
            n_jobs=1,
            max_depth=4,
            learning_rate=0.08,
            eval_metric="logloss",
            random_state=42,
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
        threshold_options=threshold_options,
    )

    # Evaluate the requested future outcome separately. Never substitute the synthetic flag.
    target = events.groupby(["site_id", "tag_name"]).occurred_at.shift(-2)
    bursts = target - events.occurred_at <= pd.Timedelta(minutes=30)
    raw = pd.read_csv(csv_path)
    audit = {
        "hierarchy_provenance": HIERARCHY_PROVENANCE,
        "rows": len(raw),
        "unique_ids": int(raw.Alarm_ID.nunique()),
        "start": str(events.occurred_at.min()),
        "end": str(events.occurred_at.max()),
        "flag_positive": int(raw.Repeated_Alarm_Flag.sum()),
        "flag_mismatches": int(
            (raw.Repeated_Alarm_Flag != (raw.Previous_Alarm_Count > 0)).sum()
        ),
        "devices": int(raw.Device_ID.nunique()),
        "two_more_within_30m": int(bursts.sum()),
        "unique_dates": int(events.occurred_at.dt.date.nunique()),
        "device_prevalence_range": [
            float(x)
            for x in raw.groupby("Device_ID")
            .Repeated_Alarm_Flag.mean()
            .agg(["min", "max"])
        ],
    }
    (EVAL_DIR / "label_audit.json").write_text(json.dumps(audit, indent=2))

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
        model_version=register_sequence or "research",
    )
    markov_eval = evaluate_future_sequence(test_df, markov_artifact)
    (EVAL_DIR / "markov_evaluation_report.json").write_text(
        json.dumps(markov_eval, indent=2)
    )
    # Enforce baseline promotion gate before any model could be registered.
    if register_sequence:
        if csv_path != DATA_PATH:
            raise ValueError(
                "Only the built-in research dataset can be registered here"
            )
        validation = evaluate_future_sequence(
            val_df, fit_hierarchical_markov_artifact(train_df, min_asset_transitions=20)
        )
        register_experiment(markov_artifact, validation, markov_eval)
    # No publish step for the synthetic repeat flag.
    return {
        "comparison": comparison["report"],
        "markov_eval": markov_eval,
        "audit": audit,
    }


def run_bursty_simulation_evaluation(
    *,
    n_tags: int = 16,
    hours: int = 168,
    seed: int = 42,
    output_path: Path | None = None,
    threshold_options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """SIMULATION ONLY: evaluate candidate models on forward 3-in-30m chattering labels.

    Calls ``assert_beats_baselines()`` explicitly; simulation results are never
    treated as industrial validation and never promote a production model.
    """
    from sklearn.tree import DecisionTreeClassifier

    events = generate_bursty_synthetic_alarm_data(
        n_tags=n_tags, hours=hours, seed=seed
    ).sort_values("occurred_at", kind="stable").reset_index(drop=True)
    events["target_chattering_3_in_30m"] = label_forward_chattering(
        events, horizon_minutes=30, min_activations=3
    )
    pit_features = build_point_in_time_matrix(events)
    modeling_df = pd.concat([events, pit_features], axis=1)

    candidates = {
        "decision_tree": DecisionTreeClassifier(
            max_depth=5, class_weight="balanced", random_state=42
        ),
        "logistic_regression": make_pipeline(
            StandardScaler(),
            LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42),
        ),
        "random_forest": RandomForestClassifier(
            n_estimators=120, max_depth=6, class_weight="balanced", random_state=42
        ),
        "gradient_boosting": GradientBoostingClassifier(
            n_estimators=100, max_depth=3, random_state=42
        ),
    }
    opts = threshold_options or dict(
        minimum_specificity=0.70, false_positive_cost=1.0, false_negative_cost=5.0
    )
    result = compare_and_select_model(
        events=modeling_df,
        feature_cols=POINT_IN_TIME_FEATURES,
        target_col="target_chattering_3_in_30m",
        candidates=candidates,
        group_col="tag_name",
        time_col="occurred_at",
        output_dir=None,
        calibrate=True,
        threshold_options=opts,
    )
    report = result["report"]
    test_metrics = report["untouched_test_evaluation"]["metrics"]
    baselines = report["baselines"]
    try:
        assert_beats_baselines(test_metrics, baselines, metric="pr_auc")
        gate_passed = True
        gate_reason = "Passed PR-AUC against always_positive, majority_class, persistence_rule, and tag_frequency_rule."
    except ValueError as exc:
        gate_passed = False
        gate_reason = str(exc)

    summary = {
        "provenance": "SIMULATION_ONLY",
        "disclaimer": (
            "Generated by generate_bursty_synthetic_alarm_data(). "
            "Simulation is NOT industrial validation. Operational deployment stays disabled."
        ),
        "generator": {"n_tags": n_tags, "hours": hours, "seed": seed},
        "target_definition": ">=3 ACTIVE activations of the same (site_id, tag_name) within [t, t+30m]",
        "positive_rate": float(events["target_chattering_3_in_30m"].mean()),
        "positive_count": int(events["target_chattering_3_in_30m"].sum()),
        "dataset_audit": report["dataset_audit"],
        "winning_model": report["winning_model"],
        "winning_threshold": report["winning_threshold"],
        "untouched_test_metrics": {
            k: test_metrics.get(k)
            for k in (
                "roc_auc",
                "pr_auc",
                "balanced_accuracy",
                "macro_f1",
                "binary_f1",
                "confusion_matrix",
            )
        },
        "baselines_pr_auc": {
            name: b.get("pr_auc") for name, b in baselines.items()
        },
        "baselines_balanced_accuracy": {
            name: b.get("balanced_accuracy") for name, b in baselines.items()
        },
        "equipment_holdout_roc_auc": report.get("equipment_holdout", {}).get(
            "oof_roc_auc"
        ),
        "promotion_gate_passed": gate_passed,
        "promotion_gate_reason": gate_reason,
        "promotion_allowed": False,
    }
    target_path = output_path or (EVAL_DIR / "bursty_simulation_report.json")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def run_bursty_multiseed_evaluation(
    *,
    n_seeds: int = 20,
    n_tags: int = 24,
    hours: int = 336,
    base_seed: int = 100,
    output_path: Path | None = None,
) -> dict[str, Any]:
    """SIMULATION ONLY: 20-seed bootstrap CI evaluation on forward 3-in-30m target."""
    from sklearn.metrics import confusion_matrix as sk_cm, precision_score, recall_score, f1_score

    baseline_names = (
        "always_positive",
        "majority_class",
        "persistence_rule",
        "tag_frequency_rule",
    )
    model_scores: dict[str, list[float]] = {"pr_auc": [], "roc_auc": [], "recall": [], "specificity": []}
    baseline_scores: dict[str, dict[str, list[float]]] = {
        name: {"pr_auc": [], "roc_auc": [], "recall": []} for name in baseline_names
    }
    eq_holdout_aucs: list[float] = []
    persistence_tp_total = 0
    persistence_fp_total = 0
    total_rows = 0
    total_test_pos = 0
    total_test_rows = 0

    # Pool last-seed holdout probs for threshold trade-off table (validation-only selection noted).
    tradeoff_thresholds = [0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50]
    pooled_y: list[np.ndarray] = []
    pooled_p: list[np.ndarray] = []

    for i in range(n_seeds):
        seed = base_seed + i
        events = (
            generate_bursty_synthetic_alarm_data(n_tags=n_tags, hours=hours, seed=seed)
            .sort_values("occurred_at", kind="stable")
            .reset_index(drop=True)
        )
        events["target_chattering_3_in_30m"] = label_forward_chattering(
            events, horizon_minutes=30, min_activations=3
        )
        total_rows += len(events)
        pit = build_point_in_time_matrix(events)
        modeling_df = pd.concat([events, pit], axis=1)
        train_df, val_df, test_df = chronological_split(modeling_df, time_col="occurred_at")
        X_train = train_df[POINT_IN_TIME_FEATURES].fillna(0.0)
        y_train = train_df["target_chattering_3_in_30m"].to_numpy(dtype=int)
        X_test = test_df[POINT_IN_TIME_FEATURES].fillna(0.0)
        y_test = test_df["target_chattering_3_in_30m"].to_numpy(dtype=int)
        total_test_pos += int(y_test.sum())
        total_test_rows += len(y_test)
        if len(np.unique(y_train)) < 2 or len(np.unique(y_test)) < 2:
            continue

        model = RandomForestClassifier(
            n_estimators=100, max_depth=6, class_weight="balanced", random_state=seed
        )
        model.fit(X_train, y_train)
        probs = model.predict_proba(X_test)[:, 1]
        pooled_y.append(y_test)
        pooled_p.append(probs)

        from sklearn.metrics import average_precision_score, roc_auc_score

        model_scores["pr_auc"].append(float(average_precision_score(y_test, probs)))
        model_scores["roc_auc"].append(float(roc_auc_score(y_test, probs)))
        preds = (probs >= 0.5).astype(int)
        tn, fp, fn, tp = sk_cm(y_test, preds, labels=[0, 1]).ravel()
        model_scores["recall"].append(float(tp / max(tp + fn, 1)))
        model_scores["specificity"].append(float(tn / max(tn + fp, 1)))

        from src.evaluation.group_evaluation import evaluate_grouped_cv

        eq = evaluate_grouped_cv(
            RandomForestClassifier(
                n_estimators=60, max_depth=6, class_weight="balanced", random_state=seed
            ),
            X_train,
            y_train,
            train_df["asset_id"],
            timestamps=train_df["occurred_at"],
        )
        if eq.get("oof_roc_auc") is not None:
            eq_holdout_aucs.append(float(eq["oof_roc_auc"]))

        from src.evaluation.model_comparison import compute_chattering_baselines

        baselines = compute_chattering_baselines(
            train_df, test_df, target_col="target_chattering_3_in_30m", group_col="tag_name"
        )
        pcm = baselines["persistence_rule"]["confusion_matrix"]
        persistence_tp_total += int(pcm["tp"])
        persistence_fp_total += int(pcm["fp"])
        for bname in baseline_names:
            bm = baselines[bname]
            baseline_scores[bname]["pr_auc"].append(float(bm["pr_auc"]))
            baseline_scores[bname]["roc_auc"].append(float(bm["roc_auc"]))
            baseline_scores[bname]["recall"].append(
                float(bm["per_class"]["1"]["recall"])
            )

    model_ci = {k: bootstrap_ci(v, seed=42) for k, v in model_scores.items()}
    baseline_ci = {
        bname: {m: bootstrap_ci(vals, seed=42) for m, vals in mdict.items()}
        for bname, mdict in baseline_scores.items()
    }
    pr_baseline_cis = {b: baseline_ci[b]["pr_auc"] for b in baseline_names}
    try:
        assert_lower_ci_beats_baselines(model_ci["pr_auc"], pr_baseline_cis, metric="pr_auc")
        ci_gate_passed = True
        ci_gate_reason = "Lower 95% bootstrap CI for PR-AUC strictly exceeds every baseline upper 95% CI."
    except ValueError as exc:
        ci_gate_passed = False
        ci_gate_reason = str(exc)

    y_all = np.concatenate(pooled_y)
    p_all = np.concatenate(pooled_p)
    threshold_table = []
    for thr in tradeoff_thresholds:
        pred = (p_all >= thr).astype(int)
        tn, fp, fn, tp = sk_cm(y_all, pred, labels=[0, 1]).ravel()
        threshold_table.append(
            {
                "threshold": thr,
                "precision": round(float(precision_score(y_all, pred, zero_division=0)), 4),
                "recall": round(float(recall_score(y_all, pred, zero_division=0)), 4),
                "specificity": round(float(tn / max(tn + fp, 1)), 4),
                "f1": round(float(f1_score(y_all, pred, zero_division=0)), 4),
                "tn": int(tn),
                "fp": int(fp),
                "fn": int(fn),
                "tp": int(tp),
            }
        )

    summary = {
        "provenance": "SIMULATION_ONLY",
        "disclaimer": (
            "Multi-seed synthetic simulation (NOT industrial validation). "
            "Operational promotion stays blocked until prospective plant data meets "
            "recall >= 90% and specificity >= 70%."
        ),
        "n_seeds": n_seeds,
        "generator": {"n_tags": n_tags, "hours": hours, "base_seed": base_seed},
        "total_simulated_events": total_rows,
        "total_test_events": total_test_rows,
        "total_test_positives": total_test_pos,
        "test_positive_rate": float(total_test_pos / max(total_test_rows, 1)),
        "model": "random_forest (class_weight=balanced, max_depth=6, threshold=0.50)",
        "model_metrics_ci95": model_ci,
        "baselines_ci95": baseline_ci,
        "equipment_holdout_oof_roc_auc_ci95": bootstrap_ci(eq_holdout_aucs, seed=42),
        "persistence_rule_diagnostics": {
            "total_tp_across_seeds": persistence_tp_total,
            "total_fp_across_seeds": persistence_fp_total,
            "note": (
                "Binary persistence_rule yields constant-0 or low-recall scores on sparse bursts; "
                "when TP is 0 or few, average_precision_score collapses near class prevalence."
            ),
        },
        "pooled_threshold_tradeoff": threshold_table,
        "lower_ci_gate_passed": ci_gate_passed,
        "lower_ci_gate_reason": ci_gate_reason,
        "promotion_allowed": False,
    }
    target_path = output_path or (EVAL_DIR / "bursty_simulation_report.json")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def register_experiment(artifact, validation, test):
    import hashlib
    import platform
    import re
    from importlib.metadata import version
    from datetime import datetime, timezone

    v = artifact["model_version"]
    if not re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+", v):
        raise ValueError("Use a numeric major.minor.patch version")
    path = REGISTRY_DIR / f"markov_{v}.json"
    registry = REGISTRY_DIR / "registry.json"
    data = json.loads(registry.read_text())
    name = "next_alarm_markov_sequence"
    if path.exists() or any(
        m["model_name"] == name and m["model_version"] == v for m in data["models"]
    ):
        raise ValueError("Version already registered")
    content = json.dumps(artifact, allow_nan=False, sort_keys=True)
    now = datetime.now(timezone.utc).isoformat()
    data["models"].insert(
        -1,
        dict(
            model_name=name,
            model_version=v,
            algorithm="Asset, UTC shift and plant Markov transitions",
            artifact_path=path.relative_to(ROOT).as_posix(),
            artifact_sha256=hashlib.sha256(content.encode()).hexdigest(),
            training_dataset=DATA_PATH.relative_to(ROOT).as_posix(),
            dataset_sha256=hashlib.sha256(DATA_PATH.read_text().encode()).hexdigest(),
            trained_at=artifact["trained_at"],
            training_environment=dict(
                python=platform.python_version(),
                libraries={
                    pkg: version(pkg) for pkg in ("pandas", "numpy", "scikit-learn")
                },
            ),
            feature_schema=["alarm_type", "asset_id", "occurred_at"],
            threshold=None,
            validation_metrics=validation,
            test_metrics=test,
            calibration={"top1_brier": test.get("top1_calibration_brier")},
            deployment_status="EXPERIMENTAL",
            operational=False,
            limitations="Synthetic sequence only. Adjacent events can share timestamps. No prospective plant validation.",
            model_card="docs/ML_MODEL_CARD.md",
            last_evaluation_date=now,
        ),
    )
    data["updated_at"] = now
    with path.open("x", encoding="utf8") as f:
        f.write(content)
    temp = registry.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, allow_nan=False))
    temp.replace(registry)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--register-sequence")
    parser.add_argument("--minimum-specificity", type=float, default=0.70)
    parser.add_argument("--fp-cost", type=float, default=1.0)
    parser.add_argument("--fn-cost", type=float, default=5.0)
    args = parser.parse_args()
    result = run_v2_training(
        register_sequence=args.register_sequence,
        threshold_options=dict(
            minimum_specificity=args.minimum_specificity,
            false_positive_cost=args.fp_cost,
            false_negative_cost=args.fn_cost,
        ),
    )
    print("Winning chattering model:", result["comparison"]["winning_model"])
    print(
        "Markov top-1 vs persistence:",
        result["markov_eval"]["top1_accuracy"],
        "vs",
        result["markov_eval"]["persistence_baseline_accuracy"],
    )
