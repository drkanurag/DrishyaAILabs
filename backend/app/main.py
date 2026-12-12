"""Drishya Plant Intelligence FastAPI Application."""

from __future__ import annotations

import time
from collections import defaultdict
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.api.routes import (
    alarms,
    assets,
    auth,
    events,
    feedback,
    incidents,
    investigations,
    predictions,
    reports,
)
from backend.app.config import settings
from backend.core.database import get_conn, init_database

_RATE_BUCKETS: dict[str, list[float]] = defaultdict(list)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_database()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.VERSION,
    description="Industrial alarm intelligence, predictive modeling, Plant Memory Graph, and evidence-backed AI Copilot.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_and_rate_limit_middleware(request: Request, call_next) -> Response:
    # Request size limit
    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > settings.MAX_REQUEST_BYTES:
        return JSONResponse(status_code=413, content={"detail": "Payload exceeds maximum allowed size"})

    # Lightweight per-client sliding-window rate limiter
    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    bucket = _RATE_BUCKETS[client_ip]
    _RATE_BUCKETS[client_ip] = [t for t in bucket if now - t < 60.0]
    if len(_RATE_BUCKETS[client_ip]) >= settings.RATE_LIMIT_PER_MIN:
        return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded"})
    _RATE_BUCKETS[client_ip].append(now)

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.get("/health/live")
def health_live() -> dict[str, str]:
    return {"status": "alive", "service": "drishya-backend", "environment": settings.ENVIRONMENT}


@app.get("/health/ready")
def health_ready() -> dict[str, Any]:
    with get_conn() as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM sites").fetchone()[0]
    return {"status": "ready", "sites_loaded": int(cnt), "environment": settings.ENVIRONMENT}


app.include_router(auth.router)
app.include_router(events.router)
app.include_router(alarms.router)
app.include_router(predictions.router)
app.include_router(assets.router)
app.include_router(incidents.router)
app.include_router(investigations.router)
app.include_router(reports.router)
app.include_router(feedback.router)
