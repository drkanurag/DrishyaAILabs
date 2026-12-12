"""Event ingestion, query, simulation trigger, and SSE live stream routes."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from backend.core.database import get_conn
from backend.core.security import get_current_actor, require_permission
from backend.integrations.adapters import MQTTAdapter, OPCUAAdapter, SimulationAdapter
from backend.services.ingestion import ingest_raw_payload, ingest_validated_event, subscribe_events, unsubscribe_events

router = APIRouter(prefix="/api/v1/events", tags=["events"])
_sim_adapter = SimulationAdapter()
_opcua_adapter = OPCUAAdapter()
_mqtt_adapter = MQTTAdapter()


@router.post("")
async def create_event(
    request: Request,
    actor: dict[str, Any] = Depends(get_current_actor),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    payload = await request.json()
    result = ingest_raw_payload(
        payload,
        provenance="API",
        actor=actor["username"],
        role_name=actor["role"],
    )
    if result["status"] == "QUARANTINED":
        raise HTTPException(status_code=422, detail=result)
    return result


@router.post("/simulate")
def trigger_simulated_event(
    site_id: str = "sagd-demo-01",
    tag_name: str | None = None,
    state: str = "ACTIVE",
    count: int = Query(default=1, ge=1, le=20),
    actor: dict[str, Any] = Depends(get_current_actor),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    ingested = []
    for _ in range(count):
        ev = _sim_adapter.generate_event(site_id=site_id, tag_override=tag_name, state=state)
        res = ingest_validated_event(ev, provenance="SIMULATION", actor=actor["username"], role_name=actor["role"])
        ingested.append(res)
    return {"status": "SIMULATED", "count": len(ingested), "results": ingested}


@router.get("/adapters/status")
def adapter_status() -> dict[str, Any]:
    return {
        "adapters": [
            _sim_adapter.status(),
            _opcua_adapter.status(),
            _mqtt_adapter.status(),
        ]
    }


@router.get("/stream")
async def stream_events() -> StreamingResponse:
    queue = subscribe_events()

    async def event_generator():
        try:
            yield f"event: connected\ndata: {json.dumps({'status': 'connected'})}\n\n"
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"event: alarm_event\ndata: {json.dumps(item)}\n\n"
                except asyncio.TimeoutError:
                    yield f"event: heartbeat\ndata: {json.dumps({'ok': True})}\n\n"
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
) -> dict[str, Any]:
    clauses = ["site_id = ?"]
    params: list[Any] = [site_id]
    if tag_name:
        clauses.append("tag_name = ?")
        params.append(tag_name)
    if priority:
        clauses.append("UPPER(priority) = UPPER(?)")
        params.append(priority)
    if state:
        clauses.append("UPPER(state) = UPPER(?)")
        params.append(state)
    if search:
        clauses.append("(LOWER(tag_name) LIKE ? OR LOWER(COALESCE(asset_id,'')) LIKE ? OR LOWER(COALESCE(message,'')) LIKE ?)")
        pattern = f"%{search.lower()}%"
        params.extend([pattern, pattern, pattern])

    where_sql = " AND ".join(clauses)
    with get_conn() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM alarm_events WHERE {where_sql}", params).fetchone()[0]
        rows = conn.execute(
            f"""SELECT event_id, source_event_id, site_id, asset_id, console_id, tag_name,
                       alarm_type, state, priority, message, acknowledged_by, acknowledged_at,
                       occurred_at, received_at, provenance
                FROM alarm_events
                WHERE {where_sql}
                ORDER BY occurred_at DESC
                LIMIT ? OFFSET ?""",
            [*params, limit, offset],
        ).fetchall()
    return {"total": int(total), "limit": limit, "offset": offset, "items": [dict(r) for r in rows]}


@router.get("/{event_id}")
def get_event(event_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM alarm_events WHERE event_id = ?", (event_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Event not found")
    return dict(row)
