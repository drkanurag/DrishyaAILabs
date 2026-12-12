"""Drishya AI Copilot investigation routes."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Query

from backend.core.database import get_conn
from backend.core.security import get_current_actor, require_permission, selected_site
from backend.schemas.alarm import InvestigationRequest
from backend.services.copilot_service import investigate_question

router = APIRouter(prefix="/api/v1/investigations", tags=["investigations"])


@router.post("")
def create_investigation(
    req: InvestigationRequest,
    actor: dict[str, Any] = Depends(get_current_actor),
) -> dict[str, Any]:
    require_permission(actor, "ask:copilot")
    return investigate_question(
        site_id=req.site_id,
        question=req.question,
        actor=actor["username"],
        role_name=actor["role"],
    )


@router.get("")
def list_investigations(
    site_id: str = Depends(selected_site),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM investigations WHERE site_id = :p0 ORDER BY created_at DESC LIMIT :p1 OFFSET :p2",
            (site_id, limit, offset),
        ).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        try:
            d["citations"] = json.loads(d.get("citations") or "[]")
        except Exception:
            d["citations"] = []
        items.append(d)
    return {"items": items}
