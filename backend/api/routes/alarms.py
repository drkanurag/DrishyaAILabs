"""Alarms, acknowledgement, and operational metrics routes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.core.database import current_site, get_conn, record_audit
from backend.core.security import get_current_actor, require_permission, selected_site
from backend.schemas.analytics import (
    BadActorsResponse,
    ChatteringResponse,
    FloodsResponse,
    OverviewResponse,
)
from backend.services.alarm_lifecycle import instance_for_event
from backend.services.analytics import (
    _load_events_df,
    compute_chattering_tags,
    compute_flood_windows,
    get_bad_actors,
    get_overview_metrics,
    policies,
)

router = APIRouter(prefix="/api/v1", tags=["alarms"])


@router.get("/alarms")
def list_alarms(
    site_id: str = Depends(selected_site),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT ae.event_id as alarm_id, ae.tag_name, ae.asset_id, ae.console_id,
                      ae.alarm_type, ae.state, ae.priority, ae.message, ae.occurred_at,
                      ae.acknowledged_by, ae.acknowledged_at, ae.provenance,
                      (SELECT CASE WHEN COUNT(*)>0 THEN COUNT(*)-1 ELSE 0 END FROM alarm_events sub WHERE sub.site_id=ae.site_id AND sub.tag_name=ae.tag_name AND sub.state='ACTIVE' AND sub.occurred_at<=ae.occurred_at) as repeat_count
               FROM alarm_events ae
               WHERE ae.site_id = :p0
               ORDER BY ae.occurred_at DESC,ae.received_at DESC,ae.event_id DESC
               LIMIT :p1 OFFSET :p2""",
            (site_id, limit, offset),
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.get("/alarms/{alarm_id}")
def get_alarm(alarm_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM alarm_events WHERE event_id = :p0 AND site_id = :p1",
            (alarm_id, current_site.get()),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Alarm not found")
        tag_info = conn.execute(
            "SELECT * FROM alarm_tags WHERE tag_name = :p0 AND site_id = :p1",
            (row["tag_name"], current_site.get()),
        ).fetchone()
        cases = conn.execute(
            """SELECT i.incident_id,i.title,i.status FROM incident_events ie
            JOIN incidents i ON i.incident_id=ie.incident_id
            WHERE i.site_id=:p0 AND ie.event_id=:p1 ORDER BY i.created_at DESC LIMIT 25""",
            (current_site.get(), alarm_id),
        ).fetchall()
        activation = conn.execute(
            """SELECT instance_id, canonical_alarm_id, activated_at, cleared_at,
                      acknowledged_at, acknowledged_by
               FROM alarm_instances WHERE site_id=:p0 AND activation_event_id=:p1""",
            (current_site.get(), alarm_id),
        ).fetchone()
    return {
        "alarm": dict(row),
        "tag_metadata": dict(tag_info) if tag_info else None,
        "activation": dict(activation) if activation else None,
        "incidents": [dict(i) for i in cases],
    }


@router.post("/alarms/{alarm_id}/acknowledge")
def acknowledge_alarm(
    alarm_id: str,
    actor: dict[str, Any] = Depends(get_current_actor),
) -> dict[str, Any]:
    require_permission(actor, "acknowledge:alarms")
    site = current_site.get()
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM alarm_events WHERE event_id = :p0 AND site_id = :p1",
            (alarm_id, site),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Alarm not found")
        # Only the activation instance opened by this event can be acknowledged.
        activation = instance_for_event(conn, site, row)
        if not activation:
            raise HTTPException(409, "Only an uncleared activation can be acknowledged")
        changed = conn.execute(
            "UPDATE alarm_instances SET acknowledged_at = :p0, acknowledged_by = :p1 WHERE instance_id = :p2 AND site_id = :p3 AND cleared_at IS NULL AND acknowledged_at IS NULL",
            (now_iso, actor["username"], activation["instance_id"], site),
        )
        if not changed.rowcount:
            raise HTTPException(
                409, "Only an unacknowledged, uncleared activation can be acknowledged"
            )
        conn.execute(
            "UPDATE alarm_events SET acknowledged_by = :p0, acknowledged_at = :p1 WHERE event_id = :p2 AND site_id = :p3 AND acknowledged_at IS NULL",
            (
                actor["username"],
                now_iso,
                activation["activation_event_id"],
                site,
            ),
        )
        record_audit(
            conn,
            actor=actor["username"],
            role_name=actor["role"],
            action="ACKNOWLEDGE_ALARM",
            resource_type="alarm_activation",
            resource_id=activation["instance_id"],
            details={
                "tag_name": row["tag_name"],
                "activation_event_id": activation["activation_event_id"],
                "canonical_alarm_id": activation["canonical_alarm_id"],
            },
        )
    return {
        "status": "ACKNOWLEDGED",
        "alarm_id": alarm_id,
        "activation_instance_id": activation["instance_id"],
        "acknowledged_by": actor["username"],
        "acknowledged_at": now_iso,
    }


@router.get("/metrics/overview", response_model=OverviewResponse)
def metrics_overview(
    site_id: str = Depends(selected_site), hours: int = Query(default=24, ge=1, le=720)
) -> dict[str, Any]:
    return get_overview_metrics(site_id=site_id, hours=hours)


@router.get("/metrics/floods", response_model=FloodsResponse)
def metrics_floods(
    site_id: str = Depends(selected_site), hours: int = Query(default=24, ge=1, le=720)
) -> dict[str, Any]:
    df = _load_events_df(site_id=site_id, hours=hours)
    config = policies(site_id)
    threshold = config.get("*", (10, 5))[0]
    windows = compute_flood_windows(df, configuration=config)
    return {
        "site_id": site_id,
        "isa18_threshold_per_10m": threshold,
        "flood_windows": windows,
        "total_floods": len(windows),
    }


@router.get("/metrics/chattering", response_model=ChatteringResponse)
def metrics_chattering(
    site_id: str = Depends(selected_site), hours: int = Query(default=24, ge=1, le=720)
) -> dict[str, Any]:
    df = _load_events_df(site_id=site_id, hours=hours)
    tags = compute_chattering_tags(df, min_repeats_30m=2)
    return {"site_id": site_id, "chattering_tags": tags, "count": len(tags)}


@router.get("/metrics/bad-actors", response_model=BadActorsResponse)
def metrics_bad_actors(
    site_id: str = Depends(selected_site), hours: int = Query(default=24, ge=1, le=720)
) -> dict[str, Any]:
    return {
        "site_id": site_id,
        "bad_actors": get_bad_actors(site_id=site_id, hours=hours),
    }
