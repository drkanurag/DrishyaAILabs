"""Thin API gateway; services remain independently deployable and stateless."""

from __future__ import annotations

import os

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request

from services.auth import require_legacy_service_token

app = FastAPI(title="Alarm Intelligence Gateway (Deprecated)", version="1.0.0")
SERVICE_URLS = {
    "severity": os.getenv("SEVERITY_SERVICE_URL", "http://severity-service:8000"),
    "alarm-type": os.getenv("ALARM_TYPE_SERVICE_URL", "http://alarm-type-service:8000"),
    "sequence": os.getenv("SEQUENCE_SERVICE_URL", "http://sequence-service:8000"),
}


@app.get("/healthz")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "gateway", "deprecated": "true"}


async def forward(service: str, endpoint: str, request: Request) -> dict:
    try:
        payload = await request.json()
        headers = {}
        token = request.headers.get("X-Service-Token")
        if token:
            headers["X-Service-Token"] = token
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{SERVICE_URLS[service]}{endpoint}", json=payload, headers=headers
            )
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as error:
        raise HTTPException(status_code=error.response.status_code, detail=error.response.json().get("detail", "Service request failed")) from error
    except httpx.HTTPError as error:
        raise HTTPException(status_code=503, detail=f"{service} service is unavailable") from error


@app.post("/v1/severity/predictions", dependencies=[Depends(require_legacy_service_token)])
async def severity(request: Request) -> dict:
    return await forward("severity", "/v1/severity/predictions", request)


@app.post("/v1/alarm-types/predictions", dependencies=[Depends(require_legacy_service_token)])
async def alarm_type(request: Request) -> dict:
    return await forward("alarm-type", "/v1/alarm-types/predictions", request)


@app.post("/v1/next-alarm/predictions", dependencies=[Depends(require_legacy_service_token)])
async def next_alarm(request: Request) -> dict:
    return await forward("sequence", "/v1/next-alarm/predictions", request)
