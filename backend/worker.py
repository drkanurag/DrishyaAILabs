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
from backend.services.dataset_jobs import process_next

logger = logging.getLogger(__name__)
HEARTBEAT_KEY = "drishya:worker:sweep:v1"
_heartbeat: dict[str, object] | None = None
_last_successful_sweep_ts: int | None = None
_lease_losses_total: int = 0


def _mark_sweep(state: str, *, stats: dict[str, object] | None = None) -> None:
    global _heartbeat, _last_successful_sweep_ts
    now_ts = int(time.time())
    if state == "healthy":
        _last_successful_sweep_ts = now_ts
    _heartbeat = {
        "timestamp": now_ts,
        "state": state,
        "last_successful_sweep_utc": (
            datetime.fromtimestamp(_last_successful_sweep_ts, timezone.utc).isoformat()
            if _last_successful_sweep_ts is not None
            else None
        ),
        **(stats or {}),
    }
    if settings.REDIS_URL:
        try:
            from redis import Redis

            with Redis.from_url(
                settings.REDIS_URL, socket_timeout=2, socket_connect_timeout=2
            ) as client:
                client.set(HEARTBEAT_KEY, json.dumps(_heartbeat), ex=3600)
        except Exception:
            logger.warning("worker_heartbeat_write_unavailable")


def _read_redis_heartbeat() -> dict[str, object] | None:
    if not settings.REDIS_URL:
        return None
    try:
        from redis import Redis

        with Redis.from_url(
            settings.REDIS_URL, socket_timeout=2, socket_connect_timeout=2
        ) as client:
            raw = client.get(HEARTBEAT_KEY)
            if raw:
                data = json.loads(raw)
                if isinstance(data, dict) and "timestamp" in data:
                    return data
    except Exception:
        logger.warning("worker_heartbeat_read_unavailable")
    return None


def _collect_queue_stats() -> dict[str, object]:
    oldest_pending: str | None = None
    dead_letters = 0
    queue_depth = 0
    readable_sites = 0
    sites = assigned_sites()
    for site_id in sites:
        try:
            with get_conn(site_id=site_id) as db:
                row = db.execute(
                    """SELECT MIN(CASE WHEN status='PENDING' THEN next_attempt_at END) AS oldest,
                              SUM(CASE WHEN status='PENDING' THEN 1 ELSE 0 END) AS pending_count,
                              SUM(CASE WHEN status='DEAD_LETTER' THEN 1 ELSE 0 END) AS dl
                       FROM notification_outbox
                       WHERE site_id = :p0 AND status IN ('PENDING', 'DEAD_LETTER')""",
                    (site_id,),
                ).fetchone()
                readable_sites += 1
                if row:
                    queue_depth += int(row["pending_count"] or 0)
                    dead_letters += int(row["dl"] or 0)
                    if row["oldest"] is not None:
                        val = (
                            row["oldest"].isoformat()
                            if isinstance(row["oldest"], datetime)
                            else str(row["oldest"])
                        )
                        if oldest_pending is None or val < oldest_pending:
                            oldest_pending = val
        except Exception:
            continue
    stats_available = readable_sites > 0 or len(sites) == 0
    oldest_due_age_seconds: int | None = None
    if oldest_pending is not None:
        try:
            parsed = datetime.fromisoformat(oldest_pending.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            oldest_due_age_seconds = max(
                0, int((datetime.now(timezone.utc) - parsed).total_seconds())
            )
        except ValueError:
            oldest_due_age_seconds = None
    return {
        "stats_available": stats_available,
        "queue_depth": queue_depth if stats_available else None,
        "oldest_pending_work_utc": oldest_pending if stats_available else None,
        "oldest_due_age_seconds": oldest_due_age_seconds if stats_available else None,
        "dead_letters": dead_letters if stats_available else None,
        "lease_losses": _lease_losses_total,
    }


def heartbeat_status() -> dict[str, object]:
    remote = _read_redis_heartbeat()
    hb = _heartbeat
    if remote is not None and (
        hb is None or int(remote.get("timestamp", 0)) >= int(hb.get("timestamp", 0))
    ):
        hb = remote
    if hb is None:
        return {
            "state": "unknown",
            "last_progress_utc": None,
            "last_successful_sweep_utc": None,
            "stats_available": False,
            "queue_depth": None,
            "oldest_pending_work_utc": None,
            "oldest_due_age_seconds": None,
            "dead_letters": None,
            "lease_losses": _lease_losses_total,
        }
    ts = int(hb["timestamp"])  # type: ignore[arg-type]
    return {
        "state": "stale_progress" if time.time() - ts > 90 else hb["state"],
        "last_progress_utc": datetime.fromtimestamp(ts, timezone.utc).isoformat(),
        "last_successful_sweep_utc": hb.get("last_successful_sweep_utc"),
        "stats_available": hb.get("stats_available", True),
        "queue_depth": hb.get("queue_depth"),
        "oldest_pending_work_utc": hb.get("oldest_pending_work_utc"),
        "oldest_due_age_seconds": hb.get("oldest_due_age_seconds"),
        "dead_letters": hb.get("dead_letters", 0),
        "lease_losses": max(_lease_losses_total, int(hb.get("lease_losses", 0) or 0)),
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


def sweep_reports() -> dict[str, int]:
    failed_sites = 0
    for site_id in assigned_sites():
        try:
            workspace.recover_reports(site_id=site_id)
        except Exception:
            failed_sites += 1
            logger.error(
                json.dumps(
                    {
                        "event": "worker_site_job_failed",
                        "job": "reports",
                        "site_id": site_id,
                    }
                )
            )
    if failed_sites:
        raise RuntimeError(f"reports failed on {failed_sites} site(s)")
    return {"failed_sites": 0}


def sweep_notifications(worker_id: str | None = None) -> dict[str, int]:
    global _lease_losses_total
    wid = worker_id or f"worker-{os.getpid()}"
    failed_sites = 0
    for site_id in assigned_sites():
        try:
            res = dispatch_outbox_batch(site_id=site_id, worker_id=wid)
            _lease_losses_total += int(res.get("lease_losses", 0))
        except Exception:
            failed_sites += 1
            logger.error(
                json.dumps(
                    {
                        "event": "worker_site_job_failed",
                        "job": "notifications",
                        "site_id": site_id,
                    }
                )
            )
    if failed_sites:
        raise RuntimeError(f"notifications failed on {failed_sites} site(s)")
    return {"failed_sites": 0}


def sweep_dataset_imports(worker_id: str | None = None) -> dict[str, int]:
    wid = worker_id or f"worker-{os.getpid()}"
    failed_sites = 0
    processed = 0
    for site_id in assigned_sites():
        try:
            processed += int(process_next(site_id, wid))
        except Exception:
            failed_sites += 1
            logger.error(
                json.dumps(
                    {
                        "event": "worker_site_job_failed",
                        "job": "dataset_imports",
                        "site_id": site_id,
                    }
                )
            )
    if failed_sites:
        raise RuntimeError(f"dataset imports failed on {failed_sites} site(s)")
    return {"failed_sites": 0, "jobs_processed": processed}


def run_sweep() -> None:
    _mark_sweep("running")
    failed = False
    for name, fn in (
        ("reports", sweep_reports),
        ("notifications", sweep_notifications),
        ("dataset_imports", sweep_dataset_imports),
    ):
        try:
            fn()
        except Exception:
            failed = True
            logger.error(json.dumps({"event": "worker_sweep_failed", "job": name}))
    _mark_sweep("degraded" if failed else "healthy", stats=_collect_queue_stats())
