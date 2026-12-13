"""Model registry, artifact verification, point-in-time chattering prediction, Markov next-alarm, and drift monitoring."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import pandas as pd
from sqlalchemy import func, select

from backend.core.database import session_scope
from backend.core.models import AlarmEvent, OperatorFeedback
from src.features.chattering_features import build_chattering_features
from src.sequence.sequence_service import SequenceModelService

ROOT_DIR = Path(__file__).resolve().parents[2]
REGISTRY_PATH = ROOT_DIR / "models" / "registry" / "registry.json"
CHATTERING_MODEL_PATH = ROOT_DIR / "models" / "registry" / "chattering_pit_v2.joblib"


def get_model_registry() -> dict[str, Any]:
    if not REGISTRY_PATH.exists():
        return {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "models": [],
            "warning": "Model registry not yet populated; run src.models.train_v2.",
        }
    data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    for model in data.get("models", []):
        rel_path = model.get("artifact_path", "")
        artifact_exists = bool(rel_path and (ROOT_DIR / rel_path).is_file())
        model["artifact_exists"] = artifact_exists
        if not artifact_exists:
            model["deployment_status"] = "ARTIFACT_MISSING"
    return data


def predict_chattering_for_tag(
    site_id: str,
    tag_name: str,
    asset_id: str,
    console_id: str | None = None,
    cutoff: datetime | None = None,
) -> dict[str, Any]:
    cutoff_ts = pd.Timestamp(cutoff or datetime.now(timezone.utc))
    if cutoff_ts.tzinfo is None:
        cutoff_ts = cutoff_ts.tz_localize("UTC")

    with session_scope() as db:
        rows = (
            db.execute(
                select(AlarmEvent)
                .where(AlarmEvent.site_id == site_id)
                .order_by(AlarmEvent.occurred_at.asc())
            )
            .scalars()
            .all()
        )
        records = [
            {
                "event_id": r.event_id,
                "site_id": r.site_id,
                "asset_id": r.asset_id,
                "console_id": r.console_id,
                "tag_name": r.tag_name,
                "alarm_type": r.alarm_type,
                "state": r.state,
                "priority": r.priority,
                "occurred_at": r.occurred_at,
            }
            for r in rows
        ]

    events_df = (
        pd.DataFrame(records)
        if records
        else pd.DataFrame(
            columns=["event_id", "site_id", "asset_id", "console_id", "tag_name", "alarm_type", "state", "priority", "occurred_at"]
        )
    )

    feats = build_chattering_features(
        events_df,
        cutoff=cutoff_ts,
        tag_name=tag_name,
        asset_id=asset_id,
        console_id=console_id,
    )

    freshness_minutes: float | None = None
    if not events_df.empty:
        latest_ts = pd.to_datetime(events_df["occurred_at"], errors="coerce", utc=True).max()
        if pd.notna(latest_ts):
            freshness_minutes = round(max((datetime.now(timezone.utc) - latest_ts.to_pydatetime()).total_seconds() / 60.0, 0.0), 2)

    model_version = "heuristic-fallback-1.0"
    probability = 0.0
    threshold = 0.5
    is_chattering_predicted = False
    measured_test_roc_auc: float | None = None

    if CHATTERING_MODEL_PATH.exists():
        bundle = joblib.load(CHATTERING_MODEL_PATH)
        model = bundle["model"]
        feat_cols = bundle["feature_columns"]
        threshold = float(bundle.get("threshold", 0.5))
        model_version = f"{bundle.get('model_name', 'pit')}-v{bundle.get('version', '2.0.0')}"
        X_row = pd.DataFrame([{c: feats.get(c, 0.0) for c in feat_cols}]).fillna(0.0)
        probability = float(model.predict_proba(X_row)[0, 1])
        is_chattering_predicted = probability >= threshold
        reg = get_model_registry()
        for m in reg.get("models", []):
            if m.get("model_name") == "chattering_early_warning":
                measured_test_roc_auc = (m.get("test_metrics") or {}).get("roc_auc")
    else:
        r30 = int(feats.get("repeat_30m", 0))
        probability = min(0.95, round(0.15 + 0.22 * r30, 4))
        is_chattering_predicted = r30 >= 3

    contributing = [
        {"feature": k, "value": v}
        for k, v in sorted(
            feats.items(),
            key=lambda kv: abs(float(kv[1])) if isinstance(kv[1], (int, float)) else 0.0,
            reverse=True,
        )[:6]
    ]

    return {
        "tag_name": tag_name,
        "asset_id": asset_id,
        "prediction": "CHATTERING_RISK" if is_chattering_predicted else "NORMAL_BEHAVIOR",
        "is_chattering_predicted": is_chattering_predicted,
        "probability": round(probability, 4),
        "confidence": round(probability, 4),
        "measured_test_roc_auc": measured_test_roc_auc,
        "threshold": threshold,
        "prediction_horizon": "Next 30 minutes",
        "contributing_features": contributing,
        "historical_evidence": {
            "repeat_10m": feats.get("repeat_10m", 0),
            "repeat_30m": feats.get("repeat_30m", 0),
            "repeat_60m": feats.get("repeat_60m", 0),
            "minutes_since_previous": round(float(feats.get("minutes_since_previous", 0.0)), 2),
        },
        "model_version": model_version,
        "data_freshness_minutes": freshness_minutes,
        "limitations": (
            "Model probability reflects trailing event cadence on the training distribution; "
            "it is not a guarantee of plant failure and must be weighed against measured test metrics."
        ),
    }


def predict_next_alarm(current_alarm_type: str, asset_id: str | None = None, top_k: int = 3) -> dict[str, Any]:
    svc = SequenceModelService()
    return svc.predict_next(current_alarm_type=current_alarm_type, asset_id=asset_id, top_k=top_k)


def get_drift_status(site_id: str = "sagd-demo-01") -> dict[str, Any]:
    """Compute prediction/data freshness & feedback-based drift indicators."""
    with session_scope() as db:
        fb_rows = db.execute(
            select(OperatorFeedback.feedback_category, func.count())
            .where(OperatorFeedback.site_id == site_id)
            .group_by(OperatorFeedback.feedback_category)
        ).all()
        max_ts, cnt = db.execute(
            select(func.max(AlarmEvent.occurred_at), func.count())
            .where(AlarmEvent.site_id == site_id)
        ).one()

    fb_counts = {str(cat): int(c) for cat, c in fb_rows}
    total_fb = sum(fb_counts.values())
    neg_fb = fb_counts.get("PREDICTION_INCORRECT", 0) + fb_counts.get("FALSE_ALERT", 0)
    false_alert_ratio = round(neg_fb / total_fb, 3) if total_fb > 0 else 0.0

    drift_alert = total_fb >= 5 and false_alert_ratio > 0.35
    return {
        "site_id": site_id,
        "latest_event_at": max_ts.isoformat() if hasattr(max_ts, "isoformat") else max_ts,
        "total_events_stored": int(cnt or 0),
        "operator_feedback_counts": fb_counts,
        "false_alert_feedback_ratio": false_alert_ratio,
        "drift_status": "DEGRADATION_WARNING" if drift_alert else "HEALTHY" if cnt else "UNAVAILABLE",
        "retraining_policy": "Automatic retraining on unverified feedback is disabled; requires verified outcome review.",
    }
