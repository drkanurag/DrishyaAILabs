"""Drishya AI Assistant routes (per-user private conversation history)."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Query

from backend.core.database import get_conn
from backend.core.security import get_current_actor, require_permission, selected_site
from backend.schemas.alarm import InvestigationRequest
from backend.services.copilot_service import get_assistant_status, investigate_question

router = APIRouter(prefix="/api/v1/investigations", tags=["investigations"])


@router.get("/status")
def assistant_status(actor: dict[str, Any] = Depends(get_current_actor)) -> dict[str, Any]:
    require_permission(actor, "ask:copilot")
    return get_assistant_status()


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
        user_id=actor.get("user_id"),
        context=req.context.model_dump() if req.context else None,
    )


@router.get("")
def list_investigations(
    site_id: str = Depends(selected_site),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    actor: dict[str, Any] = Depends(get_current_actor),
) -> dict[str, Any]:
    """Return ONLY the authenticated user's own conversation history at this site."""
    user_id = actor.get("user_id")
    username = actor["username"]
    with get_conn(site_id=site_id) as conn:
        rows = conn.execute(
            """SELECT * FROM investigations
               WHERE site_id = :p0
                 AND (user_id = :p1 OR (user_id IS NULL AND created_by = :p2))
               ORDER BY created_at DESC
               LIMIT :p3 OFFSET :p4""",
            (site_id, user_id, username, limit, offset),
        ).fetchall()
        evidence: dict[tuple[str, str], str] = {}
        if rows:
            for record in conn.execute(
                """SELECT e.investigation_id, e.source_id, e.citation
                   FROM investigation_evidence e
                   JOIN (
                     SELECT investigation_id FROM investigations
                     WHERE site_id=:p0
                       AND (user_id = :p1 OR (user_id IS NULL AND created_by = :p2))
                     ORDER BY created_at DESC LIMIT :p3 OFFSET :p4
                   ) i ON e.investigation_id=i.investigation_id""",
                (site_id, user_id, username, limit, offset),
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
            if len(d["citations"]) != len(prior):
                raise ValueError("Unverified history")
            structured = (
                json.loads(d["structured_payload"])
                if d.get("structured_payload")
                else None
            )
            if isinstance(structured, dict):
                d.update(
                    {
                        "status": structured.get("status", d.get("response_status") or "ANSWERED"),
                        "summary": structured.get("summary", d["answer"]),
                        "verified_findings": structured.get("verified_findings", []),
                        "suggested_review_steps": structured.get("suggested_review_steps", []),
                        "limitations": structured.get("limitations", []),
                        "related_dashboard_section": structured.get("related_dashboard_section"),
                        "provider_mode": structured.get("provider_mode", d.get("provider_mode") or "LOCAL_EVIDENCE"),
                    }
                )
        except (TypeError, ValueError):
            d.update(
                citations=[],
                answer="Historical evidence unavailable. Run this question again.",
                confidence="LOW",
                status="INSUFFICIENT_EVIDENCE",
            )
        items.append(d)
    return {"items": items}


@router.delete("")
def clear_my_investigations(
    site_id: str = Depends(selected_site),
    actor: dict[str, Any] = Depends(get_current_actor),
) -> dict[str, Any]:
    """Delete ONLY the authenticated user's own conversation history at this site."""
    user_id = actor.get("user_id")
    username = actor["username"]
    with get_conn(site_id=site_id) as conn:
        ids = [
            r["investigation_id"]
            for r in conn.execute(
                """SELECT investigation_id FROM investigations
                   WHERE site_id=:p0
                     AND (user_id = :p1 OR (user_id IS NULL AND created_by = :p2))""",
                (site_id, user_id, username),
            ).fetchall()
        ]
        for inv_id in ids:
            conn.execute(
                "DELETE FROM investigation_evidence WHERE investigation_id=:p0",
                (inv_id,),
            )
        deleted = conn.execute(
            """DELETE FROM investigations
               WHERE site_id=:p0
                 AND (user_id = :p1 OR (user_id IS NULL AND created_by = :p2))""",
            (site_id, user_id, username),
        )
    return {"deleted": int(deleted.rowcount or 0)}
