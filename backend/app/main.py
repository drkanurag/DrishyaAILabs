"""Drishya Plant Intelligence FastAPI Application."""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections import defaultdict
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from backend.api.routes import (
    alarms,
    assets,
    auth,
    events,
    feedback,
    incidents,
    investigations,
    notifications,
    predictions,
    reports,
    sites,
)
from backend.app.config import settings
from backend.core.database import get_db, init_database, session_scope
from backend.core.models import AlarmEvent, Site
from backend.core.security import (
    CSRF_COOKIE_NAME,
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    verify_csrf_token,
)
from backend.services.ingestion import subscriber_count
from backend.services.prediction_service import get_model_registry

logger = logging.getLogger("drishya.api")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
logger.setLevel(logging.INFO)

_RATE_BUCKETS: dict[str, list[float]] = defaultdict(list)
_METRICS: dict[str, Any] = {
    "requests_total": 0,
    "errors_total": 0,
    "latency_ms_sum": 0.0,
}

_CSRF_EXEMPT_PATHS = {
    "/api/v1/auth/login",
    "/api/v1/auth/password-reset/request",
    "/api/v1/auth/password-reset/confirm",
}


def _check_rate_limit(client_ip: str, limit: int) -> bool:
    if settings.REDIS_URL:
        try:
            import redis

            r = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=1.0)
            key = f"drishya:ratelimit:{client_ip}:{int(time.time() // 60)}"
            count = r.incr(key)
            if count == 1:
                r.expire(key, 65)
            return int(count) <= limit
        except Exception:
            pass

    now = time.time()
    bucket = _RATE_BUCKETS[client_ip]
    _RATE_BUCKETS[client_ip] = [t for t in bucket if now - t < 60.0]
    if len(_RATE_BUCKETS[client_ip]) >= limit:
        return False
    _RATE_BUCKETS[client_ip].append(now)
    return True


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_database()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.VERSION,
    description="Industrial alarm intelligence, predictive modeling, Digital Twin, and evidence-backed AI Copilot.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-CSRF-Token", "X-Request-ID", "X-Drishya-Role"],
)


@app.middleware("http")
async def security_observability_middleware(request: Request, call_next) -> Response:
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    start = time.perf_counter()

    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > settings.MAX_REQUEST_BYTES:
        return JSONResponse(status_code=413, content={"detail": "Payload exceeds maximum allowed size"})

    client_ip = request.client.host if request.client else "unknown"
    limit = settings.INGEST_RATE_LIMIT_PER_MIN if request.url.path == "/api/v1/events" and request.method == "POST" else settings.RATE_LIMIT_PER_MIN
    if not _check_rate_limit(client_ip, limit):
        return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded"})

    # Enforce double-submit CSRF when cookie-authenticated requests perform state changes
    if (
        request.method in {"POST", "PUT", "PATCH", "DELETE"}
        and request.url.path not in _CSRF_EXEMPT_PATHS
        and SESSION_COOKIE_NAME in request.cookies
        and not request.headers.get("authorization", "").lower().startswith("bearer ")
    ):
        cookie_csrf = request.cookies.get(CSRF_COOKIE_NAME)
        header_csrf = request.headers.get(CSRF_HEADER_NAME)
        if not verify_csrf_token(cookie_csrf, header_csrf):
            return JSONResponse(status_code=403, content={"detail": "CSRF validation failed"})

    response = await call_next(request)
    elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
    _METRICS["requests_total"] += 1
    _METRICS["latency_ms_sum"] += elapsed_ms
    if response.status_code >= 500:
        _METRICS["errors_total"] += 1

    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

    logger.info(
        json.dumps(
            {
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "latency_ms": elapsed_ms,
            }
        )
    )
    return response


@app.get("/health/live")
def health_live() -> dict[str, str]:
    return {"status": "alive", "service": "drishya-backend", "environment": settings.ENVIRONMENT}


@app.get("/health/ready")
def health_ready(db: Session = Depends(get_db)) -> dict[str, Any]:
    db.execute(text("SELECT 1"))
    sites_cnt = int(db.execute(select(func.count()).select_from(Site)).scalar() or 0)
    redis_status = "NOT_CONFIGURED"
    if settings.REDIS_URL:
        try:
            import redis

            r = redis.Redis.from_url(settings.REDIS_URL, socket_timeout=1.0)
            redis_status = "CONNECTED" if r.ping() else "UNAVAILABLE"
        except Exception:
            redis_status = "UNAVAILABLE"
    return {
        "status": "ready",
        "database": "connected",
        "redis": redis_status,
        "sites_loaded": sites_cnt,
        "environment": settings.ENVIRONMENT,
    }


@app.get("/metrics")
def system_metrics() -> dict[str, Any]:
    with session_scope() as db:
        total_events = int(db.execute(select(func.count()).select_from(AlarmEvent)).scalar() or 0)
        latest_ts = db.execute(select(func.max(AlarmEvent.occurred_at))).scalar()
    req_total = max(_METRICS["requests_total"], 1)
    registry = get_model_registry()
    return {
        "requests_total": _METRICS["requests_total"],
        "errors_total": _METRICS["errors_total"],
        "error_rate": round(_METRICS["errors_total"] / req_total, 4),
        "avg_latency_ms": round(_METRICS["latency_ms_sum"] / req_total, 2),
        "events_stored": total_events,
        "latest_event_at": latest_ts.isoformat() if hasattr(latest_ts, "isoformat") else latest_ts,
        "sse_subscribers": subscriber_count(),
        "registered_models": len(registry.get("models", [])),
    }


app.include_router(auth.router)
app.include_router(sites.router)
app.include_router(events.router)
app.include_router(alarms.router)
app.include_router(predictions.router)
app.include_router(assets.router)
app.include_router(incidents.router)
app.include_router(investigations.router)
app.include_router(reports.router)
app.include_router(feedback.router)
app.include_router(notifications.router)
