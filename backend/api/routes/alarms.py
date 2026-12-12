"""Alarms, acknowledgement, and operational metrics routes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.core.database import get_conn, record_audit
from backend.core.security import get_current_actor, require_permission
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
) -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT ae.event_id as alarm_id, ae.tag_name, ae.asset_id, ae.console_id,
                      ae.alarm_type, ae.state, ae.priority, ae.message, ae.occurred_at,
                      ae.acknowledged_by, ae.acknowledged_at, ae.provenance,
                      (SELECT COUNT(*) FROM alarm_events sub WHERE sub.site_id = ae.site_id AND sub.tag_name = ae.tag_name) as repeat_count
               FROM alarm_events ae
               WHERE ae.site_id = ?
               ORDER BY ae.occurred_at DESC
               LIMIT ?""",
            (site_id, limit),
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.get("/alarms/{alarm_id}")
def get_alarm(alarm_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM alarm_events WHERE event_id = ?", (alarm_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Alarm not found")
        tag_info = conn.execute("SELECT * FROM alarm_tags WHERE tag_name = ?", (row["tag_name"],)).fetchone()
    return {"alarm": dict(row), "tag_metadata": dict(tag_info) if tag_info else None}


@router.post("/alarms/{alarm_id}/acknowledge")
def acknowledge_alarm(
    alarm_id: str,
    actor: dict[str, Any] = Depends(get_current_actor),
) -> dict[str, Any]:
    require_permission(actor, "acknowledge:alarms")
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        row = conn.execute("SELECT event_id, tag_name FROM alarm_events WHERE event_id = ?", (alarm_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Alarm not found")
        conn.execute(
            "UPDATE alarm_events SET state = 'ACKNOWLEDGED', acknowledged_by = ?, acknowledged_at = ? WHERE event_id = ?",
            (actor["username"], now_iso, alarm_id),
        )
        record_audit(
            conn,
            actor=actor["username"],
            role_name=actor["role"],
            action="ACKNOWLEDGE_ALARM",
            resource_type="alarm_event",
            resource_id=alarm_id,
            details={"tag_name": row["tag_name"]},
        )
    return {"status": "ACKNOWLEDGED", "alarm_id": alarm_id, "acknowledged_by": actor["username"], "acknowledged_at": now_iso}


@router.get("/metrics/overview")
def metrics_overview(site_id: str = "sagd-demo-01", hours: int = Query(default=24, ge=1, le=720)) -> dict[str, Any]:
    return get_overview_metrics(site_id=site_id, hours=hours)


@router.get("/metrics/floods")
def metrics_floods(site_id: str = "sagd-demo-01", hours: int = Query(default=24, ge=1, le=720)) -> dict[str, Any]:
    df = _load_events_df(site_id=site_id, hours=hours)
    threshold = 5 if len(df) < 80 else 10
    windows = compute_flood_windows(df, threshold_per_10m=threshold)
    return {
        "site_id": site_id,
        "isa18_threshold_per_10m": threshold,
        "flood_windows": windows,
        "total_floods": len(windows),
    }


@router.get("/metrics/chattering")
def metrics_chattering(site_id: str = "sagd-demo-01", hours: int = Query(default=24, ge=1, le=720)) -> dict[str, Any]:
    df = _load_events_df(site_id=site_id, hours=hours)
    tags = compute_chattering_tags(df, min_repeats_30m=3)
    return {"site_id": site_id, "chattering_tags": tags, "count": len(tags)}


@router.get("/metrics/bad-actors")
def metrics_bad_actors(site_id: str = "sagd-demo-01", hours: int = Query(default=24, ge=1, le=720)) -> dict[str, Any]:
    return {"site_id": site_id, "bad_actors": get_bad_actors(site_id=site_id, hours=hours)}
