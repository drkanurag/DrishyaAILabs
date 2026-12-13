"""Operator feedback and immutable governance audit log routes with pagination."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.database import get_db, record_audit
from backend.core.models import AuditLog, OperatorFeedback
from backend.core.security import get_current_actor, require_permission, require_roles, require_site_access
from backend.schemas.alarm import FeedbackCreate

router = APIRouter(prefix="/api/v1", tags=["feedback"])


@router.post("/feedback")
def submit_feedback(
    req: FeedbackCreate,
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "submit:feedback")
    require_site_access(db, actor, req.site_id)
    fb_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    db.add(
        OperatorFeedback(
            feedback_id=fb_id,
            site_id=req.site_id,
            target_type=req.target_type,
            target_id=req.target_id,
            feedback_category=req.feedback_category,
            notes=req.notes,
            verified_outcome=False,
            submitted_by=actor["username"],
            created_at=now,
        )
    )
    record_audit(
        db,
        actor=actor["username"],
        role_name=actor["role"],
        action="SUBMIT_FEEDBACK",
        resource_type="operator_feedback",
        resource_id=fb_id,
        details={"category": req.feedback_category, "target_id": req.target_id},
        site_id=req.site_id,
    )
    db.commit()
    return {
        "feedback_id": fb_id,
        "status": "RECORDED",
        "verified_outcome": False,
        "note": "Feedback stored separately from event records; requires verification before retraining.",
    }


@router.get("/feedback")
def list_feedback(
    site_id: str = "sagd-demo-01",
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    total = int(
        db.execute(select(func.count()).select_from(OperatorFeedback).where(OperatorFeedback.site_id == site_id)).scalar()
        or 0
    )
    rows = (
        db.execute(
            select(OperatorFeedback)
            .where(OperatorFeedback.site_id == site_id)
            .order_by(OperatorFeedback.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [
            {
                "feedback_id": r.feedback_id,
                "site_id": r.site_id,
                "target_type": r.target_type,
                "target_id": r.target_id,
                "feedback_category": r.feedback_category,
                "notes": r.notes,
                "verified_outcome": r.verified_outcome,
                "submitted_by": r.submitted_by,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: dict[str, Any] = Depends(require_roles("engineer", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    total = int(db.execute(select(func.count()).select_from(AuditLog)).scalar() or 0)
    rows = (
        db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).offset(offset).limit(limit))
        .scalars()
        .all()
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "requested_by": actor["username"],
        "items": [
            {
                "audit_id": r.audit_id,
                "site_id": r.site_id,
                "actor": r.actor,
                "role_name": r.role_name,
                "action": r.action,
                "resource_type": r.resource_type,
                "resource_id": r.resource_id,
                "details": r.details,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }
