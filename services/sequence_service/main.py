"""Stateless HTTP service over the validated next-alarm Markov matrix."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from services.auth import require_legacy_service_token
from src.sequence_pipeline import predict_next_alarm_type

ROOT = Path(__file__).resolve().parents[2]
MATRIX_PATH = ROOT / "models" / "next_alarm_markov.json"
app = FastAPI(title="Sequence Service (Deprecated)", version="1.0.0")


class NextAlarmRequest(BaseModel):
    current_alarm_type: str = Field(min_length=1, max_length=120)
    top_k: int = Field(default=3, ge=1, le=5)


@lru_cache(maxsize=1)
def get_matrix() -> dict:
    if not MATRIX_PATH.exists():
        raise FileNotFoundError("Markov artifact is missing. Run notebooks/08_supporting_model_training.py.")
    return json.loads(MATRIX_PATH.read_text(encoding="utf-8"))


@app.get("/healthz")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "sequence", "deprecated": "true"}


@app.post("/v1/next-alarm/predictions", dependencies=[Depends(require_legacy_service_token)])
def predict(request: NextAlarmRequest) -> dict:
    try:
        return {"current_alarm_type": request.current_alarm_type, "predictions": predict_next_alarm_type(get_matrix(), request.current_alarm_type, request.top_k)}
    except (FileNotFoundError, ValueError) as error:
        raise HTTPException(status_code=422 if isinstance(error, ValueError) else 503, detail=str(error)) from error
