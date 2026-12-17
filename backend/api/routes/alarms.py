"""Alarms, acknowledgement, and operational metrics routes."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from backend.core.database import current_site, get_conn, record_audit
from backend.core.security import (
    ROLE_PERMISSIONS,
    get_current_actor,
    require_permission,
    selected_site,
)
from backend.schemas.analytics import (
    BadActorsResponse,
    ChatteringResponse,
    FloodsResponse,
    OverviewResponse,
)
from backend.services.alarm_lifecycle import instance_for_event
from backend.services.analytics import (
    INSTANCE_PRIORITY,
    OPEN_INSTANCE_SCOPE,
    OPERATIONAL_MIN_REPETITIONS,
    OPERATIONAL_REPETITION_WINDOW_MINUTES,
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
                      (SELECT COUNT(*)
                         FROM alarm_instance_events current_membership
                         JOIN alarm_instances instance
                           ON instance.site_id=current_membership.site_id
                          AND instance.instance_id=current_membership.instance_id
                         JOIN alarm_instance_events repeat_membership
                           ON repeat_membership.site_id=instance.site_id
                          AND repeat_membership.instance_id=instance.instance_id
                         JOIN alarm_events repeat_event
                           ON repeat_event.site_id=repeat_membership.site_id
                          AND repeat_event.event_id=repeat_membership.event_id
                        WHERE current_membership.site_id=ae.site_id
                          AND current_membership.event_id=ae.event_id
                          AND repeat_event.state='ACTIVE'
                          AND repeat_event.event_id<>instance.activation_event_id
                      ) AS repeat_count
               FROM alarm_events ae
               WHERE ae.site_id = :p0
               ORDER BY ae.occurred_at DESC,ae.received_at DESC,ae.event_id DESC
               LIMIT :p1 OFFSET :p2""",
            (site_id, limit, offset),
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


class UnresolvedAlarm(BaseModel):
    alarm_id: str
    instance_id: str
    tag_name: str
    asset_id: str | None
    console_id: str | None
    alarm_type: str | None
    state: str
    priority: str
    message: str | None
    occurred_at: datetime
    acknowledged_by: str | None
    acknowledged_at: datetime | None
    provenance: str
    repeat_count: int


class UnresolvedAlarmPage(BaseModel):
    items: list[UnresolvedAlarm]
    limit: int
    offset: int
    next_offset: int | None
    total_unresolved: int
    total_critical: int
    total_unacknowledged: int


