"""Shelving governance helpers.

Shelving, suppression, disabling, acknowledgement and clearance are kept as
separate states. A shelving request is never applied to a plant system; it is a
recorded governance decision with an expiry.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any


MAX_SHELVING_MINUTES = 24 * 60
DEFAULT_SHELVING_MINUTES = 60
REPEATED_SHELVING_THRESHOLD = 3


def validate_duration(requested_minutes: int, max_permitted_minutes: int) -> int:
    if requested_minutes < 1:
        raise ValueError("requested duration must be positive")
    if requested_minutes > max_permitted_minutes:
        raise ValueError("requested duration exceeds the permitted maximum")
    if max_permitted_minutes > MAX_SHELVING_MINUTES:
        raise ValueError("maximum duration exceeds the platform limit")
    return requested_minutes


def expiry_for(start: datetime, minutes: int) -> datetime:
    return start + timedelta(minutes=minutes)


def is_expired(shelving: dict[str, Any], now: datetime) -> bool:
    expires = shelving["expires_at"]
    if isinstance(expires, str):
        expires = datetime.fromisoformat(expires.replace("Z", "+00:00"))
    return expires <= now and shelving.get("status") in {
        "PENDING",
        "APPROVED",
        "ACTIVE",
    }


def repeated_shelving_count(history: list[dict[str, Any]], tag_name: str) -> int:
    return sum(1 for item in history if item.get("tag_name") == tag_name)


def needs_review(history: list[dict[str, Any]], tag_name: str) -> bool:
    return repeated_shelving_count(history, tag_name) >= REPEATED_SHELVING_THRESHOLD


def build_review_entry(
    actor: str, action: str, note: str | None, at: datetime
) -> dict[str, Any]:
    return {"actor": actor, "action": action, "note": note, "at": at.isoformat()}
