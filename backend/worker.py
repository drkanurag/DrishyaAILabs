"""Supervised background worker for handover recovery and durable notification outbox dispatch."""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timezone

from backend.api.routes import workspace
from backend.app.config import settings
from backend.core.database import get_conn
from backend.services.notifications import dispatch_outbox_batch

logger = logging.getLogger(__name__)
HEARTBEAT_KEY = "drishya:worker:sweep:v1"
_heartbeat: dict[str, object] | None = None


def _mark_sweep(state: str) -> None:
    global _heartbeat
    _heartbeat = {"timestamp": int(time.time()), "state": state}
    if settings.REDIS_URL:
        try:
            from redis import Redis

            with Redis.from_url(
                settings.REDIS_URL, socket_timeout=2, socket_connect_timeout=2
            ) as client:
                client.set(HEARTBEAT_KEY, json.dumps(_heartbeat), ex=3600)
        except Exception:
            logger.warning("worker_heartbeat_write_unavailable")


def heartbeat_status() -> dict[str, object]:
    if _heartbeat is None:
        return {"state": "unknown", "last_progress_utc": None}
    ts = int(_heartbeat["timestamp"])  # type: ignore[arg-type]
    return {
        "state": "stale_progress" if time.time() - ts > 90 else _heartbeat["state"],
        "last_progress_utc": datetime.fromtimestamp(ts, timezone.utc).isoformat(),
    }


def assigned_sites() -> list[str]:
    configured = os.getenv("DRISHYA_WORKER_SITES", "").strip()
    if configured:
        return [s.strip() for s in configured.split(",") if s.strip()]
    with get_conn() as db:
        return [
            r["site_id"]
            for r in db.execute("SELECT site_id FROM sites ORDER BY site_id").fetchall()
        ]


def sweep_reports() -> None:
    for site_id in assigned_sites():
        workspace.recover_reports(site_id=site_id)


def sweep_notifications(worker_id: str | None = None) -> None:
    wid = worker_id or f"worker-{os.getpid()}"
    for site_id in assigned_sites():
        dispatch_outbox_batch(site_id=site_id, worker_id=wid)


def run_sweep() -> None:
    _mark_sweep("running")
    failed = False
    for name, fn in (
        ("reports", sweep_reports),
        ("notifications", sweep_notifications),
    ):
        try:
            fn()
        except Exception:
            failed = True
            logger.error(json.dumps({"event": "worker_sweep_failed", "job": name}))
    _mark_sweep("degraded" if failed else "healthy")
