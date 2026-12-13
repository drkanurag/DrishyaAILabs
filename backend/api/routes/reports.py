"""Shift handover reports (JSON/CSV + approval), and Alarm Rationalization governance routes."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.database import get_db, record_audit
from backend.core.models import RationalizationRequest, ShiftReport
from backend.core.security import get_current_actor, require_permission, require_site_access
from backend.schemas.alarm import RationalizationCreate, RationalizationReview, ShiftHandoverApproveRequest
from backend.services.analytics import generate_shift_report

router = APIRouter(prefix="/api/v1", tags=["reports"])


@router.get("/reports/shift")
def get_shift_report(
    site_id: str = "sagd-demo-01",
    shift_name: str = "Day Shift (06:00-14:00)",
    hours: int = Query(default=8, ge=1, le=72),
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    return generate_shift_report(site_id=site_id, shift_name=shift_name, hours=hours)


@router.post("/reports/shift/approve")
def approve_shift_handover(
    req: ShiftHandoverApproveRequest,
    site_id: str = "sagd-demo-01",
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "approve:handover")
    require_site_access(db, actor, site_id)
    now = datetime.now(timezone.utc)
    payload = generate_shift_report(site_id=site_id, shift_name=req.shift_name, hours=req.hours)
    report_id = req.report_id or f"shr-{uuid.uuid4().hex[:10]}"
    existing = db.get(ShiftReport, report_id)
    if existing is None:
        existing = ShiftReport(
            report_id=report_id,
            site_id=site_id,
            shift_name=req.shift_name,
            summary_payload=payload,
            status="APPROVED",
            generated_by=actor["username"],
            approved_by=actor["username"],
            approved_at=now,
            created_at=now,
        )
        db.add(existing)
    else:
        existing.status = "APPROVED"
        existing.approved_by = actor["username"]
        existing.approved_at = now
        existing.summary_payload = payload

    record_audit(
        db,
        actor=actor["username"],
        role_name=actor["role"],
        action="APPROVE_SHIFT_HANDOVER",
        resource_type="shift_report",
        resource_id=report_id,
        details={"shift_name": req.shift_name, "note": req.approval_note},
        site_id=site_id,
    )
    db.commit()
    return {
        "report_id": report_id,
        "site_id": site_id,
        "status": "APPROVED",
        "approved_by": actor["username"],
        "approved_at": now.isoformat(),
    }


@router.get("/reports/shift/history")
def list_shift_reports(
    site_id: str = "sagd-demo-01",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    total = int(db.execute(select(func.count()).select_from(ShiftReport).where(ShiftReport.site_id == site_id)).scalar() or 0)
    rows = (
        db.execute(
            select(ShiftReport)
            .where(ShiftReport.site_id == site_id)
            .order_by(ShiftReport.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return {
        "total": total,
        "items": [
            {
                "report_id": r.report_id,
                "shift_name": r.shift_name,
                "status": r.status,
                "generated_by": r.generated_by,
                "approved_by": r.approved_by,
                "approved_at": r.approved_at.isoformat() if r.approved_at else None,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }


@router.get("/reports/shift/export")
def export_shift_report_csv(
    site_id: str = "sagd-demo-01",
    shift_name: str = "Day Shift (06:00-14:00)",
    hours: int = Query(default=8, ge=1, le=72),
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> Response:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    report = generate_shift_report(site_id=site_id, shift_name=shift_name, hours=hours)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Section", "Tag/Title", "Asset", "Priority/Severity", "Detail", "Timestamp"])
    for ev in report["critical_unresolved_alarms"]:
        writer.writerow(["CRITICAL_UNRESOLVED", ev["tag_name"], ev.get("asset_id"), "CRITICAL", ev.get("message"), ev.get("occurred_at")])
    for tag in report["top_bad_actors"]:
        writer.writerow(["BAD_ACTOR", tag["tag_name"], tag.get("asset_id"), tag.get("occurrences"), f"{tag.get('volume_pct')}% volume", report["generated_at"]])
    for inc in report["recent_incidents"]:
        writer.writerow(["INCIDENT", inc["title"], inc.get("asset_id"), inc.get("severity"), inc.get("status"), report["generated_at"]])

    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="drishya_shift_report_{site_id}.csv"'},
    )


@router.get("/rationalization")
def list_rationalization_requests(
    site_id: str = "sagd-demo-01",
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    rows = (
        db.execute(
            select(RationalizationRequest)
            .where(RationalizationRequest.site_id == site_id)
            .order_by(RationalizationRequest.created_at.desc())
        )
        .scalars()
        .all()
    )
    items = [
        {
            "request_id": r.request_id,
            "site_id": r.site_id,
            "tag_name": r.tag_name,
            "current_priority": r.current_priority,
            "proposed_priority": r.proposed_priority,
            "justification": r.justification,
            "impact_analysis": r.impact_analysis,
            "supporting_evidence": r.supporting_evidence,
            "status": r.status,
            "implementation_status": r.implementation_status,
            "revision": r.revision,
            "submitted_by": r.submitted_by,
            "reviewed_by": r.reviewed_by,
            "review_note": r.review_note,
            "created_at": r.created_at.isoformat(),
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    ]
    return {"items": items}


@router.post("/rationalization")
def create_rationalization_request(
    req: RationalizationCreate,
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "propose:rationalization")
    require_site_access(db, actor, req.site_id)
    req_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    item = RationalizationRequest(
        request_id=req_id,
        site_id=req.site_id,
        tag_name=req.tag_name,
        current_priority=req.current_priority,
        proposed_priority=req.proposed_priority,
        justification=req.justification,
        impact_analysis=req.impact_analysis,
        supporting_evidence=[{"timestamp": now.isoformat(), "actor": actor["username"], "action": "PROPOSED"}],
        status="PENDING_REVIEW",
        implementation_status="NOT_APPLIED",
        revision=1,
        submitted_by=actor["username"],
        created_at=now,
        updated_at=now,
    )
    db.add(item)
    record_audit(
        db,
        actor=actor["username"],
        role_name=actor["role"],
        action="PROPOSE_RATIONALIZATION",
        resource_type="rationalization",
        resource_id=req_id,
        site_id=req.site_id,
    )
    db.commit()
    return {"request_id": req_id, "status": "PENDING_REVIEW", "note": "Changes are never automatically pushed to DCS/PLC."}


@router.patch("/rationalization/{request_id}")
def review_rationalization_request(
    request_id: str,
    review: RationalizationReview,
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "approve:rationalization")
    existing = db.get(RationalizationRequest, request_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Rationalization request not found")
    require_site_access(db, actor, existing.site_id)

    now = datetime.now(timezone.utc)
    history = list(existing.supporting_evidence or [])
    history.append(
        {"timestamp": now.isoformat(), "actor": actor["username"], "action": review.status, "note": review.review_note}
    )
    existing.status = review.status
    existing.reviewed_by = actor["username"]
    existing.review_note = review.review_note
    existing.supporting_evidence = history
    existing.revision = int(existing.revision) + 1
    existing.updated_at = now
    record_audit(
        db,
        actor=actor["username"],
        role_name=actor["role"],
        action="REVIEW_RATIONALIZATION",
        resource_type="rationalization",
        resource_id=request_id,
        details={"status": review.status},
        site_id=existing.site_id,
    )
    db.commit()
    return {"request_id": request_id, "status": review.status, "reviewed_by": actor["username"]}
