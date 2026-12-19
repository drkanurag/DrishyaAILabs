"""Stateless HTTP service for the workbook's alarm-tag taxonomy model."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from services.auth import require_legacy_service_token
from src.alarm_type_pipeline import predict_alarm_type
from src.model_loader import load_verified_joblib

ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = ROOT / "models" / "registry" / "alarm_type_model.joblib"
app = FastAPI(title="Alarm Type Service (Deprecated)", version="1.0.0")


class AlarmTypePredictionRequest(BaseModel):
    so: str = Field(min_length=1, max_length=120)
    atd: float = Field(ge=0)
    chb: int = Field(ge=0, le=1)
    month: int = Field(ge=1, le=12)
    hour_band: str = Field(min_length=1, max_length=20)
    week: str = Field(min_length=1, max_length=20)


@lru_cache(maxsize=1)
def get_model():
    return load_verified_joblib(MODEL_PATH)


@app.get("/healthz")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "alarm-type", "deprecated": "true"}


@app.post("/v1/alarm-types/predictions", dependencies=[Depends(require_legacy_service_token)])
def predict(request: AlarmTypePredictionRequest) -> dict:
    try:
        return predict_alarm_type(get_model(), {
            "SO": request.so, "ATD": request.atd, "CHB": request.chb,
            "M": request.month, "H": request.hour_band, "Week": request.week,
        })
    except (FileNotFoundError, ValueError) as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