@router.get("/alarms/unresolved", response_model=UnresolvedAlarmPage)
def list_unresolved_alarms(
    site_id: str = Depends(selected_site),
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        counts = conn.execute(
            f"""SELECT COUNT(*) AS total_unresolved,
                      COUNT(CASE WHEN {INSTANCE_PRIORITY}='CRITICAL' THEN 1 END) AS total_critical,
                      COUNT(CASE WHEN ai.acknowledged_at IS NULL THEN 1 END) AS total_unacknowledged
                {OPEN_INSTANCE_SCOPE}""",
            (site_id, now),
        ).fetchone()
        rows = conn.execute(
            f"""SELECT ae.event_id AS alarm_id, ai.instance_id, ai.tag_name, ai.asset_id,
                      ai.console_id, ai.alarm_type, 'ACTIVE' AS state, {INSTANCE_PRIORITY} AS priority, ae.message,
                      ai.activated_at AS occurred_at, ai.acknowledged_by,
                      ai.acknowledged_at, ae.provenance,
                      (SELECT COUNT(*) FROM alarm_instance_events m
                        JOIN alarm_events e ON e.event_id=m.event_id AND e.site_id=m.site_id
                        WHERE m.site_id=ai.site_id AND m.instance_id=ai.instance_id
                          AND e.state='ACTIVE' AND e.event_id<>ai.activation_event_id) AS repeat_count
                {OPEN_INSTANCE_SCOPE}
                ORDER BY CASE {INSTANCE_PRIORITY} WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1
                             WHEN 'MEDIUM' THEN 2 WHEN 'LOW' THEN 3 ELSE 4 END,
                         CASE WHEN ai.acknowledged_at IS NULL THEN 0 ELSE 1 END,
                         ai.activated_at, ai.instance_id
                LIMIT :p2 OFFSET :p3""",
            (site_id, now, limit + 1, offset),
        ).fetchall()
    return {
        "items": [dict(row) for row in rows[:limit]],
        "limit": limit,
        "offset": offset,
        "next_offset": offset + limit if len(rows) > limit else None,
        **dict(counts),
    }


@router.get("/alarms/{alarm_id}")
def get_alarm(
    alarm_id: str, actor: dict[str, Any] = Depends(get_current_actor)
) -> dict[str, Any]:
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
            """SELECT ai.instance_id, ai.canonical_alarm_id, ai.activated_at,
                      ai.cleared_at, ai.acknowledged_at, ai.acknowledged_by
               FROM alarm_instance_events AS membership
               JOIN alarm_instances AS ai
                 ON ai.instance_id = membership.instance_id
                AND ai.site_id = membership.site_id
               WHERE membership.site_id=:p0 AND membership.event_id=:p1""",
            (current_site.get(), alarm_id),
        ).fetchone()
    payload = dict(activation) if activation else None
    if payload is not None:
        allowed = ROLE_PERMISSIONS.get(actor["role"], set())
        permitted = "write:all" in allowed or "acknowledge:alarms" in allowed
        payload["can_acknowledge"] = bool(
            permitted
            and payload["cleared_at"] is None
            and payload["acknowledged_at"] is None
        )
    return {
        "alarm": dict(row),
        "tag_metadata": dict(tag_info) if tag_info else None,
        "activation": payload,
        "incidents": [dict(i) for i in cases],
    }


@router.post("/alarms/{alarm_id}/acknowledge")
def acknowledge_alarm(
    alarm_id: str,
    actor: dict[str, Any] = Depends(get_current_actor),
) -> dict[str, Any]:
    require_permission(actor, "acknowledge:alarms")
    site = current_site.get()
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM alarm_events WHERE event_id = :p0 AND site_id = :p1",
            (alarm_id, site),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Alarm not found")
        # Only the activation instance that this exact event belongs to can be
        # acknowledged. There is no fallback to whatever is open now.
        activation = instance_for_event(conn, site, row)
        if not activation:
            raise HTTPException(
                409, "No activation instance is recorded for this event"
            )
        changed = conn.execute(
            "UPDATE alarm_instances SET acknowledged_at = :p0, acknowledged_by = :p1 WHERE instance_id = :p2 AND site_id = :p3 AND cleared_at IS NULL AND acknowledged_at IS NULL",
            (now, actor["username"], activation["instance_id"], site),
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
    site_id: str = Depends(selected_site),
    hours: int = Query(default=24, ge=1, le=720),
    min_repetitions: int = Query(default=OPERATIONAL_MIN_REPETITIONS, ge=1, le=1000),
) -> dict[str, Any]:
    df = _load_events_df(site_id=site_id, hours=hours)
    tags = compute_chattering_tags(df, min_repeats_30m=min_repetitions)
    return {
        "site_id": site_id,
        "chattering_tags": tags,
        "count": len(tags),
        "rule": {
            "window_minutes": OPERATIONAL_REPETITION_WINDOW_MINUTES,
            "min_repetitions": min_repetitions,
            "definition": "Operational cadence: repeat activations after the first, grouped by canonical alarm identity. Not the workbook's 60-second rule or an ML prediction.",
        },
    }


@router.get("/metrics/bad-actors", response_model=BadActorsResponse)
def metrics_bad_actors(
    site_id: str = Depends(selected_site), hours: int = Query(default=24, ge=1, le=720)
) -> dict[str, Any]:
    return {
        "site_id": site_id,
        "bad_actors": get_bad_actors(site_id=site_id, hours=hours),
    }
