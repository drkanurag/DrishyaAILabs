import asyncio
import json
import logging
import time
import uuid
from collections import Counter
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend.api.routes import (
    alarms,
    assets,
    auth,
    datasets,
    events,
    feedback,
    historical,
    incidents,
    investigations,
    predictions,
    reports,
    workspace,
)
from backend.app.config import settings
from backend.core.database import current_site, get_conn, init_database, database_engine
from backend.core.security import permission, resolve_actor, validate_csrf

stats = Counter()
buckets = Counter()
logger = logging.getLogger("uvicorn.error")
redis = None
UPLOAD_PATH = "/api/v1/datasets/imports"


def _is_dataset_upload(request: Request) -> bool:
    """A workbook is sent as a raw body, not as multipart form data."""
    return (
        request.url.path == UPLOAD_PATH
        and request.method == "POST"
        and request.headers.get("content-type", "").split(";")[0].strip()
        == "application/octet-stream"
    )


async def _spool_upload(request: Request) -> str:
    """Stream an upload to a private temporary file with its own size limit."""
    import tempfile
    from pathlib import Path

    handle = tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx")
    size = 0
    try:
        async for chunk in request.stream():
            size += len(chunk)
            if size > settings.MAX_UPLOAD_BYTES:
                raise HTTPException(413, "Payload too large")
            handle.write(chunk)
    except Exception:
        handle.close()
        Path(handle.name).unlink(missing_ok=True)
        raise
    handle.close()
    return handle.name


@asynccontextmanager
async def lifespan(app):
    global redis
    await run_in_threadpool(init_database)
    if settings.REDIS_URL:
        from redis.asyncio import Redis

        redis = Redis.from_url(settings.REDIS_URL, socket_timeout=2)
        await redis.ping()

    async def sweep():
        from backend import worker

        while True:
            await asyncio.sleep(10)
            try:
                await run_in_threadpool(worker.run_sweep)
            except Exception:
                logger.error(json.dumps({"event": "worker_sweep_unavailable"}))

    task = asyncio.create_task(sweep())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        if redis:
            await redis.aclose()
        redis = None
        await run_in_threadpool(database_engine(settings.DATABASE_URL).dispose)


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.VERSION,
    lifespan=lifespan,
    docs_url=None if settings.production else "/docs",
    redoc_url=None,
    openapi_url=None if settings.production else "/openapi.json",
)
public = {
    "/health/live",
    "/health/ready",
    "/api/v1/auth/login",
    "/api/v1/auth/csrf",
    "/docs",
    "/openapi.json",
}


