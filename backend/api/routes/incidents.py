"""Incidents and What-If simulation routes."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.core.database import current_site, get_conn, record_audit
from backend.core.security import get_current_actor, require_permission, selected_site
from backend.schemas.alarm import (
    IncidentCreate,
    IncidentUpdate,
    WhatIfSimulationRequest,
)
from backend.services.analytics import simulate_what_if

router = APIRouter(prefix="/api/v1", tags=["incidents"])


@router.get("/incidents")
def list_incidents(
    site_id: str = Depends(selected_site),
    incident_id: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM incidents WHERE site_id = :p0 AND (incident_id=:p3 OR :p3='') ORDER BY created_at DESC,incident_id LIMIT :p1 OFFSET :p2",
            (site_id, limit, offset, incident_id or ""),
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
               VALUES (:p0, :p1, :p2, :p3, :p4, 'OPEN', :p5, :p6, :p7, :p8)""",
            (
                inc_id,
                req.site_id,
                req.title,
                req.summary,
                req.severity,
                req.asset_id,
                req.assigned_to or actor["username"],
                now_iso,
                now_iso,
            ),
        )
        for ev_id in req.event_ids:
            if not conn.execute(
                "SELECT 1 FROM alarm_events WHERE site_id=:p0 AND event_id=:p1",
                (req.site_id, ev_id),
            ).fetchone():
                raise HTTPException(404, "Unknown event")
            conn.execute(
                "INSERT INTO incident_events (incident_id, event_id) VALUES (:p0, :p1) ON CONFLICT DO NOTHING",
                (inc_id, ev_id),
            )
        from backend.services.ingestion import notify
        from backend.services.notifications import notification_key

        notify(
            conn,
            req.site_id,
            "INCIDENT",
            req.title,
            req.severity,
            dedup_key=notification_key(req.site_id, "INCIDENT", f"{inc_id}:OPEN"),
        )
        record_audit(
            conn,
            actor=actor["username"],
            role_name=actor["role"],
            action="CREATE_INCIDENT",
            resource_type="incident",
            resource_id=inc_id,
        )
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
        existing = conn.execute(
            "SELECT * FROM incidents WHERE incident_id = :p0 AND site_id = :p1",
            (incident_id, current_site.get()),
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Incident not found")
        new_status = req.status or existing["status"]
        new_assigned = (
            req.assigned_to if req.assigned_to is not None else existing["assigned_to"]
        )
        new_summary = req.summary if req.summary is not None else existing["summary"]
        conn.execute(
            "UPDATE incidents SET status = :p0, assigned_to = :p1, summary = :p2, updated_at = :p3 WHERE incident_id = :p4 AND site_id = :p5",
            (
                new_status,
                new_assigned,
                new_summary,
                now_iso,
                incident_id,
                current_site.get(),
            ),
        )
        from backend.services.ingestion import notify
        from backend.services.notifications import notification_key

        notify(
            conn,
            actor["site_id"],
            "INCIDENT",
            existing["title"] + " · " + new_status,
            dedup_key=notification_key(
                actor["site_id"],
                "INCIDENT",
                f"{incident_id}:UPDATE:{new_status}:{new_assigned or ''}",
            ),
        )
        record_audit(
            conn,
            actor=actor["username"],
            role_name=actor["role"],
            action="UPDATE_INCIDENT",
            resource_type="incident",
            resource_id=incident_id,
            details={"status": new_status},
        )
    return {"incident_id": incident_id, "status": new_status, "updated_at": now_iso}


@router.post("/simulations/what-if")
def run_what_if(req: WhatIfSimulationRequest) -> dict[str, Any]:
    return simulate_what_if(
        site_id=req.site_id,
        suppress_chattering_window_minutes=req.suppress_chattering_window_minutes,
        min_on_delay_seconds=req.min_on_delay_seconds,
        exclude_tags=req.exclude_tags,
        hours=req.hours,
        group_seconds=req.group_seconds,
        baseline_seconds=req.baseline_seconds,
        proposed_seconds=req.proposed_seconds,
        end=req.end,
    )
