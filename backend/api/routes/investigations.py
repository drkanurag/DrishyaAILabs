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
        evidence = {}
        for record in conn.execute(
            """SELECT e.investigation_id,e.source_id,e.citation FROM investigation_evidence e
            JOIN (SELECT investigation_id FROM investigations WHERE site_id=:p0 ORDER BY created_at DESC LIMIT :p1 OFFSET :p2) i
            ON e.investigation_id=i.investigation_id""",
            (site_id, limit, offset),
        ):
            evidence[(record["investigation_id"], record["source_id"])] = record[
                "citation"
            ]
    items = []
    for r in rows:
        d = dict(r)
        try:
            prior = json.loads(d.get("citations") or "[]")
            d["citations"] = [
                c
                for c in prior
                if isinstance(c, dict)
                and isinstance(c.get("source_id"), str)
                and json.loads(
                    evidence.get((d["investigation_id"], c["source_id"]), "null")
                )
                == c
            ]
            if len(d["citations"]) != len(prior) or (
                not prior
                and not d["answer"].startswith("Insufficient matching evidence")
            ):
                raise ValueError("Unverified history")
        except (TypeError, ValueError):
            d.update(
                citations=[],
                answer="Historical evidence unavailable. Run this investigation again.",
                confidence="LOW",
            )
        items.append(d)
    return {"items": items}
