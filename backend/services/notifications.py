"""Transactional notification deduplication, escalation, and durable outbox delivery."""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from backend.core.database import record_audit


def notification_key(site_id: str, category: str, instance_id: str) -> str:
    payload = json.dumps([site_id, category, instance_id], separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def retry_delay(attempt: int) -> timedelta:
    return timedelta(seconds=min(3600, 5 * 2 ** min(max(attempt, 0), 10)))


def external_dispatch_channels() -> list[str]:
    channels: list[str] = []
    if os.getenv("DRISHYA_NOTIFICATION_WEBHOOK_URL", "").strip():
        channels.append("WEBHOOK")
    return channels


def create_notification_idempotent(
    db,
    site_id: str,
    category: str,
    message: str,
    priority: str = "MEDIUM",
    *,
    instance_id: str | None = None,
    dedup_key: str | None = None,
    enqueue_outbox: bool = False,
    channel: str = "IN_APP",
) -> str | None:
    """Insert a notification conflict-safely, escalating HIGH->CRITICAL on the same activation."""
    now_iso = datetime.now(timezone.utc).isoformat()
    notif_id = str(uuid.uuid4())
    key = dedup_key or (
        notification_key(site_id, category, instance_id) if instance_id else None
    )

    if key is not None:
        if priority == "CRITICAL":
            row = db.execute(
                """INSERT INTO notifications
                   (notification_id, site_id, category, priority, message, instance_id, dedup_key, created_at)
                   VALUES (:p0, :p1, :p2, :p3, :p4, :p5, :p6, :p7)
                   ON CONFLICT (site_id, dedup_key) WHERE dedup_key IS NOT NULL
                   DO UPDATE SET priority = 'CRITICAL', message = EXCLUDED.message
                   WHERE notifications.priority != 'CRITICAL'
                   RETURNING notification_id""",
                (
                    notif_id,
                    site_id,
                    category,
                    priority,
                    message,
                    instance_id,
                    key,
                    now_iso,
                ),
            ).fetchone()
        else:
            row = db.execute(
                """INSERT INTO notifications
                   (notification_id, site_id, category, priority, message, instance_id, dedup_key, created_at)
                   VALUES (:p0, :p1, :p2, :p3, :p4, :p5, :p6, :p7)
                   ON CONFLICT (site_id, dedup_key) WHERE dedup_key IS NOT NULL DO NOTHING
                   RETURNING notification_id""",
                (
                    notif_id,
                    site_id,
                    category,
                    priority,
                    message,
                    instance_id,
                    key,
                    now_iso,
                ),
            ).fetchone()
        if not row:
            return None
        created_id = str(row["notification_id"])
    else:
        db.execute(
            """INSERT INTO notifications
               (notification_id, site_id, category, priority, message, instance_id, dedup_key, created_at)
               VALUES (:p0, :p1, :p2, :p3, :p4, :p5, NULL, :p6)""",
            (notif_id, site_id, category, priority, message, instance_id, now_iso),
        )
        created_id = notif_id

    # IN_APP delivery is already complete upon inserting into notifications;
    # only enqueue outbox rows for external dispatch channels.
    if enqueue_outbox and channel != "IN_APP":
        db.execute(
            """INSERT INTO notification_outbox
               (outbox_id, notification_id, site_id, channel, payload, status, attempts, max_attempts, next_attempt_at, created_at)
               VALUES (:p0, :p1, :p2, :p3, :p4, 'PENDING', 0, 5, :p5, :p5)""",
            (
                str(uuid.uuid4()),
                created_id,
                site_id,
                channel,
                json.dumps(
                    {
                        "category": category,
                        "priority": priority,
                        "message": message,
                        "instance_id": instance_id,
                    }
                ),
                now_iso,
            ),
        )
    return created_id


def reconcile_in_app_outbox(db, site_id: str | None = None) -> int:
    """Reconcile any legacy PENDING/PROCESSING IN_APP outbox rows whose notification already exists."""
    now_iso = datetime.now(timezone.utc).isoformat()
    if site_id is not None:
        res = db.execute(
            """UPDATE notification_outbox
               SET status = 'DELIVERED', delivered_at = :p0, lease_owner = NULL, lease_expires_at = NULL
               WHERE site_id = :p1
                 AND channel = 'IN_APP'
                 AND status IN ('PENDING', 'PROCESSING')
                 AND EXISTS (
                     SELECT 1 FROM notifications n
                     WHERE n.notification_id = notification_outbox.notification_id
                 )""",
            (now_iso, site_id),
        )
    else:
        res = db.execute(
            """UPDATE notification_outbox
               SET status = 'DELIVERED', delivered_at = :p0, lease_owner = NULL, lease_expires_at = NULL
               WHERE channel = 'IN_APP'
                 AND status IN ('PENDING', 'PROCESSING')
                 AND EXISTS (
                     SELECT 1 FROM notifications n
                     WHERE n.notification_id = notification_outbox.notification_id
                 )""",
            (now_iso,),
        )
    return int(res.rowcount or 0)


def claim_outbox_batch(
    db,
    worker_id: str,
    limit: int = 20,
    lease_seconds: int = 60,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Claim due PENDING or expired-lease PROCESSING outbox rows atomically."""
    cur_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_iso = cur_now.isoformat()
    lease_iso = (cur_now + timedelta(seconds=lease_seconds)).isoformat()

    candidates = db.execute(
        """SELECT outbox_id FROM notification_outbox
           WHERE (status = 'PENDING' AND next_attempt_at <= :p0)
              OR (status = 'PROCESSING' AND lease_expires_at IS NOT NULL AND lease_expires_at <= :p0)
           ORDER BY next_attempt_at ASC, created_at ASC
           LIMIT :p1""",
        (now_iso, limit),
    ).fetchall()

    claimed: list[dict[str, Any]] = []
    for row in candidates:
        oid = row["outbox_id"]
        updated = db.execute(
            """UPDATE notification_outbox
               SET status = 'PROCESSING', lease_owner = :p0, lease_expires_at = :p1
               WHERE outbox_id = :p2
                 AND ((status = 'PENDING' AND next_attempt_at <= :p3)
                   OR (status = 'PROCESSING' AND lease_expires_at IS NOT NULL AND lease_expires_at <= :p3))
               RETURNING outbox_id, notification_id, site_id, channel, payload, attempts, max_attempts""",
            (worker_id, lease_iso, oid, now_iso),
        ).fetchone()
        if updated:
            claimed.append(dict(updated))
    return claimed


def mark_outbox_delivered(db, outbox_id: str, worker_id: str) -> bool:
    now_iso = datetime.now(timezone.utc).isoformat()
    res = db.execute(
        """UPDATE notification_outbox
           SET status = 'DELIVERED', delivered_at = :p0, lease_owner = NULL, lease_expires_at = NULL
           WHERE outbox_id = :p1 AND status = 'PROCESSING' AND lease_owner = :p2""",
        (now_iso, outbox_id, worker_id),
    )
    return bool(res.rowcount)


def mark_outbox_failed(
    db,
    outbox_id: str,
    worker_id: str,
    error: str,
    now: datetime | None = None,
) -> str:
    cur_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    row = db.execute(
        """SELECT attempts, max_attempts FROM notification_outbox
           WHERE outbox_id = :p0 AND status = 'PROCESSING' AND lease_owner = :p1""",
        (outbox_id, worker_id),
    ).fetchone()
    if not row:
        return "LEASE_LOST"
    attempts = int(row["attempts"]) + 1
    max_attempts = int(row["max_attempts"])
    if attempts >= max_attempts:
        new_status = "DEAD_LETTER"
        next_iso = cur_now.isoformat()
    else:
        new_status = "PENDING"
        next_iso = (cur_now + retry_delay(attempts)).isoformat()

    db.execute(
        """UPDATE notification_outbox
           SET status = :p0, attempts = :p1, next_attempt_at = :p2, last_error = :p3,
               lease_owner = NULL, lease_expires_at = NULL
           WHERE outbox_id = :p4 AND lease_owner = :p5""",
        (new_status, attempts, next_iso, error[:500], outbox_id, worker_id),
    )
    return new_status


def dispatch_outbox_batch(
    db,
    site_id: str,
    worker_id: str,
    sender: Callable[[dict[str, Any]], None] | None = None,
    limit: int = 20,
) -> dict[str, int]:
    """Reconcile IN_APP rows and dispatch external outbox items with ownership checks and delivery audit."""
    reconciled = reconcile_in_app_outbox(db, site_id=site_id)
    claimed = claim_outbox_batch(db, worker_id=worker_id, limit=limit)
    delivered = 0
    retried = 0
    dead_lettered = 0

    for item in claimed:
        if item["channel"] == "IN_APP":
            if mark_outbox_delivered(db, item["outbox_id"], worker_id):
                delivered += 1
            continue
        try:
            if sender is not None:
                sender(item)
            else:
                webhook_url = os.getenv("DRISHYA_NOTIFICATION_WEBHOOK_URL", "").strip()
                if not webhook_url:
                    raise RuntimeError("No external notification dispatcher configured")
                import httpx

                resp = httpx.post(
                    webhook_url, json=json.loads(item["payload"]), timeout=5.0
                )
                resp.raise_for_status()
            if mark_outbox_delivered(db, item["outbox_id"], worker_id):
                delivered += 1
                record_audit(
                    db,
                    actor=worker_id,
                    role_name="system",
                    action="NOTIFICATION_DELIVERED",
                    resource_type="notification_outbox",
                    resource_id=item["outbox_id"],
                    details={
                        "channel": item["channel"],
                        "notification_id": item["notification_id"],
                    },
                    site_id=site_id,
                )
        except Exception as exc:
            status = mark_outbox_failed(db, item["outbox_id"], worker_id, str(exc))
            if status == "DEAD_LETTER":
                dead_lettered += 1
                record_audit(
                    db,
                    actor=worker_id,
                    role_name="system",
                    action="NOTIFICATION_DEAD_LETTER",
                    resource_type="notification_outbox",
                    resource_id=item["outbox_id"],
                    details={"channel": item["channel"], "error": str(exc)[:200]},
                    site_id=site_id,
                )
            elif status == "PENDING":
                retried += 1

    return {
        "reconciled": reconciled,
        "delivered": delivered,
        "retried": retried,
        "dead_lettered": dead_lettered,
    }
