"""Idempotent alarm event ingestion, quarantine handling, and SSE fan-out."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from backend.core.database import get_conn, record_audit
from backend.schemas.alarm import AlarmEventInput

# In-memory SSE subscriber queues
_SUBSCRIBERS: set[asyncio.Queue[dict[str, Any]]] = set()


def subscribe_events() -> asyncio.Queue[dict[str, Any]]:
    q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=200)
    _SUBSCRIBERS.add(q)
    return q


def unsubscribe_events(q: asyncio.Queue[dict[str, Any]]) -> None:
    _SUBSCRIBERS.discard(q)


def _broadcast(event_record: dict[str, Any]) -> None:
    for q in list(_SUBSCRIBERS):
        try:
            q.put_nowait(event_record)
        except asyncio.QueueFull:
            pass


def ingest_raw_payload(
    raw_payload: dict[str, Any],
    provenance: str = "API",
    actor: str = "system",
    role_name: str = "operator",
) -> dict[str, Any]:
    """Validate canonical schema, quarantine invalid records, and insert idempotently."""
    try:
        event = AlarmEventInput.model_validate(raw_payload)
    except ValidationError as exc:
        quarantine_id = str(uuid.uuid4())
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO quarantined_events (quarantine_id, site_id, reason, raw_payload, received_at) VALUES (?, ?, ?, ?, ?)",
                (
                    quarantine_id,
                    str(raw_payload.get("site_id", "")) or None,
                    str(exc),
                    json.dumps(raw_payload, default=str),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
        return {
            "status": "QUARANTINED",
            "quarantine_id": quarantine_id,
            "errors": json.loads(exc.json()),
        }

    return ingest_validated_event(event, provenance=provenance, actor=actor, role_name=role_name)


def ingest_validated_event(
    event: AlarmEventInput,
    provenance: str = "SIMULATION",
    actor: str = "system",
    role_name: str = "operator",
) -> dict[str, Any]:
    event_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()
    occurred_iso = event.occurred_at.isoformat()

    with get_conn() as conn:
        # Ensure site exists for FK integrity in SQLite/Postgres
        site_exists = conn.execute(
            "SELECT 1 FROM sites WHERE site_id = ?", (event.site_id,)
        ).fetchone()
        if not site_exists:
            conn.execute(
                "INSERT INTO sites (site_id, name, region, timezone, environment, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (event.site_id, event.site_id, "Custom", "UTC", provenance, now_iso),
            )

        try:
            conn.execute(
                """INSERT INTO alarm_events
                   (event_id, source_event_id, site_id, asset_id, console_id, tag_name, alarm_type,
                    state, priority, message, occurred_at, received_at, provenance, raw_payload)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    event_id,
                    event.source_event_id,
                    event.site_id,
                    event.asset_id,
                    event.console_id,
                    event.tag_name,
                    event.alarm_type,
                    event.state,
                    event.priority,
                    event.message,
                    occurred_iso,
                    now_iso,
                    provenance,
                    json.dumps(event.raw_payload),
                ),
            )
        except sqlite3.IntegrityError:
            existing = conn.execute(
                "SELECT event_id FROM alarm_events WHERE site_id = ? AND source_event_id = ?",
                (event.site_id, event.source_event_id),
            ).fetchone()
            return {
                "status": "DUPLICATE_IGNORED",
                "event_id": existing["event_id"] if existing else None,
                "source_event_id": event.source_event_id,
            }

        record_audit(
            conn,
            actor=actor,
            role_name=role_name,
            action="INGEST_EVENT",
            resource_type="alarm_event",
            resource_id=event_id,
            details={"tag_name": event.tag_name, "state": event.state, "provenance": provenance},
        )

    record = {
        "event_id": event_id,
        "source_event_id": event.source_event_id,
        "site_id": event.site_id,
        "asset_id": event.asset_id,
        "console_id": event.console_id,
        "tag_name": event.tag_name,
        "alarm_type": event.alarm_type,
        "state": event.state,
        "priority": event.priority,
        "message": event.message,
        "occurred_at": occurred_iso,
        "received_at": now_iso,
        "provenance": provenance,
    }
    _broadcast(record)
    return {"status": "INGESTED", "event": record}
