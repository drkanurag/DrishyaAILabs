"""Transactional notification deduplication, escalation, and durable outbox delivery."""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from urllib.parse import urlparse

from backend.core.database import get_conn, record_audit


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
    site_id: str | None = None,
) -> list[dict[str, Any]]:
    """Claim due PENDING or expired-lease PROCESSING outbox rows atomically."""
    cur_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_iso = cur_now.isoformat()
    lease_iso = (cur_now + timedelta(seconds=lease_seconds)).isoformat()

    if site_id is not None:
        candidates = db.execute(
            """SELECT outbox_id FROM notification_outbox
               WHERE site_id = :p2
                 AND ((status = 'PENDING' AND next_attempt_at <= :p0)
                   OR (status = 'PROCESSING' AND lease_expires_at IS NOT NULL AND lease_expires_at <= :p0))
               ORDER BY next_attempt_at ASC, created_at ASC
               LIMIT :p1""",
            (now_iso, limit, site_id),
        ).fetchall()
    else:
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
        claim_token = f"{worker_id}:{uuid.uuid4()}"
        if site_id is not None:
            updated = db.execute(
                """UPDATE notification_outbox
                   SET status = 'PROCESSING', lease_owner = :p0, lease_expires_at = :p1
                   WHERE outbox_id = :p2 AND site_id = :p4
                     AND ((status = 'PENDING' AND next_attempt_at <= :p3)
                       OR (status = 'PROCESSING' AND lease_expires_at IS NOT NULL AND lease_expires_at <= :p3))
                   RETURNING outbox_id, notification_id, site_id, channel, payload, attempts, max_attempts, lease_owner""",
                (claim_token, lease_iso, oid, now_iso, site_id),
            ).fetchone()
        else:
            updated = db.execute(
                """UPDATE notification_outbox
                   SET status = 'PROCESSING', lease_owner = :p0, lease_expires_at = :p1
                   WHERE outbox_id = :p2
                     AND ((status = 'PENDING' AND next_attempt_at <= :p3)
                       OR (status = 'PROCESSING' AND lease_expires_at IS NOT NULL AND lease_expires_at <= :p3))
                   RETURNING outbox_id, notification_id, site_id, channel, payload, attempts, max_attempts, lease_owner""",
                (claim_token, lease_iso, oid, now_iso),
            ).fetchone()
        if updated:
            item = dict(updated)
            item["claim_token"] = item["lease_owner"]
            item["delivery_id"] = item["outbox_id"]
            claimed.append(item)
    return claimed


def mark_outbox_delivered(
    db,
    outbox_id: str,
    claim_token: str,
    site_id: str | None = None,
    now: datetime | None = None,
) -> bool:
    cur_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_iso = cur_now.isoformat()
    if site_id is not None:
        res = db.execute(
            """UPDATE notification_outbox
               SET status = 'DELIVERED', delivered_at = :p0, lease_owner = NULL, lease_expires_at = NULL
               WHERE outbox_id = :p1 AND site_id = :p3
                 AND status = 'PROCESSING' AND lease_owner = :p2
                 AND lease_expires_at IS NOT NULL AND lease_expires_at > :p0""",
            (now_iso, outbox_id, claim_token, site_id),
        )
    else:
        res = db.execute(
            """UPDATE notification_outbox
               SET status = 'DELIVERED', delivered_at = :p0, lease_owner = NULL, lease_expires_at = NULL
               WHERE outbox_id = :p1
                 AND status = 'PROCESSING' AND lease_owner = :p2
                 AND lease_expires_at IS NOT NULL AND lease_expires_at > :p0""",
            (now_iso, outbox_id, claim_token),
        )
    return bool(res.rowcount and res.rowcount > 0)


