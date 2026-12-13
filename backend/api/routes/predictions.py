"""Predictive intelligence, model registry, and drift monitoring routes."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.app.config import ROOT_DIR, settings
from backend.core.database import get_conn, record_audit
from backend.services.prediction_service import sequence_history, selected_version
from pydantic import BaseModel, Field
from datetime import datetime, timezone
import uuid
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
        description="Trained alarm category, e.g. Pressure_Alarm",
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
    data["selected_version"] = selected_version(actor["site_id"])
    data["simulation"] = settings.ENVIRONMENT == "SIMULATION"
    if actor["role"] == "admin":
        data["history"] = sequence_history(actor["site_id"])
    return data


class Choice(BaseModel):
    version: str | None
    reason: str = Field(min_length=5, max_length=300)


@router.post("/models/sequence")
def select_experiment(req: Choice, actor=Depends(permission("write:all"))):
    site = actor["site_id"]
    if settings.ENVIRONMENT != "SIMULATION" or not any(
        s["site_id"] == site and s["environment"] == "SIMULATION"
        for s in actor["sites"]
    ):
        raise HTTPException(
            403, "Only simulation sites support experimental comparisons"
        )
    uid = None
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as db:
        if req.version is not None:
            name = "next_alarm_markov_sequence"
            model = next(
                (
                    m
                    for m in get_model_registry()["models"]
                    if m["model_name"] == name and m["model_version"] == req.version
                ),
                None,
            )
            if (
                not model
                or not model["artifact_verified"]
                or not model["dataset_verified"]
                or model["deployment_status"] != "EXPERIMENTAL"
            ):
                raise HTTPException(422, "Unavailable or incompatible experiment")
            uid = db.execute(
                """INSERT INTO model_registry(model_id,site_id,name,version,stage) VALUES(:p0,:p1,:p2,:p3,'EXPERIMENTAL')
              ON CONFLICT(site_id,name,version) DO UPDATE SET stage=excluded.stage RETURNING model_id""",
                (str(uuid.uuid4()), site, name, req.version),
            ).fetchone()["model_id"]
            db.execute(
                "INSERT INTO model_evaluations(evaluation_id,model_id,metrics,created_at) VALUES(:p0,:p1,:p2,:p3)",
                (
                    str(uuid.uuid4()),
                    uid,
                    json.dumps(
                        {
                            k: model[k]
                            for k in (
                                "artifact_sha256",
                                "validation_metrics",
                                "test_metrics",
                            )
                        }
                    ),
                    now,
                ),
            )
        db.execute(
            "INSERT INTO model_choices(site_id,model_id,actor,reason,created_at) VALUES (:p0,:p1,:p2,:p3,:p4)",
            (site, uid, actor["username"], req.reason, now),
        )
        record_audit(
            db,
            actor["username"],
            actor["role"],
            "SEQUENCE_EXPERIMENT",
            "model",
            uid,
            req.model_dump(),
        )
    return {"version": req.version, "operational": False}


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
        "validation": comparison["candidates"][comparison["winning_model"]][
            "validation_metrics"
        ],
        "baseline": comparison["majority_baseline"],
        "calibration": comparison["untouched_test_evaluation"]["calibration"],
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
