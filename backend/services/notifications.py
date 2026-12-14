"""Notification routing helpers (pure)."""

from __future__ import annotations

from typing import Any


CATEGORIES = {
    "CRITICAL_ALARM",
    "HIGH_PRIORITY_ALARM",
    "MAINTENANCE",
    "INCIDENT_ESCALATION",
    "PENDING_APPROVAL",
    "SHIFT_REMINDER",
    "EQUIPMENT_WARNING",
    "INFORMATIONAL",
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
        if route.get("role_name") and route["role_name"] != role:
            continue
        if route.get("area") and route["area"] != area:
            continue
        if route.get("shift_name") and route["shift_name"] != shift:
            continue
        result.append(route)
    return result


def dedupe_key(category: str, entity_id: str, recipient: str) -> str:
    return f"{category}:{entity_id}:{recipient}"


def is_duplicate(existing_keys: set[str], key: str) -> bool:
    return key in existing_keys