def mark_outbox_failed(
    db,
    outbox_id: str,
    claim_token: str,
    error: str,
    now: datetime | None = None,
    site_id: str | None = None,
) -> str:
    cur_now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_iso = cur_now.isoformat()
    if site_id is not None:
        row = db.execute(
            """SELECT attempts, max_attempts FROM notification_outbox
               WHERE outbox_id = :p0 AND site_id = :p3
                 AND status = 'PROCESSING' AND lease_owner = :p1
                 AND lease_expires_at IS NOT NULL AND lease_expires_at > :p2""",
            (outbox_id, claim_token, now_iso, site_id),
        ).fetchone()
    else:
        row = db.execute(
            """SELECT attempts, max_attempts FROM notification_outbox
               WHERE outbox_id = :p0
                 AND status = 'PROCESSING' AND lease_owner = :p1
                 AND lease_expires_at IS NOT NULL AND lease_expires_at > :p2""",
            (outbox_id, claim_token, now_iso),
        ).fetchone()
    if not row:
        return "LEASE_LOST"
    attempts = int(row["attempts"]) + 1
    max_attempts = int(row["max_attempts"])
    if attempts >= max_attempts:
        new_status = "DEAD_LETTER"
        next_iso = now_iso
    else:
        new_status = "PENDING"
        next_iso = (cur_now + retry_delay(attempts)).isoformat()

    if site_id is not None:
        res = db.execute(
            """UPDATE notification_outbox
               SET status = :p0, attempts = :p1, next_attempt_at = :p2, last_error = :p3,
                   lease_owner = NULL, lease_expires_at = NULL
               WHERE outbox_id = :p4 AND site_id = :p7
                 AND status = 'PROCESSING' AND lease_owner = :p5
                 AND lease_expires_at IS NOT NULL AND lease_expires_at > :p6""",
            (
                new_status,
                attempts,
                next_iso,
                error[:500],
                outbox_id,
                claim_token,
                now_iso,
                site_id,
            ),
        )
    else:
        res = db.execute(
            """UPDATE notification_outbox
               SET status = :p0, attempts = :p1, next_attempt_at = :p2, last_error = :p3,
                   lease_owner = NULL, lease_expires_at = NULL
               WHERE outbox_id = :p4
                 AND status = 'PROCESSING' AND lease_owner = :p5
                 AND lease_expires_at IS NOT NULL AND lease_expires_at > :p6""",
            (
                new_status,
                attempts,
                next_iso,
                error[:500],
                outbox_id,
                claim_token,
                now_iso,
            ),
        )
    if not res.rowcount:
        return "LEASE_LOST"
    return new_status


def _redact_error(raw: str) -> str:
    text = str(raw or "")
    text = re.sub(r"https?://[^/\s:@]+:[^/\s@]+@", "https://[REDACTED]@", text)
    text = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+", r"\1[REDACTED]", text)
    text = re.sub(r"(?i)(token|secret|password|key)=([^\s&]+)", r"\1=[REDACTED]", text)
    return text[:500]


def validate_webhook_url(url: str) -> str:
    import ipaddress
    import socket

    from backend.app.config import settings

    cleaned = (url or "").strip()
    if not cleaned:
        raise RuntimeError("No external notification dispatcher configured")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Invalid notification webhook URL")
    if parsed.username or parsed.password:
        raise ValueError("Webhook URL must not embed credentials")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    allowlist_raw = os.getenv("DRISHYA_NOTIFICATION_WEBHOOK_ALLOWLIST", "")
    allowlist = {
        h.strip().lower().rstrip(".") for h in allowlist_raw.split(",") if h.strip()
    }
    if allowlist and host not in allowlist:
        raise ValueError(
            "Webhook host is not in DRISHYA_NOTIFICATION_WEBHOOK_ALLOWLIST"
        )
    if settings.ENVIRONMENT == "PRODUCTION":
        if parsed.scheme != "https":
            raise ValueError("Production notification webhooks must use HTTPS")
        if host not in allowlist:
            if (
                host == "localhost"
                or host.endswith(".localhost")
                or host.endswith(".local")
            ):
                raise ValueError("Production webhook must not target loopback host")
            try:
                candidate_ips = [ipaddress.ip_address(host)]
            except ValueError:
                try:
                    resolved = socket.getaddrinfo(
                        host, parsed.port or 443, type=socket.SOCK_STREAM
                    )
                    candidate_ips = [
                        ipaddress.ip_address(info[4][0]) for info in resolved
                    ]
                except OSError:
                    candidate_ips = []
            for ip in candidate_ips:
                if (
                    ip.is_private
                    or ip.is_loopback
                    or ip.is_link_local
                    or ip.is_reserved
                    or ip.is_multicast
                    or ip.is_unspecified
                ):
                    raise ValueError(
                        "Production webhook must not target private or loopback addresses"
                    )
    return cleaned


