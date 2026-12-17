"""Independent durable job worker; web-only installations may share the sweep."""

import json
import logging
import time

from backend.api.routes import workspace
from backend.app.config import settings
from backend.core.database import get_conn, init_database
from backend.services import dataset_jobs
from backend.services.notifications import deliver_inbox_batch

logger = logging.getLogger(__name__)

HEARTBEAT_KEY = "drishya:worker:sweep:v1"
_heartbeat = None


def _mark_sweep(state):
    global _heartbeat
    _heartbeat = {"timestamp": int(time.time()), "state": state}
    if settings.REDIS_URL:
        from redis import Redis, RedisError

        try:
            with Redis.from_url(
                settings.REDIS_URL, socket_timeout=2, socket_connect_timeout=2
            ) as client:
                client.set(HEARTBEAT_KEY, json.dumps(_heartbeat), ex=3600)
        except RedisError:
            logger.warning("worker_heartbeat_write_unavailable")


def heartbeat_status(record=None, *, shared=False):
    stamp = record if shared else _heartbeat
    if stamp is None:
        return {
            "state": "unknown",
            "source": "redis" if shared else "process",
            "last_progress_utc": None,
        }
    from datetime import UTC, datetime

    return {
        "state": (
            "stale_progress"
            if time.time() - stamp["timestamp"] > 90
            else stamp["state"]
        ),
        "source": "redis" if shared else "process",
        "last_progress_utc": datetime.fromtimestamp(
            stamp["timestamp"], UTC
        ).isoformat(),
    }


def sweep_notifications():
    with get_conn(site_directory=True) as db:
        sites = db.execute("SELECT site_id FROM sites ORDER BY site_id").fetchall()
    failed = False
    for row in sites:
        try:
            deliver_inbox_batch(row["site_id"])
        except Exception:
            failed = True
            logger.error("notification_site_recovery_unavailable")
    if failed:
        raise RuntimeError("Notification recovery incomplete")


def run_sweep():
    _mark_sweep("running")
    failed = False
    for name, sweep in (
        ("reports", workspace.recover_reports),
        ("datasets", dataset_jobs.sweep),
        ("notifications", sweep_notifications),
    ):
        try:
            sweep()
        except Exception:
            failed = True
            logger.error("%s_sweep_unavailable", name)
    _mark_sweep("degraded" if failed else "completed")


def main():
    logging.basicConfig(level=logging.INFO)
    init_database()
    while True:
        run_sweep()
        time.sleep(10)


if __name__ == "__main__":
    main()
