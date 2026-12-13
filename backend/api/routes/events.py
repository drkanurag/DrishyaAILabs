"""Event ingestion (REST + CSV), paginated query, simulation trigger, and durable SSE live stream routes."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Header, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.core.database import get_db
from backend.core.models import AlarmEvent
from backend.core.security import get_current_actor, require_permission, require_site_access
from backend.integrations.adapters import MQTTAdapter, OPCUAAdapter, SimulationAdapter
from backend.services.ingestion import (
    fetch_events_since_seq,
    ingest_csv_text,
    ingest_raw_payload,
    ingest_validated_event,
    subscribe_events,
    unsubscribe_events,
)

router = APIRouter(prefix="/api/v1/events", tags=["events"])
_sim_adapter = SimulationAdapter()
_opcua_adapter = OPCUAAdapter()
_mqtt_adapter = MQTTAdapter()


@router.post("")
async def create_event(
    request: Request,
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    payload = await request.json()
    site_id = str(payload.get("site_id", "sagd-demo-01"))
    require_site_access(db, actor, site_id)
    result = ingest_raw_payload(
        payload,
        provenance="API",
        actor=actor["username"],
        role_name=actor["role"],
    )
    if result["status"] == "QUARANTINED":
        raise HTTPException(status_code=422, detail=result)
    return result


@router.post("/csv")
async def upload_csv_events(
    site_id: str = Query(default="sagd-demo-01"),
    file: UploadFile = File(...),
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    content = (await file.read()).decode("utf-8", errors="replace")
    return ingest_csv_text(content, site_id=site_id, provenance="CSV", actor=actor["username"], role_name=actor["role"])


@router.post("/simulate")
def trigger_simulated_event(
    site_id: str = "sagd-demo-01",
    tag_name: str | None = None,
    state: str = "ACTIVE",
    count: int = Query(default=1, ge=1, le=20),
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    ingested = []
    for _ in range(count):
        ev = _sim_adapter.generate_event(site_id=site_id, tag_override=tag_name, state=state)
        res = ingest_validated_event(ev, provenance="SIMULATION", actor=actor["username"], role_name=actor["role"])
        ingested.append(res)
    return {"status": "SIMULATED", "count": len(ingested), "results": ingested}


@router.get("/adapters/status")
def adapter_status(actor: dict[str, Any] = Depends(get_current_actor)) -> dict[str, Any]:
    require_permission(actor, "read:all")
    return {
        "adapters": [
            _sim_adapter.status(),
            _opcua_adapter.status(),
            _mqtt_adapter.status(),
        ]
    }


@router.get("/stream")
async def stream_events(
    site_id: str = Query(default="sagd-demo-01"),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    queue = subscribe_events()

    async def event_generator():
        last_seq = 0
        if last_event_id and str(last_event_id).isdigit():
            last_seq = int(last_event_id)
        try:
            yield f"event: connected\ndata: {json.dumps({'status': 'connected', 'site_id': site_id})}\n\n"
            if last_seq > 0:
                for missed in fetch_events_since_seq(site_id=site_id, last_seq=last_seq):
                    last_seq = max(last_seq, int(missed["stream_seq"]))
                    yield f"id: {missed['stream_seq']}\nevent: alarm_event\ndata: {json.dumps(missed)}\n\n"
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15.0)
                    if item.get("site_id") != site_id:
                        continue
                    seq = int(item.get("stream_seq", 0))
                    if seq <= last_seq:
                        continue
                    last_seq = seq
                    yield f"id: {seq}\nevent: alarm_event\ndata: {json.dumps(item)}\n\n"
                except asyncio.TimeoutError:
                    # Also poll DB in case another worker ingested events
                    if last_seq > 0:
                        for missed in fetch_events_since_seq(site_id=site_id, last_seq=last_seq, limit=25):
                            last_seq = max(last_seq, int(missed["stream_seq"]))
                            yield f"id: {missed['stream_seq']}\nevent: alarm_event\ndata: {json.dumps(missed)}\n\n"
                    yield f"event: heartbeat\ndata: {json.dumps({'ok': True, 'site_id': site_id})}\n\n"
        finally:
            unsubscribe_events(queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("")
def list_events(
    site_id: str = "sagd-demo-01",
    tag_name: str | None = None,
    priority: str | None = None,
    state: str | None = None,
    search: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)

    stmt = select(AlarmEvent).where(AlarmEvent.site_id == site_id)
    count_stmt = select(func.count()).select_from(AlarmEvent).where(AlarmEvent.site_id == site_id)

    if tag_name:
        stmt = stmt.where(AlarmEvent.tag_name == tag_name)
        count_stmt = count_stmt.where(AlarmEvent.tag_name == tag_name)
    if priority:
        stmt = stmt.where(func.upper(AlarmEvent.priority) == priority.upper())
        count_stmt = count_stmt.where(func.upper(AlarmEvent.priority) == priority.upper())
    if state:
        stmt = stmt.where(func.upper(AlarmEvent.state) == state.upper())
        count_stmt = count_stmt.where(func.upper(AlarmEvent.state) == state.upper())
    if search:
        pattern = f"%{search.lower()}%"
        cond = or_(
            func.lower(AlarmEvent.tag_name).like(pattern),
            func.lower(func.coalesce(AlarmEvent.asset_id, "")).like(pattern),
            func.lower(func.coalesce(AlarmEvent.message, "")).like(pattern),
        )
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    total = int(db.execute(count_stmt).scalar() or 0)
    rows = (
        db.execute(stmt.order_by(AlarmEvent.occurred_at.desc()).offset(offset).limit(limit))
        .scalars()
        .all()
    )
    items = [
        {
            "event_id": r.event_id,
            "stream_seq": r.stream_seq,
            "source_event_id": r.source_event_id,
            "site_id": r.site_id,
            "asset_id": r.asset_id,
            "console_id": r.console_id,
            "tag_name": r.tag_name,
            "alarm_type": r.alarm_type,
            "state": r.state,
            "priority": r.priority,
            "message": r.message,
            "acknowledged_by": r.acknowledged_by,
            "acknowledged_at": r.acknowledged_at.isoformat() if r.acknowledged_at else None,
            "occurred_at": r.occurred_at.isoformat(),
            "received_at": r.received_at.isoformat(),
            "provenance": r.provenance,
        }
        for r in rows
    ]
    return {"total": total, "limit": limit, "offset": offset, "items": items}