def _bound_claim_limit(limit: int, lease_seconds: int) -> int:
    # Reserve ~5s per external HTTP attempt so claimed batches finish within lease_seconds.
    max_for_lease = max(1, int(lease_seconds) // 5)
    return max(1, min(int(limit), max_for_lease))


def _send_external_item(
    item: dict[str, Any], sender: Callable[[dict[str, Any]], None] | None
) -> None:
    delivery_id = item.get("delivery_id") or item["outbox_id"]
    if sender is not None:
        sender(item)
        return
    webhook_url = validate_webhook_url(
        os.getenv("DRISHYA_NOTIFICATION_WEBHOOK_URL", "")
    )
    import httpx

    payload = json.loads(item["payload"])
    payload["delivery_id"] = delivery_id
    resp = httpx.post(
        webhook_url,
        json=payload,
        headers={"Idempotency-Key": delivery_id, "X-Delivery-Id": delivery_id},
        timeout=5.0,
        follow_redirects=False,
    )
    resp.raise_for_status()


def _finalize_outbox_item(
    fin_db,
    item: dict[str, Any],
    site_id: str,
    worker_id: str,
    err: Exception | None,
) -> tuple[int, int, int, int]:
    claim_token = item.get("claim_token") or worker_id
    if item["channel"] == "IN_APP":
        if mark_outbox_delivered(
            fin_db, item["outbox_id"], claim_token, site_id=site_id
        ):
            return 1, 0, 0, 0
        return 0, 0, 0, 1
    if err is None:
        if mark_outbox_delivered(
            fin_db, item["outbox_id"], claim_token, site_id=site_id
        ):
            record_audit(
                fin_db,
                actor=worker_id,
                role_name="system",
                action="NOTIFICATION_DELIVERED",
                resource_type="notification_outbox",
                resource_id=item["outbox_id"],
                details={
                    "channel": item["channel"],
                    "notification_id": item["notification_id"],
                    "delivery_id": item.get("delivery_id") or item["outbox_id"],
                },
                site_id=site_id,
            )
            return 1, 0, 0, 0
        return 0, 0, 0, 1

    safe_err = _redact_error(str(err))
    status = mark_outbox_failed(
        fin_db, item["outbox_id"], claim_token, safe_err, site_id=site_id
    )
    if status == "DEAD_LETTER":
        record_audit(
            fin_db,
            actor=worker_id,
            role_name="system",
            action="NOTIFICATION_DEAD_LETTER",
            resource_type="notification_outbox",
            resource_id=item["outbox_id"],
            details={"channel": item["channel"], "error": safe_err[:200]},
            site_id=site_id,
        )
        return 0, 0, 1, 0
    if status == "PENDING":
        return 0, 1, 0, 0
    return 0, 0, 0, 1


def dispatch_outbox_batch(
    db=None,
    site_id: str = "",
    worker_id: str = "worker",
    sender: Callable[[dict[str, Any]], None] | None = None,
    limit: int = 20,
    lease_seconds: int = 60,
) -> dict[str, int]:
    """Claim in a short transaction, send outside it, and finalize in a separate transaction."""
    bounded_limit = _bound_claim_limit(limit, lease_seconds)
    if db is not None:
        reconciled = reconcile_in_app_outbox(db, site_id=site_id)
        claimed = claim_outbox_batch(
            db,
            worker_id=worker_id,
            limit=bounded_limit,
            lease_seconds=lease_seconds,
            site_id=site_id,
        )
        delivered = retried = dead_lettered = lease_losses = 0
        for item in claimed:
            err: Exception | None = None
            if item["channel"] != "IN_APP":
                try:
                    _send_external_item(item, sender)
                except Exception as exc:
                    err = exc
            d, r, dl, ll = _finalize_outbox_item(db, item, site_id, worker_id, err)
            delivered += d
            retried += r
            dead_lettered += dl
            lease_losses += ll
        return {
            "reconciled": reconciled,
            "delivered": delivered,
            "retried": retried,
            "dead_lettered": dead_lettered,
            "lease_losses": lease_losses,
        }

    # Two-phase pattern: short claim transaction -> send outside DB -> separate finalize transaction.
    with get_conn(site_id=site_id) as claim_db:
        reconciled = reconcile_in_app_outbox(claim_db, site_id=site_id)
        claimed = claim_outbox_batch(
            claim_db,
            worker_id=worker_id,
            limit=bounded_limit,
            lease_seconds=lease_seconds,
            site_id=site_id,
        )

    delivered = retried = dead_lettered = lease_losses = 0
    for item in claimed:
        err = None
        if item["channel"] != "IN_APP":
            try:
                _send_external_item(item, sender)
            except Exception as exc:
                err = exc
        with get_conn(site_id=site_id) as fin_db:
            d, r, dl, ll = _finalize_outbox_item(fin_db, item, site_id, worker_id, err)
            delivered += d
            retried += r
            dead_lettered += dl
            lease_losses += ll

    return {
        "reconciled": reconciled,
        "delivered": delivered,
        "retried": retried,
        "dead_lettered": dead_lettered,
        "lease_losses": lease_losses,
    }
