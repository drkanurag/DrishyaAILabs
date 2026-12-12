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

from backend.core.database import get_conn, record_audit
from backend.core.security import get_current_actor, require_permission
from backend.schemas.alarm import RationalizationCreate, RationalizationReview
from backend.services.analytics import build_shift_report

router = APIRouter(prefix="/api/v1", tags=["reports"])


@router.get("/reports/shift")
def get_shift_report(
    site_id: str = "sagd-demo-01",
    shift_name: str = "Day Shift (06:00-14:00)",
    hours: int = Query(default=8, ge=1, le=72),
) -> dict[str, Any]:
    return build_shift_report(site_id=site_id, shift_name=shift_name, hours=hours)


@router.get("/reports/shift/export")
def export_shift_report_csv(
    site_id: str = "sagd-demo-01",
    shift_name: str = "Day Shift (06:00-14:00)",
    hours: int = Query(default=8, ge=1, le=72),
) -> Response:
    report = build_shift_report(site_id=site_id, shift_name=shift_name, hours=hours)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Section", "Tag/Title", "Asset", "Priority/Severity", "Detail", "Timestamp"])
    for ev in report["major_alarm_events"]:
        writer.writerow(["MAJOR_ALARM", ev["tag_name"], ev.get("asset_id"), ev.get("priority"), ev.get("message"), ev.get("occurred_at")])
    for tag in report["repeated_tags"]:
        writer.writerow(["BAD_ACTOR", tag["tag_name"], tag.get("asset_id"), tag.get("occurrences"), f"{tag.get('volume_pct')}% volume", report["period_end"]])
    for inc in report["incidents_requiring_followup"]:
        writer.writerow(["INCIDENT", inc["title"], inc.get("asset_id"), inc.get("severity"), inc.get("status"), inc.get("created_at")])

    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="drishya_shift_report_{site_id}.csv"'},
    )


@router.get("/rationalization")
def list_rationalization_requests(site_id: str = "sagd-demo-01") -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM rationalization_requests WHERE site_id = ? ORDER BY created_at DESC",
            (site_id,),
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
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PENDING_REVIEW', ?, ?)""",
            (req_id, req.site_id, req.tag_name, req.current_priority, req.proposed_priority, req.justification, req.impact_analysis, actor["username"], json.dumps(history), now_iso),
        )
        record_audit(conn, actor=actor["username"], role_name=actor["role"], action="PROPOSE_RATIONALIZATION", resource_type="rationalization", resource_id=req_id)
    return {"request_id": req_id, "status": "PENDING_REVIEW", "note": "Changes are never automatically pushed to DCS/PLC."}


@router.patch("/rationalization/{request_id}")
def review_rationalization_request(
    request_id: str,
    review: RationalizationReview,
    actor: dict[str, Any] = Depends(get_current_actor),
) -> dict[str, Any]:
    require_permission(actor, "approve:rationalization")
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM rationalization_requests WHERE request_id = ?", (request_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Rationalization request not found")
        history = json.loads(row["revision_history"] or "[]")
        history.append({"timestamp": now_iso, "actor": actor["username"], "action": review.status, "note": review.review_note})
        conn.execute(
            "UPDATE rationalization_requests SET status = ?, revision_history = ? WHERE request_id = ?",
            (review.status, json.dumps(history), request_id),
        )
        record_audit(conn, actor=actor["username"], role_name=actor["role"], action="REVIEW_RATIONALIZATION", resource_type="rationalization", resource_id=request_id, details={"status": review.status})
    return {"request_id": request_id, "status": review.status}
