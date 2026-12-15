"""Notification routing and durable inbox delivery."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from backend.core.database import record_audit

CATEGORIES = {
    "CRITICAL_ALARM",
    "HIGH_PRIORITY_ALARM",
    "MAINTENANCE",
    "INCIDENT_ESCALATION",
    "PENDING_APPROVAL",
    "SHIFT_REMINDER",
    "EQUIPMENT_WARNING",
    "INFORMATIONAL",
    "FLOOD",
    "CHATTERING",
}


def route(
    category: str,
    routes: list[dict[str, Any]],
    *,
    role: str | None = None,
    area: str | None = None,
    shift: str | None = None,
) -> list[dict[str, Any]]:
    """Return the active routes that match role, area and shift."""
    if category not in CATEGORIES:
        raise ValueError("unknown notification category")
    result = []
    for route in routes:
        if not route.get("active", True):
            continue
        if route.get("category") != category:
            continue
        if route.get("area") or route.get("shift_name"):
            raise ValueError(
                "area and shift routing require trusted recipient assignments"
            )
        if route.get("role_name") and route["role_name"] != role:
            continue
        if route.get("area") and route["area"] != area:
            continue
        if route.get("shift_name") and route["shift_name"] != shift:
            continue
        result.append(route)
    return result


def dedupe_key(category: str, entity_id: str, recipient: str) -> str:
    payload = json.dumps(
        [category, entity_id, recipient], ensure_ascii=False, separators=(",", ":")
    )
    return "v2:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def is_duplicate(existing_keys: set[str], key: str) -> bool:
    return key in existing_keys


def claim_delivery(conn, site_id, now, *, lease_seconds=60, max_attempts=5):
    """Claim one row atomically; commit this transaction before sending."""
    from datetime import timedelta
    from uuid import uuid4

    token = uuid4().hex
    stamp = now.isoformat()
    expired = conn.execute(
        """UPDATE notification_deliveries SET status='FAILED', lease_token=NULL,
             lease_until=NULL, last_error='delivery lease expired after final attempt'
           WHERE site_id=:p0 AND status='SENDING' AND lease_until<=:p1 AND attempts>=:p2
           RETURNING delivery_id, attempts""",
        (site_id, stamp, max_attempts),
    ).fetchall()
    for item in expired:
        _audit_delivery(conn, site_id, item, "LEASE_EXHAUSTED")
    predicate = """attempts<:p2 AND
      ((status IN ('PENDING','RETRY') AND (next_attempt_at IS NULL OR next_attempt_at<=:p1))
        OR (status='SENDING' AND lease_until<=:p1))"""
    row = conn.execute(
        f"""UPDATE notification_deliveries SET status='SENDING', attempts=attempts+1,
               lease_until=:p3, lease_token=:p4
             WHERE site_id=:p0 AND needs_review=FALSE AND message IS NOT NULL
               AND {predicate} AND delivery_id=(
               SELECT delivery_id FROM notification_deliveries WHERE site_id=:p0
                 AND needs_review=FALSE AND message IS NOT NULL AND {predicate}
               ORDER BY created_at, delivery_id LIMIT 1
             ) RETURNING delivery_id, category, inbox_category, priority, message,
               resource_type, resource_id, recipient, route_id, attempts, lease_token""",
        (
            site_id,
            stamp,
            max_attempts,
            (now + timedelta(seconds=lease_seconds)).isoformat(),
            token,
        ),
    ).fetchone()
    if row is None:
        return None
    _audit_delivery(conn, site_id, row, "CLAIMED")
    return dict(row)


def _audit_delivery(conn, site_id, delivery, state):
    record_audit(
        conn,
        "system",
        "system",
        f"NOTIFICATION_{state}",
        "notification_delivery",
        delivery["delivery_id"],
        {"attempt": delivery["attempts"]},
        site_id,
    )


def finish_delivery(conn, site_id, delivery, now, *, delivered, max_attempts=5):
    """Only the current lease holder may finish; errors never store secrets."""
    from datetime import timedelta

    retry = not delivered and delivery["attempts"] < max_attempts
    status = "DELIVERED" if delivered else "RETRY" if retry else "FAILED"
    next_time = now + timedelta(seconds=min(3600, 15 * 2 ** (delivery["attempts"] - 1)))
    result = conn.execute(
        """UPDATE notification_deliveries SET status=:p0, delivered_at=:p1,
             next_attempt_at=:p2, last_error=:p3, lease_token=NULL, lease_until=NULL
           WHERE site_id=:p4 AND delivery_id=:p5 AND status='SENDING' AND lease_token=:p6
             AND lease_until>:p7""",
        (
            status,
            now.isoformat() if delivered else None,
            next_time.isoformat() if retry else None,
            None if delivered else "transport did not confirm delivery",
            site_id,
            delivery["delivery_id"],
            delivery["lease_token"],
            now.isoformat(),
        ),
    )
    if result.rowcount != 1:
        return False
    _audit_delivery(conn, site_id, delivery, status)
    return True


def deliver_inbox_batch(site_id, *, maximum=25):
    """Persist notifications in the app inbox; no external channel is implied."""
    from datetime import UTC, datetime

    from backend.core.database import current_site, get_conn

    scope = current_site.set(site_id)
    count = 0
    try:
        for _ in range(maximum):
            with get_conn() as conn:
                delivery = claim_delivery(conn, site_id, datetime.now(UTC))
            if not delivery:
                break
            try:
                with get_conn() as conn:
                    now = datetime.now(UTC)
                    if not delivery["inbox_category"] or not delivery["message"]:
                        raise RuntimeError("delivery payload is incomplete")
                    conn.execute(
                        """INSERT INTO notifications
                           (notification_id,site_id,category,priority,message,recipient_username,
                            resource_type,resource_id,created_at)
                           VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,:p7,:p8)
                           ON CONFLICT(notification_id) DO NOTHING""",
                        (
                            delivery["delivery_id"],
                            site_id,
                            delivery["inbox_category"],
                            delivery["priority"],
                            delivery["message"],
                            delivery["recipient"],
                            delivery["resource_type"],
                            delivery["resource_id"],
                            now.isoformat(),
                        ),
                    )
                    inbox = conn.execute(
                        """SELECT site_id,category,priority,message,recipient_username,
                                  resource_type,resource_id
                           FROM notifications WHERE notification_id=:p0""",
                        (delivery["delivery_id"],),
                    ).fetchone()
                    expected = (
                        site_id,
                        delivery["inbox_category"],
                        delivery["priority"],
                        delivery["message"],
                        delivery["recipient"],
                        delivery["resource_type"],
                        delivery["resource_id"],
                    )
                    if not inbox or tuple(inbox.values()) != expected:
                        raise RuntimeError("inbox row does not match delivery payload")
                    if not finish_delivery(
                        conn, site_id, delivery, now, delivered=True
                    ):
                        raise RuntimeError("delivery lease is no longer current")
                count += 1
            except Exception:
                with get_conn() as conn:
                    finish_delivery(
                        conn, site_id, delivery, datetime.now(UTC), delivered=False
                    )
    finally:
        current_site.reset(scope)
    return count
