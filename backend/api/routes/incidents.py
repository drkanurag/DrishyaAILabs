"""Incidents and What-If simulation routes."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from backend.core.database import get_conn, record_audit
from backend.core.security import get_current_actor, require_permission
from backend.schemas.alarm import IncidentCreate, IncidentUpdate, WhatIfSimulationRequest
from backend.services.analytics import simulate_what_if

router = APIRouter(prefix="/api/v1", tags=["incidents"])


@router.get("/incidents")
def list_incidents(site_id: str = "sagd-demo-01") -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM incidents WHERE site_id = ? ORDER BY created_at DESC",
            (site_id,),
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/incidents")
def create_incident(
    req: IncidentCreate,
    actor: dict[str, Any] = Depends(get_current_actor),
) -> dict[str, Any]:
    require_permission(actor, "create:incidents")
    inc_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO incidents (incident_id, site_id, title, summary, severity, status, asset_id, assigned_to, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, 'OPEN', ?, ?, ?, ?)""",
            (inc_id, req.site_id, req.title, req.summary, req.severity, req.asset_id, req.assigned_to or actor["username"], now_iso, now_iso),
        )
        for ev_id in req.event_ids:
            conn.execute(
                "INSERT OR IGNORE INTO incident_events (incident_id, event_id) VALUES (?, ?)",
                (inc_id, ev_id),
            )
        record_audit(conn, actor=actor["username"], role_name=actor["role"], action="CREATE_INCIDENT", resource_type="incident", resource_id=inc_id)
    return {"incident_id": inc_id, "status": "OPEN", "created_at": now_iso}


@router.patch("/incidents/{incident_id}")
def update_incident(
    incident_id: str,
    req: IncidentUpdate,
    actor: dict[str, Any] = Depends(get_current_actor),
) -> dict[str, Any]:
    require_permission(actor, "create:incidents")
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        existing = conn.execute("SELECT * FROM incidents WHERE incident_id = ?", (incident_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Incident not found")
        new_status = req.status or existing["status"]
        new_assigned = req.assigned_to if req.assigned_to is not None else existing["assigned_to"]
        new_summary = req.summary if req.summary is not None else existing["summary"]
        conn.execute(
            "UPDATE incidents SET status = ?, assigned_to = ?, summary = ?, updated_at = ? WHERE incident_id = ?",
            (new_status, new_assigned, new_summary, now_iso, incident_id),
        )
        record_audit(conn, actor=actor["username"], role_name=actor["role"], action="UPDATE_INCIDENT", resource_type="incident", resource_id=incident_id, details={"status": new_status})
    return {"incident_id": incident_id, "status": new_status, "updated_at": now_iso}


@router.post("/simulations/what-if")
def run_what_if(req: WhatIfSimulationRequest) -> dict[str, Any]:
    return simulate_what_if(
        site_id=req.site_id,
        suppress_chattering_window_minutes=req.suppress_chattering_window_minutes,
        min_on_delay_seconds=req.min_on_delay_seconds,
        exclude_tags=req.exclude_tags,
        hours=req.hours,
    )
