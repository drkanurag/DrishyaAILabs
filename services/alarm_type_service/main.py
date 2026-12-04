"""Stateless HTTP service for the workbook's alarm-tag taxonomy model."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import joblib
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from src.alarm_type_pipeline import predict_alarm_type

ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = ROOT / "models" / "alarm_type_model.joblib"
app = FastAPI(title="Alarm Type Service", version="1.0.0")


class AlarmTypePredictionRequest(BaseModel):
    so: str = Field(min_length=1, max_length=120)
    atd: float = Field(ge=0)
    chb: int = Field(ge=0, le=1)
    month: int = Field(ge=1, le=12)
    hour_band: str = Field(min_length=1, max_length=20)
    week: str = Field(min_length=1, max_length=20)


@lru_cache(maxsize=1)
def get_model():
    if not MODEL_PATH.exists():
        raise FileNotFoundError("Alarm-type artifact is missing. Run notebooks/08_supporting_model_training.py.")
    return joblib.load(MODEL_PATH)


@app.get("/healthz")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "alarm-type"}


@app.post("/v1/alarm-types/predictions")
def predict(request: AlarmTypePredictionRequest) -> dict:
    try:
        return predict_alarm_type(get_model(), {
            "SO": request.so, "ATD": request.atd, "CHB": request.chb,
            "M": request.month, "H": request.hour_band, "Week": request.week,
        })
    except (FileNotFoundError, ValueError) as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
