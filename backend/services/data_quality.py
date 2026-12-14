"""Event data-quality helpers (pure)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any


def parse_ts(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def validate_timezone_naive(value: Any) -> bool:
    """A naive timestamp must not be silently treated as UTC."""
    dt = parse_ts(value)
    if dt is None:
        return False
    return dt.tzinfo is None


def detect_out_of_order(
    events: list[dict[str, Any]], time_field: str = "occurred_at"
) -> list[dict[str, Any]]:
    problems = []
    previous = None
    for event in events:
        current = parse_ts(event.get(time_field))
        if current is None:
            problems.append(
                {"event_id": event.get("event_id"), "reason": "unparseable timestamp"}
            )
            continue
        if previous is not None and current < previous:
            problems.append(
                {"event_id": event.get("event_id"), "reason": "out of order"}
            )
        previous = current
    return problems


def detect_duplicates(
    events: list[dict[str, Any]], key: str = "source_event_id"
) -> list[str]:
    seen: set[Any] = set()
    duplicates = []
    for event in events:
        value = event.get(key)
        if value in seen:
            duplicates.append(str(value))
        else:
            seen.add(value)
    return duplicates


def detect_missing_sequences(sequences: list[int]) -> list[int]:
    if not sequences:
        return []
    expected = set(range(min(sequences), max(sequences) + 1))
    return sorted(expected - set(sequences))


def clock_drift_seconds(source_time: Any, server_time: Any) -> float | None:
    a = parse_ts(source_time)
    b = parse_ts(server_time)
    if a is None or b is None:
        return None
    return round((b - a).total_seconds(), 3)


def is_stale(last_seen: Any, now: Any, max_age_minutes: int) -> bool:
    a = parse_ts(last_seen)
    b = parse_ts(now)
    if a is None or b is None:
        return True
    return (b - a) > timedelta(minutes=max_age_minutes)


def quality_status(event: dict[str, Any]) -> str:
    problems = []
    if not event.get("source_event_id"):
        problems.append("missing source id")
    if parse_ts(event.get("occurred_at")) is None:
        problems.append("bad occurred_at")
    if event.get("occurred_at") and event.get("received_at"):
        drift = clock_drift_seconds(event["occurred_at"], event["received_at"])
        if drift is not None and abs(drift) > 300:
            problems.append("clock drift over 5 minutes")
    return "OK" if not problems else "; ".join(problems)
