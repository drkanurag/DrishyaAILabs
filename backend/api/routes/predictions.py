"""Predictive intelligence, anomaly detection, model registry, and drift monitoring routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.core.database import get_db
from backend.core.security import get_current_actor, require_permission, require_site_access
from backend.schemas.alarm import ChatteringPredictionRequest
from backend.services.analytics import compute_chattering_tags, get_bad_actors, _load_events_df
from backend.services.prediction_service import (
    get_drift_status,
    get_model_registry,
    predict_chattering_for_tag,
    predict_next_alarm,
)

router = APIRouter(prefix="/api/v1", tags=["predictions"])


@router.get("/predictions/next-alarm")
def get_next_alarm_prediction(
    current_alarm_type: str = Query(..., description="Current alarm category: Level, Flow, Pressure, Temperature, Others"),
    asset_id: str | None = None,
    top_k: int = Query(default=3, ge=1, le=5),
    actor: dict[str, Any] = Depends(get_current_actor),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    try:
        return predict_next_alarm(current_alarm_type=current_alarm_type, asset_id=asset_id, top_k=top_k)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/predictions/chattering")
def post_chattering_prediction(
    req: ChatteringPredictionRequest,
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, req.site_id)
    return predict_chattering_for_tag(
        site_id=req.site_id,
        tag_name=req.tag_name,
        asset_id=req.asset_id,
        console_id=req.console_id,
        cutoff=req.cutoff,
    )


@router.get("/predictions/anomalies")
def get_predictive_anomalies(
    site_id: str = "sagd-demo-01",
    hours: int = Query(default=24, ge=1, le=720),
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Identify abnormal alarm cadence, recurring asset anomalies, and degradation signals without fabricating RUL."""
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    df = _load_events_df(site_id=site_id, hours=hours, db=db)
    chatter = compute_chattering_tags(df)
    bad_actors = get_bad_actors(site_id=site_id, hours=hours)

    anomalies: list[dict[str, Any]] = []
    for c in chatter:
        anomalies.append(
            {
                "anomaly_type": "REPEATED_CHATTER_BURST",
                "tag_name": c["tag_name"],
                "asset_id": c["asset_id"],
                "severity": "HIGH" if c["chattering_classification"] == "SEVERE_CHATTER" else "MEDIUM",
                "evidence": f"{c['peak_30m_repeats']} occurrences in 30m (avg interval {c['avg_interval_minutes']} min).",
                "rul_claim": "NOT_ESTIMATED (requires labeled maintenance/failure history)",
            }
        )
    for b in bad_actors[:5]:
        if b["occurrences"] >= 3 and not any(a["tag_name"] == b["tag_name"] for a in anomalies):
            anomalies.append(
                {
                    "anomaly_type": "ELEVATED_RECURRENCE_PATTERN",
                    "tag_name": b["tag_name"],
                    "asset_id": b["asset_id"],
                    "severity": "MEDIUM",
                    "evidence": f"{b['occurrences']} total alarms ({b['volume_pct']}% of site volume).",
                    "rul_claim": "NOT_ESTIMATED (requires labeled maintenance/failure history)",
                }
            )
    return {
        "site_id": site_id,
        "window_hours": hours,
        "anomalies": anomalies,
        "disclaimer": "Anomaly signals reflect alarm cadence and recurrence; RUL/failure probabilities are not claimed without labeled maintenance failure data.",
    }


@router.get("/models/registry")
def list_models(actor: dict[str, Any] = Depends(get_current_actor)) -> dict[str, Any]:
    require_permission(actor, "read:all")
    return get_model_registry()


@router.get("/models/drift")
def model_drift(
    site_id: str = "sagd-demo-01",
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    return get_drift_status(site_id=site_id)
