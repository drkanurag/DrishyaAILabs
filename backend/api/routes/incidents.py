"""Incidents (paginated, root-cause tracking) and What-If simulation routes."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.database import get_db, record_audit
from backend.core.models import Incident, IncidentEvent
from backend.core.security import get_current_actor, require_permission, require_site_access
from backend.schemas.alarm import IncidentCreate, IncidentUpdate, WhatIfSimulationRequest
from backend.services.analytics import run_what_if_simulation

router = APIRouter(prefix="/api/v1", tags=["incidents"])


@router.get("/incidents")
def list_incidents(
    site_id: str = "sagd-demo-01",
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    total = int(
        db.execute(select(func.count()).select_from(Incident).where(Incident.site_id == site_id)).scalar() or 0
    )
    rows = (
        db.execute(
            select(Incident)
            .where(Incident.site_id == site_id)
            .order_by(Incident.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    items = [
        {
            "incident_id": r.incident_id,
            "site_id": r.site_id,
            "title": r.title,
            "summary": r.summary,
            "severity": r.severity,
            "status": r.status,
            "asset_id": r.asset_id,
            "assigned_to": r.assigned_to,
            "root_cause_status": r.root_cause_status,
            "confirmed_root_cause": r.confirmed_root_cause,
            "created_at": r.created_at.isoformat(),
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    ]
    return {"total": total, "limit": limit, "offset": offset, "items": items}


@router.post("/incidents")
def create_incident(
    req: IncidentCreate,
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "create:incidents")
    require_site_access(db, actor, req.site_id)
    inc_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    inc = Incident(
        incident_id=inc_id,
        site_id=req.site_id,
        title=req.title,
        summary=req.summary,
        severity=req.severity,
        status="OPEN",
        asset_id=req.asset_id,
        assigned_to=req.assigned_to or actor["username"],
        root_cause_status="HYPOTHESIS",
        created_at=now,
        updated_at=now,
    )
    db.add(inc)
    db.flush()
    for ev_id in req.event_ids:
        db.add(IncidentEvent(incident_id=inc_id, event_id=ev_id))
    record_audit(
        db,
        actor=actor["username"],
        role_name=actor["role"],
        action="CREATE_INCIDENT",
        resource_type="incident",
        resource_id=inc_id,
        site_id=req.site_id,
    )
    db.commit()
    return {"incident_id": inc_id, "status": "OPEN", "created_at": now.isoformat()}


@router.patch("/incidents/{incident_id}")
def update_incident(
    incident_id: str,
    req: IncidentUpdate,
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "create:incidents")
    existing = db.get(Incident, incident_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    require_site_access(db, actor, existing.site_id)

    now = datetime.now(timezone.utc)
    if req.status is not None:
        existing.status = req.status
    if req.assigned_to is not None:
        existing.assigned_to = req.assigned_to
    if req.summary is not None:
        existing.summary = req.summary
    if req.root_cause_status is not None:
        existing.root_cause_status = req.root_cause_status
    if req.confirmed_root_cause is not None:
        existing.confirmed_root_cause = req.confirmed_root_cause
    existing.updated_at = now
    record_audit(
        db,
        actor=actor["username"],
        role_name=actor["role"],
        action="UPDATE_INCIDENT",
        resource_type="incident",
        resource_id=incident_id,
        details={"status": existing.status, "root_cause_status": existing.root_cause_status},
        site_id=existing.site_id,
    )
    db.commit()
    return {
        "incident_id": incident_id,
        "status": existing.status,
        "root_cause_status": existing.root_cause_status,
        "updated_at": now.isoformat(),
    }


@router.post("/simulations/what-if")
def run_what_if(
    req: WhatIfSimulationRequest,
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, req.site_id)
    return run_what_if_simulation(
        site_id=req.site_id,
        suppress_chattering_window_minutes=req.suppress_chattering_window_minutes,
        min_on_delay_seconds=req.min_on_delay_seconds,
        exclude_tags=req.exclude_tags,
        group_by_asset=req.group_by_asset,
        response_strategy=req.response_strategy,
        hours=req.hours,
    )
