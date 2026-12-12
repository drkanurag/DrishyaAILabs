"""Predictive intelligence, model registry, and drift monitoring routes."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.app.config import ROOT_DIR
from backend.core.security import get_current_actor, permission, selected_site
from backend.schemas.alarm import ChatteringPredictionRequest
from backend.services.prediction_service import (
    get_drift_status,
    get_model_registry,
    predict_chattering_for_tag,
    predict_next_alarm,
)

router = APIRouter(prefix="/api/v1", tags=["predictions"])


@router.get("/predictions/next-alarm")
def get_next_alarm_prediction(
    current_alarm_type: str = Query(
        ...,
        description="Current alarm category: Level, Flow, Pressure, Temperature, Others",
    ),
    asset_id: str | None = None,
    top_k: int = Query(default=3, ge=1, le=5),
) -> dict[str, Any]:
    try:
        return predict_next_alarm(
            current_alarm_type=current_alarm_type, asset_id=asset_id, top_k=top_k
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/predictions/chattering")
def post_chattering_prediction(req: ChatteringPredictionRequest) -> dict[str, Any]:
    return predict_chattering_for_tag(
        site_id=req.site_id,
        tag_name=req.tag_name,
        asset_id=req.asset_id,
        console_id=req.console_id,
        cutoff=req.cutoff,
    )


@router.get("/models/registry")
def list_models(actor=Depends(get_current_actor)) -> dict[str, Any]:
    data = get_model_registry()
    if actor["role"] == "operator":
        for model in data["models"]:
            for key in [
                "artifact_path",
                "training_environment",
                "validation_metrics",
                "dataset_sha256",
                "artifact_sha256",
            ]:
                model.pop(key, None)
    return data


@router.get("/models/drift")
def model_drift(site_id: str = Depends(selected_site)) -> dict[str, Any]:
    return get_drift_status(site_id=site_id)


@router.get("/models/evaluation")
def evaluation(actor=Depends(permission("audit"))):
    folder = ROOT_DIR / "reports" / "model_evaluation"
    paths = [
        folder / (item + ".json")
        for item in (
            "label_audit",
            "chattering_comparison_report",
            "markov_evaluation_report",
        )
    ]
    if not all(p.is_file() for p in paths):
        raise HTTPException(503, "No evaluation available")
    audit, comparison, sequence = [
        json.loads(p.read_text(encoding="utf8")) for p in paths
    ]
    return {
        "audit": audit,
        "diagnostics": comparison.get("diagnostics"),
        "test": comparison["untouched_test_evaluation"]["metrics"],
        "model": comparison["winning_model"],
        "sequence": sequence,
        "evaluated": comparison["generated_at"],
    }


@router.get("/predictions/equipment")
def equipment_watch(
    site_id: str = Depends(selected_site), hours: int = Query(24, ge=1, le=720)
):
    """Compare equal observation periods without inferring equipment health."""
    from datetime import datetime, timedelta, timezone
    from backend.core.database import get_conn

    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=hours)
    with get_conn() as db:
        records = db.execute(
            """WITH counts AS (
        SELECT asset_id,
          SUM(CASE WHEN occurred_at>=:p1 THEN 1 ELSE 0 END) AS recent,
          SUM(CASE WHEN occurred_at<:p1 THEN 1 ELSE 0 END) AS previous,
          COUNT(DISTINCT CASE WHEN occurred_at>=:p1 THEN tag_name END) AS tags,
          MAX(occurred_at) AS latest
        FROM alarm_events WHERE site_id=:p0 AND state='ACTIVE' AND asset_id IS NOT NULL
          AND occurred_at>=:p2 AND occurred_at<:p3 GROUP BY asset_id
        ), cases AS (
          SELECT asset_id,COUNT(*) AS incidents FROM incidents WHERE site_id=:p0
          AND created_at>=:p2 AND created_at<:p3 AND asset_id IS NOT NULL GROUP BY asset_id
        )
        SELECT c.*, COALESCE(i.incidents,0) AS incidents
        FROM counts c LEFT JOIN cases i ON c.asset_id=i.asset_id
        WHERE c.recent>=3 AND (c.recent>c.previous OR i.incidents>=2)
        ORDER BY (c.recent-c.previous) DESC,c.recent DESC,c.asset_id LIMIT 25""",
            (
                site_id,
                start.isoformat(),
                (start - timedelta(hours=hours)).isoformat(),
                end.isoformat(),
            ),
        ).fetchall()
    return {
        "hours": hours,
        "as_of": end.isoformat(),
        "items": [dict(r) for r in records],
        "operational_prediction": False,
    }
