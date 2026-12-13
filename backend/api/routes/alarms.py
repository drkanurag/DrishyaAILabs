"""Alarms, acknowledgement, and operational metrics routes using SQLAlchemy 2.0 and site isolation."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.database import get_db, record_audit
from backend.core.models import AlarmEvent, AlarmTag, Site
from backend.core.security import get_current_actor, require_permission, require_site_access
from backend.services.analytics import (
    _load_events_df,
    compute_chattering_tags,
    compute_flood_windows,
    get_bad_actors,
    get_overview_metrics,
)

router = APIRouter(prefix="/api/v1", tags=["alarms"])


@router.get("/alarms")
def list_alarms(
    site_id: str = "sagd-demo-01",
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)

    total = int(
        db.execute(select(func.count()).select_from(AlarmEvent).where(AlarmEvent.site_id == site_id)).scalar() or 0
    )
    rows = (
        db.execute(
            select(AlarmEvent)
            .where(AlarmEvent.site_id == site_id)
            .order_by(AlarmEvent.occurred_at.desc())
            .offset(offset)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    tag_counts = dict(
        db.execute(
            select(AlarmEvent.tag_name, func.count())
            .where(AlarmEvent.site_id == site_id)
            .group_by(AlarmEvent.tag_name)
        ).all()
    )
    items = [
        {
            "alarm_id": r.event_id,
            "tag_name": r.tag_name,
            "asset_id": r.asset_id,
            "console_id": r.console_id,
            "alarm_type": r.alarm_type,
            "state": r.state,
            "priority": r.priority,
            "message": r.message,
            "occurred_at": r.occurred_at.isoformat(),
            "acknowledged_by": r.acknowledged_by,
            "acknowledged_at": r.acknowledged_at.isoformat() if r.acknowledged_at else None,
            "provenance": r.provenance,
            "repeat_count": int(tag_counts.get(r.tag_name, 1)),
        }
        for r in rows
    ]
    return {"total": total, "limit": limit, "offset": offset, "items": items}


@router.get("/alarms/{alarm_id}")
def get_alarm(
    alarm_id: str,
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    row = db.get(AlarmEvent, alarm_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Alarm not found")
    require_site_access(db, actor, row.site_id)
    tag_info = db.get(AlarmTag, row.tag_name)
    return {
        "alarm": {
            "event_id": row.event_id,
            "site_id": row.site_id,
            "tag_name": row.tag_name,
            "asset_id": row.asset_id,
            "console_id": row.console_id,
            "alarm_type": row.alarm_type,
            "state": row.state,
            "priority": row.priority,
            "message": row.message,
            "occurred_at": row.occurred_at.isoformat(),
            "acknowledged_by": row.acknowledged_by,
            "acknowledged_at": row.acknowledged_at.isoformat() if row.acknowledged_at else None,
            "provenance": row.provenance,
        },
        "tag_metadata": (
            {
                "tag_name": tag_info.tag_name,
                "asset_id": tag_info.asset_id,
                "console_id": tag_info.console_id,
                "alarm_type": tag_info.alarm_type,
                "default_priority": tag_info.default_priority,
                "description": tag_info.description,
                "sop_reference": tag_info.sop_reference,
            }
            if tag_info
            else None
        ),
    }


@router.post("/alarms/{alarm_id}/acknowledge")
def acknowledge_alarm(
    alarm_id: str,
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "acknowledge:alarms")
    row = db.get(AlarmEvent, alarm_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Alarm not found")
    require_site_access(db, actor, row.site_id)

    now = datetime.now(timezone.utc)
    row.state = "ACKNOWLEDGED"
    row.acknowledged_by = actor["username"]
    row.acknowledged_at = now
    record_audit(
        db,
        actor=actor["username"],
        role_name=actor["role"],
        action="ACKNOWLEDGE_ALARM",
        resource_type="alarm_event",
        resource_id=alarm_id,
        details={"tag_name": row.tag_name},
        site_id=row.site_id,
    )
    db.commit()
    return {
        "status": "ACKNOWLEDGED",
        "alarm_id": alarm_id,
        "acknowledged_by": actor["username"],
        "acknowledged_at": now.isoformat(),
    }


@router.get("/metrics/overview")
def metrics_overview(
    site_id: str = "sagd-demo-01",
    hours: int = Query(default=24, ge=1, le=720),
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    return get_overview_metrics(site_id=site_id, hours=hours)


@router.get("/metrics/floods")
def metrics_floods(
    site_id: str = "sagd-demo-01",
    hours: int = Query(default=24, ge=1, le=720),
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    site = db.get(Site, site_id)
    entry_thr = int(site.flood_entry_threshold) if site else 10
    exit_thr = int(site.flood_exit_threshold) if site else 5
    df = _load_events_df(site_id=site_id, hours=hours, db=db)
    windows = compute_flood_windows(df, entry_threshold=entry_thr, exit_threshold=exit_thr)
    return {
        "site_id": site_id,
        "isa18_threshold_per_10m": entry_thr,
        "exit_threshold_per_10m": exit_thr,
        "flood_windows": windows,
        "total_floods": len(windows),
    }


@router.get("/metrics/chattering")
def metrics_chattering(
    site_id: str = "sagd-demo-01",
    hours: int = Query(default=24, ge=1, le=720),
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    site = db.get(Site, site_id)
    min_rep = int(site.chattering_min_repeats_30m) if site else 3
    df = _load_events_df(site_id=site_id, hours=hours, db=db)
    items = compute_chattering_tags(df, min_repeats_30m=min_rep)
    return {"site_id": site_id, "min_repeats_30m": min_rep, "chattering_tags": items, "count": len(items)}


@router.get("/metrics/bad-actors")
def metrics_bad_actors(
    site_id: str = "sagd-demo-01",
    hours: int = Query(default=24, ge=1, le=720),
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    return {"site_id": site_id, "window_hours": hours, "bad_actors": get_bad_actors(site_id=site_id, hours=hours)}
