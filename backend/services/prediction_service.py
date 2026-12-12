"""Model registry, point-in-time chattering prediction, Markov next-alarm, and drift monitoring."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from backend.core.database import get_conn
from src.features.chattering_features import build_chattering_features
from src.sequence.sequence_service import SequenceModelService

ROOT_DIR = Path(__file__).resolve().parents[2]
REGISTRY_PATH = ROOT_DIR / "models" / "registry" / "registry.json"
CHATTERING_MODEL_PATH = ROOT_DIR / "models" / "registry" / "chattering_pit_v2.joblib"


def get_model_registry() -> dict[str, Any]:
    if REGISTRY_PATH.exists():
        return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    return {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "models": [],
        "warning": "Model registry not yet populated; run src.models.train_v2.",
    }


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

    with get_conn() as conn:
        rows = conn.execute(
            """SELECT event_id, site_id, asset_id, console_id, tag_name, alarm_type, state, priority, occurred_at
               FROM alarm_events
               WHERE site_id = ?
               ORDER BY occurred_at ASC""",
            (site_id,),
        ).fetchall()

    events_df = pd.DataFrame([dict(r) for r in rows]) if rows else pd.DataFrame(
        columns=["event_id", "site_id", "asset_id", "console_id", "tag_name", "alarm_type", "state", "priority", "occurred_at"]
    )

    feats = build_chattering_features(
        events_df,
        cutoff=cutoff_ts,
        tag_name=tag_name,
        asset_id=asset_id,
        console_id=console_id,
    )

    # Data freshness
    freshness_minutes: float | None = None
    if not events_df.empty:
        latest_ts = pd.to_datetime(events_df["occurred_at"], errors="coerce", utc=True).max()
        if pd.notna(latest_ts):
            freshness_minutes = round(max((datetime.now(timezone.utc) - latest_ts.to_pydatetime()).total_seconds() / 60.0, 0.0), 2)

    model_version = "heuristic-fallback-1.0"
    probability = 0.0
    threshold = 0.5
    is_chattering_predicted = False

    if CHATTERING_MODEL_PATH.exists():
        bundle = joblib.load(CHATTERING_MODEL_PATH)
        model = bundle["model"]
        feat_cols = bundle["feature_columns"]
        threshold = float(bundle.get("threshold", 0.5))
        model_version = f"{bundle.get('model_name', 'pit')}-v{bundle.get('version', '2.0.0')}"
        X_row = pd.DataFrame([{c: feats.get(c, 0.0) for c in feat_cols}]).fillna(0.0)
        probability = float(model.predict_proba(X_row)[0, 1])
        is_chattering_predicted = probability >= threshold
    else:
        # Transparent rule-based fallback until v2 artifact finishes training
        r30 = int(feats.get("repeat_30m", 0))
        probability = min(0.95, round(0.15 + 0.22 * r30, 4))
        is_chattering_predicted = r30 >= 3

    # Top contributing features (non-zero trailing signals)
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
        "confidence": round(probability, 4),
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
        "limitations": "Point-in-time prediction reflects trailing event cadence only; does not replace process engineering review.",
    }


def predict_next_alarm(current_alarm_type: str, asset_id: str | None = None, top_k: int = 3) -> dict[str, Any]:
    svc = SequenceModelService()
    return svc.predict_next(current_alarm_type=current_alarm_type, asset_id=asset_id, top_k=top_k)


def get_drift_status(site_id: str = "sagd-demo-01") -> dict[str, Any]:
    """Compute basic prediction/data freshness & feedback-based drift indicators."""
    with get_conn() as conn:
        fb_rows = conn.execute(
            "SELECT feedback_category, COUNT(*) as cnt FROM operator_feedback WHERE site_id = ? GROUP BY feedback_category",
            (site_id,),
        ).fetchall()
        latest_ev = conn.execute(
            "SELECT MAX(occurred_at) as max_ts, COUNT(*) as cnt FROM alarm_events WHERE site_id = ?",
            (site_id,),
        ).fetchone()

    fb_counts = {r["feedback_category"]: int(r["cnt"]) for r in fb_rows}
    total_fb = sum(fb_counts.values())
    neg_fb = fb_counts.get("PREDICTION_INCORRECT", 0) + fb_counts.get("FALSE_ALERT", 0)
    false_alert_ratio = round(neg_fb / total_fb, 3) if total_fb > 0 else 0.0

    drift_alert = total_fb >= 5 and false_alert_ratio > 0.35
    return {
        "site_id": site_id,
        "latest_event_at": latest_ev["max_ts"] if latest_ev else None,
        "total_events_stored": int(latest_ev["cnt"]) if latest_ev else 0,
        "operator_feedback_counts": fb_counts,
        "false_alert_feedback_ratio": false_alert_ratio,
        "drift_status": "DEGRADATION_WARNING" if drift_alert else "NOMINAL",
        "retraining_policy": "Automatic retraining on unverified feedback is disabled; requires verified outcome review.",
    }
