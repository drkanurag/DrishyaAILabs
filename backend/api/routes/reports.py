"""Shift handover reports (JSON/CSV) and Alarm Rationalization workspace routes."""

from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from backend.core.database import current_site, get_conn, record_audit
from backend.core.security import get_current_actor, require_permission, selected_site
from backend.schemas.alarm import RationalizationCreate, RationalizationReview
from backend.services.analytics import build_shift_report

router = APIRouter(prefix="/api/v1", tags=["reports"])


@router.get("/reports/shift")
def get_shift_report(
    site_id: str = Depends(selected_site),
    shift_name: str = "Day Shift (06:00-14:00)",
    hours: int = Query(default=8, ge=1, le=72),
) -> dict[str, Any]:
    return build_shift_report(site_id=site_id, shift_name=shift_name, hours=hours)


@router.get("/reports/shift/export")
def export_shift_report_csv(
    site_id: str = Depends(selected_site),
    shift_name: str = "Day Shift (06:00-14:00)",
    hours: int = Query(default=8, ge=1, le=72),
) -> Response:
    report = build_shift_report(site_id=site_id, shift_name=shift_name, hours=hours)
    buf = io.StringIO()
    raw = csv.writer(buf)

    class SafeCSV:
        def writerow(self, values):
            raw.writerow(
                [
                    "'" + v
                    if isinstance(v, str)
                    and v.lstrip().startswith(("=", "+", "-", "@"))
                    else v
                    for v in values
                ]
            )

    writer = SafeCSV()
    writer.writerow(
        ["Section", "Tag/Title", "Asset", "Priority/Severity", "Detail", "Timestamp"]
    )
    for ev in report["major_alarm_events"]:
        writer.writerow(
            [
                "MAJOR_ALARM",
                ev["tag_name"],
                ev.get("asset_id"),
                ev.get("priority"),
                ev.get("message"),
                ev.get("occurred_at"),
            ]
        )
    for tag in report["repeated_tags"]:
        writer.writerow(
            [
                "BAD_ACTOR",
                tag["tag_name"],
                tag.get("asset_id"),
                tag.get("occurrences"),
                f"{tag.get('volume_pct')}% volume",
                report["period_end"],
            ]
        )
    for inc in report["incidents_requiring_followup"]:
        writer.writerow(
            [
                "INCIDENT",
                inc["title"],
                inc.get("asset_id"),
                inc.get("severity"),
                inc.get("status"),
                inc.get("created_at"),
            ]
        )

    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="drishya_shift_report_{site_id}.csv"'
        },
    )


@router.get("/rationalization")
def list_rationalization_requests(
    site_id: str = Depends(selected_site),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM rationalization_requests WHERE site_id = :p0 ORDER BY created_at DESC LIMIT :p1 OFFSET :p2",
            (site_id, limit, offset),
        ).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        try:
            d["revision_history"] = json.loads(d.get("revision_history") or "[]")
        except Exception:
            d["revision_history"] = []
        items.append(d)
    return {"items": items}


@router.post("/rationalization")
def create_rationalization_request(
    req: RationalizationCreate,
    actor: dict[str, Any] = Depends(get_current_actor),
) -> dict[str, Any]:
    require_permission(actor, "propose:rationalization")
    req_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()
    history = [{"timestamp": now_iso, "actor": actor["username"], "action": "PROPOSED"}]
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO rationalization_requests
               (request_id, site_id, tag_name, current_priority, proposed_priority, justification, impact_analysis, engineer, status, revision_history, created_at)
               VALUES (:p0, :p1, :p2, :p3, :p4, :p5, :p6, :p7, 'PENDING_REVIEW', :p8, :p9)""",
            (
                req_id,
                req.site_id,
                req.tag_name,
                req.current_priority,
                req.proposed_priority,
                req.justification,
                req.impact_analysis,
                actor["username"],
                json.dumps(history),
                now_iso,
            ),
        )
        from backend.services.ingestion import notify
        from backend.services.notifications import notification_key

        notify(
            conn,
            req.site_id,
            "APPROVAL",
            "Review requested · " + req.tag_name,
            dedup_key=notification_key(req.site_id, "APPROVAL", req_id),
        )
        record_audit(
            conn,
            actor=actor["username"],
            role_name=actor["role"],
            action="PROPOSE_RATIONALIZATION",
            resource_type="rationalization",
            resource_id=req_id,
        )
    return {
        "request_id": req_id,
        "status": "PENDING_REVIEW",
        "note": "Changes are never automatically pushed to DCS/PLC.",
    }


@router.patch("/rationalization/{request_id}")
def review_rationalization_request(
    request_id: str,
    review: RationalizationReview,
    actor: dict[str, Any] = Depends(get_current_actor),
) -> dict[str, Any]:
    require_permission(actor, "approve:rationalization")
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM rationalization_requests WHERE request_id = :p0 AND site_id = :p1",
            (request_id, current_site.get()),
        ).fetchone()
        if not row:
            raise HTTPException(
                status_code=404, detail="Rationalization request not found"
            )
        if row["engineer"] == actor["username"]:
            raise HTTPException(409, "An independent reviewer is required")
        if review.status not in {
            "PENDING_REVIEW": {"APPROVED", "REJECTED"},
            "APPROVED": {"IMPLEMENTED_MANUALLY"},
        }.get(row["status"], set()):
            raise HTTPException(409, "Invalid review transition")
        history = json.loads(row["revision_history"] or "[]")
        history.append(
            {
                "timestamp": now_iso,
                "actor": actor["username"],
                "action": review.status,
                "note": review.review_note,
            }
        )
        changed = conn.execute(
            "UPDATE rationalization_requests SET status = :p0, revision_history = :p1 WHERE request_id = :p2 AND site_id = :p3 AND status=:p4",
            (
                review.status,
                json.dumps(history),
                request_id,
                current_site.get(),
                row["status"],
            ),
        )
        if not changed.rowcount:
            raise HTTPException(409, "Review already updated")
        record_audit(
            conn,
            actor=actor["username"],
            role_name=actor["role"],
            action="REVIEW_RATIONALIZATION",
            resource_type="rationalization",
            resource_id=request_id,
            details={"status": review.status},
        )
    return {"request_id": request_id, "status": review.status}
