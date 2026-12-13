"""Idempotent alarm event ingestion, quarantine handling, and durable DB/Redis SSE fan-out."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from backend.app.config import settings
from backend.core.database import next_stream_seq, record_audit, session_scope
from backend.core.models import AlarmEvent, Notification, QuarantinedEvent, Site
from backend.schemas.alarm import AlarmEventInput

# In-memory SSE subscriber queues for fast single-worker push; durable replay uses DB stream_seq (and Redis if configured)
_SUBSCRIBERS: set[asyncio.Queue[dict[str, Any]]] = set()


def subscribe_events() -> asyncio.Queue[dict[str, Any]]:
    q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=200)
    _SUBSCRIBERS.add(q)
    return q


def unsubscribe_events(q: asyncio.Queue[dict[str, Any]]) -> None:
    _SUBSCRIBERS.discard(q)


def subscriber_count() -> int:
    return len(_SUBSCRIBERS)


def _publish_to_redis(event_record: dict[str, Any]) -> None:
    if not settings.REDIS_URL:
        return
    try:
        import redis

        client = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=1.5)
        stream_key = f"drishya:events:{event_record.get('site_id', 'default')}"
        client.xadd(stream_key, {"payload": json.dumps(event_record)}, maxlen=5000, approximate=True)
    except Exception:
        # DB remains the durable source of truth if Redis is temporarily unavailable
        pass


def _broadcast(event_record: dict[str, Any]) -> None:
    _publish_to_redis(event_record)
    for q in list(_SUBSCRIBERS):
        try:
            q.put_nowait(event_record)
        except asyncio.QueueFull:
            pass


def _serialize_event(ev: AlarmEvent) -> dict[str, Any]:
    return {
        "event_id": ev.event_id,
        "stream_seq": int(ev.stream_seq),
        "source_event_id": ev.source_event_id,
        "site_id": ev.site_id,
        "asset_id": ev.asset_id,
        "console_id": ev.console_id,
        "tag_name": ev.tag_name,
        "alarm_type": ev.alarm_type,
        "state": ev.state,
        "priority": ev.priority,
        "message": ev.message,
        "occurred_at": ev.occurred_at.isoformat() if hasattr(ev.occurred_at, "isoformat") else str(ev.occurred_at),
        "received_at": ev.received_at.isoformat() if hasattr(ev.received_at, "isoformat") else str(ev.received_at),
        "provenance": ev.provenance,
    }


def fetch_events_since_seq(site_id: str, last_seq: int, limit: int = 100) -> list[dict[str, Any]]:
    """Durable replay query for SSE Last-Event-ID reconnection across worker restarts."""
    with session_scope() as db:
        rows = (
            db.execute(
                select(AlarmEvent)
                .where(AlarmEvent.site_id == site_id, AlarmEvent.stream_seq > last_seq)
                .order_by(AlarmEvent.stream_seq.asc())
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [_serialize_event(r) for r in rows]


def ingest_raw_payload(
    raw_payload: dict[str, Any],
    provenance: str = "API",
    actor: str = "system",
    role_name: str = "operator",
    source_name: str | None = None,
) -> dict[str, Any]:
    """Validate canonical schema, quarantine invalid records, and insert idempotently."""
    try:
        event = AlarmEventInput.model_validate(raw_payload)
    except ValidationError as exc:
        quarantine_id = str(uuid.uuid4())
        with session_scope() as db:
            db.add(
                QuarantinedEvent(
                    quarantine_id=quarantine_id,
                    site_id=str(raw_payload.get("site_id", "")) or None,
                    source_name=source_name or provenance,
                    reason=str(exc),
                    raw_payload=json.loads(json.dumps(raw_payload, default=str)),
                    received_at=datetime.now(timezone.utc),
                )
            )
        return {
            "status": "QUARANTINED",
            "quarantine_id": quarantine_id,
            "errors": json.loads(exc.json()),
        }

    return ingest_validated_event(event, provenance=provenance, actor=actor, role_name=role_name)


def ingest_csv_text(
    csv_text: str,
    site_id: str,
    provenance: str = "CSV",
    actor: str = "system",
    role_name: str = "operator",
) -> dict[str, Any]:
    reader = csv.DictReader(io.StringIO(csv_text))
    ingested = 0
    duplicates = 0
    quarantined = 0
    quarantine_ids: list[str] = []
    for row in reader:
        payload = dict(row)
        payload.setdefault("site_id", site_id)
        res = ingest_raw_payload(payload, provenance=provenance, actor=actor, role_name=role_name, source_name="CSV_UPLOAD")
        if res["status"] == "INGESTED":
            ingested += 1
        elif res["status"] == "DUPLICATE_IGNORED":
            duplicates += 1
        else:
            quarantined += 1
            quarantine_ids.append(res["quarantine_id"])
    return {
        "status": "CSV_PROCESSED",
        "ingested": ingested,
        "duplicates": duplicates,
        "quarantined": quarantined,
        "quarantine_ids": quarantine_ids,
    }


def ingest_validated_event(
    event: AlarmEventInput,
    provenance: str = "SIMULATION",
    actor: str = "system",
    role_name: str = "operator",
) -> dict[str, Any]:
    event_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)

    with session_scope() as db:
        if db.get(Site, event.site_id) is None:
            db.add(
                Site(
                    site_id=event.site_id,
                    name=event.site_id,
                    region="Custom",
                    timezone="UTC",
                    environment=provenance,
                    created_at=now,
                )
            )
            db.flush()

        seq = next_stream_seq(db)
        ev = AlarmEvent(
            event_id=event_id,
            stream_seq=seq,
            source_event_id=event.source_event_id,
            site_id=event.site_id,
            asset_id=event.asset_id,
            console_id=event.console_id,
            tag_name=event.tag_name,
            alarm_type=event.alarm_type,
            state=event.state,
            priority=(event.priority or "MEDIUM").upper(),
            message=event.message,
            occurred_at=event.occurred_at,
            received_at=now,
            provenance=provenance,
            raw_payload=event.raw_payload,
        )
        try:
            db.add(ev)
            db.flush()
        except IntegrityError:
            db.rollback()
            existing = db.execute(
                select(AlarmEvent).where(
                    AlarmEvent.site_id == event.site_id,
                    AlarmEvent.source_event_id == event.source_event_id,
                )
            ).scalar_one_or_none()
            return {
                "status": "DUPLICATE_IGNORED",
                "event_id": existing.event_id if existing else None,
                "source_event_id": event.source_event_id,
            }

        if (ev.priority or "").upper() == "CRITICAL" and ev.state == "ACTIVE":
            db.add(
                Notification(
                    notification_id=str(uuid.uuid4()),
                    site_id=ev.site_id,
                    category="CRITICAL_ALARM",
                    priority="CRITICAL",
                    title=f"Critical alarm on {ev.tag_name}",
                    message=ev.message or f"Critical {ev.alarm_type} alarm active on {ev.asset_id or ev.tag_name}.",
                    resource_type="ALARM_EVENT",
                    resource_id=ev.event_id,
                    is_read=False,
                    created_at=now,
                )
            )

        record_audit(
            db,
            actor=actor,
            role_name=role_name,
            action="INGEST_EVENT",
            resource_type="alarm_event",
            resource_id=event_id,
            details={"tag_name": event.tag_name, "state": event.state, "provenance": provenance},
            site_id=event.site_id,
        )
        record = _serialize_event(ev)

    _broadcast(record)
    return {"status": "INGESTED", "event": record}
