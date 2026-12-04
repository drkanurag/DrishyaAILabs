"""Stateless HTTP service for external-workbook severity predictions."""

from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from pathlib import Path

import joblib
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from src.external_alarm_pipeline import predict_external_severity

ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = ROOT / "models" / "external_severity_model.joblib"
app = FastAPI(title="Severity Service", version="1.0.0")


class SeverityPredictionRequest(BaseModel):
    timestamp: datetime
    tag_name: str = Field(min_length=1, max_length=120)
    alarm_group: str = Field(min_length=1, max_length=120)
    alarm_type: str = Field(min_length=1, max_length=120)


@lru_cache(maxsize=1)
def get_model():
    if not MODEL_PATH.exists():
        raise FileNotFoundError("Severity artifact is missing. Run notebooks/07_external_dataset_training.py.")
    return joblib.load(MODEL_PATH)


@app.get("/healthz")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "severity"}


@app.post("/v1/severity/predictions")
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
