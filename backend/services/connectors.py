"""Vendor-neutral connector framework.

Connectors are read-only by default. Every connector reports health, preserves
source timestamps, checks data quality, handles duplicates and retries. No
connector writes to a plant system.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Protocol


@dataclass
class ConnectorHealth:
    ok: bool
    message: str
    checked_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    details: dict[str, Any] = field(default_factory=dict)


class Connector(Protocol):
    kind: str
    read_only: bool

    def connect(self) -> None: ...
    def health(self) -> ConnectorHealth: ...
    def read_events(self) -> list[dict[str, Any]]: ...
    def close(self) -> None: ...


class RetryPolicy:
    def __init__(self, attempts: int = 3, base_delay: float = 0.1):
        if attempts < 1:
            raise ValueError("attempts must be positive")
        self.attempts = attempts
        self.base_delay = base_delay

    def run(self, fn: Callable[[], Any]) -> Any:
        last: Exception | None = None
        for attempt in range(self.attempts):
            try:
                return fn()
            except Exception as exc:  # noqa: BLE001 - connector boundary
                last = exc
                if attempt + 1 < self.attempts:
                    time.sleep(self.base_delay * (2**attempt))
        assert last is not None
        raise last


def quality_check(event: dict[str, Any]) -> list[str]:
    problems = []
    if not event.get("occurred_at"):
        problems.append("missing source event time")
    if not event.get("source_id"):
        problems.append("missing source identifier")
    if event.get("occurred_at") and event.get("received_at"):
        try:
            if datetime.fromisoformat(
                str(event["received_at"]).replace("Z", "+00:00")
            ) < datetime.fromisoformat(
                str(event["occurred_at"]).replace("Z", "+00:00")
            ):
                problems.append("receipt time before source time")
        except ValueError:
            problems.append("unparseable timestamp")
    return problems


def dedupe(events: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    result = []
    for event in events:
        key = str(
            event.get("dedupe_key")
            or event.get("source_event_id")
            or event.get("event_id")
        )
        if key in seen:
            continue
        seen.add(key)
        result.append(event)
    return result


def detect_out_of_order(events: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered = sorted(events, key=lambda e: str(e.get("occurred_at", "")))
    problems = []
    previous = None
    for event in ordered:
        if previous is not None and str(event.get("occurred_at", "")) < str(
            previous.get("occurred_at", "")
        ):
            problems.append(
                {"event_id": event.get("event_id"), "reason": "out of order"}
            )
        previous = event
    return problems


class FileImportConnector:
    kind = "file_import"
    read_only = True

    def __init__(self, rows: list[dict[str, Any]]):
        self.rows = rows
        self._connected = False

    def connect(self) -> None:
        self._connected = True

    def health(self) -> ConnectorHealth:
        return ConnectorHealth(
            ok=self._connected,
            message="file loaded" if self._connected else "not connected",
        )

    def read_events(self) -> list[dict[str, Any]]:
        if not self._connected:
            raise RuntimeError("connector not connected")
        return [dict(row) for row in self.rows]

    def close(self) -> None:
        self._connected = False


class RestReadOnlyConnector:
    kind = "rest"
    read_only = True

    def __init__(self, fetch: Callable[[], list[dict[str, Any]]]):
        self.fetch = fetch
        self._connected = False

    def connect(self) -> None:
        self._connected = True

    def health(self) -> ConnectorHealth:
        return ConnectorHealth(
            ok=self._connected, message="ready" if self._connected else "not connected"
        )

    def read_events(self) -> list[dict[str, Any]]:
        if not self._connected:
            raise RuntimeError("connector not connected")
        return self.fetch()

    def close(self) -> None:
        self._connected = False


class CmmsConnector:
    """Interface only. Real implementations require credentials and documented APIs."""

    kind = "cmms"
    read_only = True

    def __init__(self, system: str):
        self.system = system

    def connect(self) -> None:
        raise NotImplementedError(
            "CMMS connector requires approved credentials and a documented API"
        )

    def health(self) -> ConnectorHealth:
        return ConnectorHealth(ok=False, message="not configured: credentials required")

    def read_events(self) -> list[dict[str, Any]]:
        raise NotImplementedError(
            "CMMS connector requires approved credentials and a documented API"
        )

    def link_incident_to_work_order(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        raise NotImplementedError(
            "CMMS connector requires approved credentials and a documented API"
        )

    def close(self) -> None:
        return None
