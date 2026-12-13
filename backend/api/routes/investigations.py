"""Drishya AI Copilot RAG investigation routes with pagination and site isolation."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.database import get_db
from backend.core.models import Investigation
from backend.core.security import get_current_actor, require_permission, require_site_access
from backend.schemas.alarm import InvestigationRequest
from backend.services.copilot_service import investigate_question

router = APIRouter(prefix="/api/v1/investigations", tags=["investigations"])


@router.post("")
def create_investigation(
    req: InvestigationRequest,
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "ask:copilot")
    require_site_access(db, actor, req.site_id)
    return investigate_question(
        site_id=req.site_id,
        question=req.question,
        actor=actor["username"],
        role_name=actor["role"],
        incident_id=req.incident_id,
    )


@router.get("")
def list_investigations(
    site_id: str = "sagd-demo-01",
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    total = int(
        db.execute(select(func.count()).select_from(Investigation).where(Investigation.site_id == site_id)).scalar() or 0
    )
    rows = (
        db.execute(
            select(Investigation)
            .where(Investigation.site_id == site_id)
            .order_by(Investigation.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        .scalars()
        .all()
    )
    items = [
        {
            "investigation_id": r.investigation_id,
            "site_id": r.site_id,
            "incident_id": r.incident_id,
            "question": r.question,
            "answer": r.answer,
            "confidence": r.confidence,
            "status": r.status,
            "citations": r.citations,
            "recommended_actions": r.recommended_actions,
            "hypotheses": r.hypotheses,
            "created_by": r.created_by,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]
    return {"total": total, "limit": limit, "offset": offset, "items": items}
