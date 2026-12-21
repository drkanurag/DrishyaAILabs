"""Stateless HTTP service for external-workbook severity predictions."""

from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from services.auth import require_legacy_service_token
from src.external_alarm_pipeline import predict_external_severity
from src.model_loader import load_verified_joblib

ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = ROOT / "models" / "registry" / "external_severity_model.joblib"
app = FastAPI(title="Severity Service (Deprecated)", version="1.0.0")


class SeverityPredictionRequest(BaseModel):
    timestamp: datetime
    tag_name: str = Field(min_length=1, max_length=120)
    alarm_group: str = Field(min_length=1, max_length=120)
    alarm_type: str = Field(min_length=1, max_length=120)


@lru_cache(maxsize=1)
def get_model():
    return load_verified_joblib(MODEL_PATH)


@app.get("/healthz")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "severity", "deprecated": "true"}


@app.post("/v1/severity/predictions", dependencies=[Depends(require_legacy_service_token)])
def predict(request: SeverityPredictionRequest) -> dict:
    try:
        return predict_external_severity(get_model(), {
            "Timestamp": request.timestamp,
            "TagName": request.tag_name,
            "Alarm_Group": request.alarm_group,
            "Alarm_Type": request.alarm_type,
        })
    except (FileNotFoundError, ValueError) as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