async def limit(key):
    minute = int(time.time() / 60)
    if redis:
        try:
            async with redis.pipeline() as pipe:
                name = f"drishya:{minute}:{key}"
                count, _ = await pipe.incr(name).expire(name, 90).execute()
        except Exception:
            logger.error(json.dumps({"event": "redis_rate_limit_unavailable"}))
            for k in list(buckets):
                if k[0] != minute:
                    del buckets[k]
            buckets[minute, key] += 1
            count = buckets[minute, key]
            if count > max(10, settings.RATE_LIMIT_PER_MIN // 2):
                raise HTTPException(429, "Rate limit exceeded (local fallback)")
            return
    else:
        for k in list(buckets):
            if k[0] != minute:
                del buckets[k]
        buckets[minute, key] += 1
        count = buckets[minute, key]
    if count > settings.RATE_LIMIT_PER_MIN:
        raise HTTPException(429, "Rate limit exceeded")


async def _read_bounded_body(request: Request) -> bytes:
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > settings.MAX_REQUEST_BYTES:
                raise HTTPException(413, "Payload too large")
        except ValueError:
            raise HTTPException(400, "Invalid Content-Length header")
    size = 0
    chunks = []
    async for chunk in request.stream():
        size += len(chunk)
        if size > settings.MAX_REQUEST_BYTES:
            raise HTTPException(413, "Payload too large")
        chunks.append(chunk)
    body_bytes = b"".join(chunks)
    request._body = body_bytes
    return body_bytes


async def authorize(request):
    path = request.url.path
    if path in {"/health/live", "/health/ready"}:
        return
    origin = request.headers.get("origin")
    if origin and origin not in settings.CORS_ORIGINS:
        raise HTTPException(403, "Untrusted origin")
    if path in public:
        await limit(request.client.host if request.client else "local")
    write = request.method not in ("GET", "HEAD", "OPTIONS")
    token = request.cookies.get("drishya_session", "")
    if path not in public and not token:
        raise HTTPException(401, "Authentication required")
    if write:
        validate_csrf(request)
    if path in public:
        if write:
            await _read_bounded_body(request)
        return
    sites = request.query_params.getlist("site_id")
    if write and not _is_dataset_upload(request):
        raw_body = await _read_bounded_body(request)
        if request.headers.get("content-type", "").split(";")[0].strip() != "text/csv":
            try:
                body = json.loads(raw_body) if raw_body else {}
            except (ValueError, UnicodeError):
                if path == "/api/v1/events":
                    body = {}
                else:
                    raise HTTPException(400, "Invalid JSON")
            if isinstance(body, dict) and "site_id" in body:
                sites.append(body["site_id"])
    if sites and any(not isinstance(x, str) or x != sites[0] for x in sites):
        raise HTTPException(403, "Inconsistent site")
    actor = await run_in_threadpool(resolve_actor, token, sites[0] if sites else None)
    await limit("actor:" + actor["user_id"])
    request.state.actor = actor
    request.state._site_ctx_token = current_site.set(actor["site_id"])
    if write and path.startswith("/api/v1/events"):
        await limit("source:" + actor["user_id"] + ":" + actor["site_id"])


@app.middleware("http")
async def middleware(request: Request, call_next):
    started = time.perf_counter()
    rid = uuid.uuid4().hex
    try:
        await authorize(request)
        if _is_dataset_upload(request):
            request.state.upload_path = await _spool_upload(request)
            request._body = b""
        response = await call_next(request)
    except HTTPException as e:
        response = JSONResponse(
            status_code=e.status_code, content={"detail": e.detail, "request_id": rid}
        )
    except Exception:
        logger.exception(
            json.dumps(
                {
                    "event": "unhandled_request_error",
                    "request_id": rid,
                    "path": request.url.path,
                }
            )
        )
        response = JSONResponse(
            status_code=503,
            content={"detail": "Service temporarily unavailable", "request_id": rid},
        )
    finally:
        ctx_tok = getattr(request.state, "_site_ctx_token", None)
        if ctx_tok is not None:
            current_site.reset(ctx_tok)
        upload_path = getattr(request.state, "upload_path", None)
        if upload_path:
            from pathlib import Path

            Path(upload_path).unlink(missing_ok=True)
    elapsed = round((time.perf_counter() - started) * 1000, 2)
    if request.url.path.startswith("/api/v1/predictions/"):
        stats["prediction_ms_total"] += elapsed
        stats["prediction_requests"] += 1
    stats["requests"] += 1
    stats["latency_ms_total"] += elapsed
    stats["errors"] += int(response.status_code >= 400)
    logger.info(
        json.dumps(
            dict(
                request_id=rid,
                status=response.status_code,
                ms=elapsed,
                method=request.method,
            )
        )
    )
    response.headers.update(
        {
            "X-Request-ID": rid,
            "X-Correlation-ID": rid,
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Cache-Control": "no-store, no-transform"
            if response.headers.get("content-type", "").startswith("text/event-stream")
            else "no-store",
        }
    )
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    allow_headers=[
        "Content-Type",
        "X-CSRF-Token",
        "Last-Event-ID",
        "Idempotency-Key",
    ],
)


@app.get("/health/live")
def live():
    return {"status": "alive"}


def db_check():
    with get_conn() as db:
        db.execute("SELECT site_id FROM sites LIMIT 1").fetchone()


@app.get("/health/ready")
async def ready():
    try:
        await run_in_threadpool(db_check)
        if redis:
            await redis.ping()
    except Exception:
        raise HTTPException(503, "Dependency unavailable")
    return {
        "status": "ready",
        "database": "connected",
        "redis": "connected" if redis else "disabled",
    }


@app.get("/metrics")
@app.get("/api/v1/system")
async def metrics(actor=Depends(permission("audit"))):
    def site_activity():
        from datetime import datetime, timedelta, timezone

        with get_conn() as db:
            recent = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
            counts = db.execute(
                "SELECT MAX(occurred_at) AS latest_event_utc, SUM(CASE WHEN received_at>=:p0 THEN 1 ELSE 0 END) AS last_minute FROM alarm_events WHERE site_id=:p1",
                (recent, actor["site_id"]),
            ).fetchone()
            jobs = {
                r["status"]: r["n"]
                for r in db.execute(
                    "SELECT status,COUNT(*) AS n FROM refresh_jobs WHERE site_id=:p0 GROUP BY status",
                    (actor["site_id"],),
                )
            }
        return {
            "events_last_minute": int(counts["last_minute"] or 0),
            "latest_event_utc": counts["latest_event_utc"],
            "report_jobs": jobs,
        }

    return {
        **await ready(),
        **await run_in_threadpool(site_activity),
        "mean_response_ms": round(
            stats["latency_ms_total"] / max(stats["requests"], 1), 2
        ),
        "error_percent": round(100 * stats["errors"] / max(stats["requests"], 1), 2),
        **stats,
        "sse_subscribers": events.subscribers,
        "environment": settings.ENVIRONMENT,
        "scope": "worker",
        "mean_prediction_ms": round(
            stats["prediction_ms_total"] / stats["prediction_requests"], 2
        )
        if stats["prediction_requests"]
        else None,
        "cadence_rule": "observed-cadence-v1",
    }


for module in (
    auth,
    events,
    alarms,
    predictions,
    assets,
    incidents,
    investigations,
    reports,
    feedback,
    workspace,
    historical,
    datasets,
):
    app.include_router(module.router)
