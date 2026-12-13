"""Operator feedback and governance audit log routes."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query

from backend.core.database import get_conn, record_audit
from backend.core.security import get_current_actor, require_permission, selected_site
from backend.schemas.alarm import FeedbackCreate

router = APIRouter(prefix="/api/v1", tags=["feedback"])


@router.post("/feedback")
def submit_feedback(
    req: FeedbackCreate,
    actor: dict[str, Any] = Depends(get_current_actor),
) -> dict[str, Any]:
    require_permission(actor, "submit:feedback")
    fb_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO operator_feedback
               (feedback_id, site_id, target_type, target_id, feedback_category, notes, verified_outcome, submitted_by, created_at)
               VALUES (:p0, :p1, :p2, :p3, :p4, :p5, :p6, :p7, :p8)""",
            (
                fb_id,
                req.site_id,
                req.target_type,
                req.target_id,
                req.feedback_category,
                req.notes,
                False,
                actor["username"],
                now_iso,
            ),
        )
        record_audit(
            conn,
            actor=actor["username"],
            role_name=actor["role"],
            action="SUBMIT_FEEDBACK",
            resource_type="operator_feedback",
            resource_id=fb_id,
            details={"category": req.feedback_category, "target_id": req.target_id},
        )
    return {
        "feedback_id": fb_id,
        "status": "RECORDED",
        "verified_outcome": False,
        "note": "Feedback stored separately from event records; requires verification before retraining.",
    }


@router.get("/feedback")
def list_feedback(site_id: str = Depends(selected_site)) -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM operator_feedback WHERE site_id = :p0 ORDER BY created_at DESC LIMIT 50",
            (site_id,),
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.get("/audit-logs")
def list_audit_logs(
    actor=Depends(get_current_actor),
    offset: int = Query(0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    require_permission(actor, "audit")
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_logs WHERE site_id=:p0 AND (:p1='admin' OR actor=:p2) ORDER BY created_at DESC LIMIT :p3 OFFSET :p4",
            (actor["site_id"], actor["role"], actor["username"], limit, offset),
        ).fetchall()
    return {"items": [dict(r) for r in rows]}
