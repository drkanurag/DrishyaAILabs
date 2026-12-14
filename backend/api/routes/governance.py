"""Industrial governance routes: master alarm DB, philosophy, SOPs, shelving, change proposals, notifications, connectors."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.core.database import current_site, get_conn
from backend.core.security import get_current_actor, permission
from backend.services import governance as G
from backend.services.documents import citation_check, is_approved
from backend.services.notifications import CATEGORIES, route as route_notifications
from backend.services.shelving import validate_duration

router = APIRouter(prefix="/api/v1", tags=["governance"])


class MasterAlarmIn(BaseModel):
    tag_name: str = Field(min_length=1, max_length=128)
    description: str | None = None
    asset_id: str | None = None
    plant_area: str | None = None
    process_unit: str | None = None
    source_system: str | None = None
    cause: str | None = None
    consequence: str | None = None
    operator_response: str | None = None
    approved_priority: str = "MEDIUM"
    alarm_class: str | None = None
    sop_document_id: str | None = None
    response_time_minutes: int | None = None
    department: str | None = None
    owner: str | None = None
    review_date: str | None = None


@router.post("/master-alarms")
def create_master_alarm(body: MasterAlarmIn, actor=Depends(permission("write:all"))):
    site = current_site.get()
    with get_conn() as conn:
        return G.master_alarm_create(conn, site, actor, body.model_dump())


@router.get("/master-alarms")
def list_master_alarms(
    actor=Depends(get_current_actor),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    site = actor["site_id"]
    with get_conn() as conn:
        return {"items": G.master_alarm_list(conn, site, limit, offset)}


@router.post("/master-alarms/{master_alarm_id}/approve")
def approve_master_alarm(
    master_alarm_id: str,
    change_note: str | None = None,
    actor=Depends(permission("audit")),
):
    site = current_site.get()
    with get_conn() as conn:
        try:
            return G.master_alarm_approve(
                conn, site, actor, master_alarm_id, change_note
            )
        except ValueError as exc:
            raise HTTPException(404, str(exc))


class PhilosophyIn(BaseModel):
    config: dict[str, Any] = Field(default_factory=dict)
    change_note: str | None = None


@router.post("/philosophy")
def create_philosophy(body: PhilosophyIn, actor=Depends(permission("write:all"))):
    site = current_site.get()
    with get_conn() as conn:
        return G.philosophy_create(conn, site, actor, body.config, body.change_note)


@router.post("/philosophy/{philosophy_id}/approve")
def approve_philosophy(philosophy_id: str, actor=Depends(permission("audit"))):
    site = current_site.get()
    with get_conn() as conn:
        try:
            return G.philosophy_approve(conn, site, actor, philosophy_id)
        except ValueError as exc:
            raise HTTPException(404, str(exc))


@router.get("/philosophy/active")
def active_philosophy(actor=Depends(get_current_actor)):
    site = actor["site_id"]
    with get_conn() as conn:
        row = G.philosophy_active(conn, site)
        if not row:
            return {"philosophy": None}
        row["config"] = (
            json.loads(row["config"])
            if isinstance(row["config"], str)
            else row["config"]
        )
        return {"philosophy": row}


class SopIn(BaseModel):
    document_id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=3, max_length=255)
    doc_type: str = Field(min_length=1, max_length=64)
    version: str = Field(min_length=1, max_length=32)
    revision: str | None = None
    effective_from: str | None = None
    expires_at: str | None = None
    department: str | None = None
    equipment_ids: list[str] = Field(default_factory=list)
    tag_names: list[str] = Field(default_factory=list)
    storage_ref: str | None = None
    notes: str | None = None


@router.post("/sop-documents")
def create_sop(body: SopIn, actor=Depends(permission("write:all"))):
    site = current_site.get()
    with get_conn() as conn:
        return G.sop_create(conn, site, actor, body.model_dump())


@router.post("/sop-documents/{record_id}/approve")
def approve_sop(record_id: str, actor=Depends(permission("audit"))):
    site = current_site.get()
    with get_conn() as conn:
        return G.sop_approve(conn, site, actor, record_id)


@router.get("/sop-documents")
def list_sops(actor=Depends(get_current_actor), approved_only: bool = Query(False)):
    site = actor["site_id"]
    with get_conn() as conn:
        rows = G.sop_list(conn, site, approved_only=approved_only)
        for r in rows:
            r["equipment_ids"] = (
                json.loads(r["equipment_ids"])
                if isinstance(r["equipment_ids"], str)
                else r["equipment_ids"]
            )
            r["tag_names"] = (
                json.loads(r["tag_names"])
                if isinstance(r["tag_names"], str)
                else r["tag_names"]
            )
        return {"items": rows}


class CitationCheckIn(BaseModel):
    answer: str
    citations: list[dict[str, Any]] = Field(default_factory=list)


@router.post("/sop-documents/citation-check")
def citation_check_endpoint(body: CitationCheckIn, actor=Depends(get_current_actor)):
    site = actor["site_id"]
    with get_conn() as conn:
        rows = G.sop_list(conn, site, approved_only=True)
        for r in rows:
            r["equipment_ids"] = (
                json.loads(r["equipment_ids"])
                if isinstance(r["equipment_ids"], str)
                else r["equipment_ids"]
            )
            r["tag_names"] = (
                json.loads(r["tag_names"])
                if isinstance(r["tag_names"], str)
                else r["tag_names"]
            )
        approved = [r for r in rows if is_approved(r)]
        return citation_check(body.answer, body.citations, approved)


class ShelvingIn(BaseModel):
    tag_name: str = Field(min_length=1, max_length=128)
    reason: str = Field(min_length=3, max_length=2000)
    duration_minutes: int = Field(ge=1, le=1440)
    maintenance_ref: str | None = None
    incident_id: str | None = None


@router.post("/shelvings")
def request_shelving(body: ShelvingIn, actor=Depends(get_current_actor)):
    site = current_site.get()
    # default max duration from site philosophy if present, else 8 hours
    max_duration = 480
    with get_conn() as conn:
        active = G.philosophy_active(conn, site)
        if active:
            cfg = (
                json.loads(active["config"])
                if isinstance(active["config"], str)
                else active["config"]
            )
            max_duration = int(
                cfg.get("shelving", {}).get("max_duration_minutes", max_duration)
            )
        try:
            validate_duration(body.duration_minutes, max_duration)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        return G.shelving_request(conn, site, actor, body.model_dump(), max_duration)


@router.get("/shelvings")
def list_shelvings(actor=Depends(get_current_actor), status: str | None = Query(None)):
    site = actor["site_id"]
    with get_conn() as conn:
        G.expire_overdue(conn, site)
        rows = G.shelving_list(conn, site, status=status)
        for r in rows:
            r["review_history"] = (
                json.loads(r["review_history"])
                if isinstance(r["review_history"], str)
                else r["review_history"]
            )
        return {"items": rows}


@router.post("/shelvings/{shelving_id}/approve")
def approve_shelving(shelving_id: str, actor=Depends(permission("audit"))):
    site = current_site.get()
    with get_conn() as conn:
        return G.shelving_approve(conn, site, actor, shelving_id)


@router.post("/shelvings/{shelving_id}/revoke")
def revoke_shelving(
    shelving_id: str, reason: str | None = None, actor=Depends(permission("audit"))
):
    site = current_site.get()
    with get_conn() as conn:
        return G.shelving_revoke(conn, site, actor, shelving_id, reason)


@router.post("/shelvings/expire")
def expire_shelvings(actor=Depends(permission("audit"))):
    site = current_site.get()
    with get_conn() as conn:
        return {"expired": G.expire_overdue(conn, site)}


class ChangeProposalIn(BaseModel):
    tag_name: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=3, max_length=255)
    technical_reason: str = Field(min_length=3, max_length=4000)
    current_config: dict[str, Any] = Field(default_factory=dict)
    proposed_config: dict[str, Any] = Field(default_factory=dict)
    evidence: dict[str, Any] = Field(default_factory=dict)
    consequence_assessment: str | None = None
    safety_review: str | None = None
    process_review: str | None = None


@router.post("/change-proposals")
def create_change_proposal(
    body: ChangeProposalIn, actor=Depends(permission("propose:rationalization"))
):
    site = current_site.get()
    with get_conn() as conn:
        return G.change_proposal_create(conn, site, actor, body.model_dump())


@router.get("/change-proposals")
def list_change_proposals(actor=Depends(get_current_actor)):
    site = actor["site_id"]
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM alarm_change_proposals WHERE site_id=:p0 ORDER BY created_at DESC",
            (site,),
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            for f in ("current_config", "proposed_config", "evidence"):
                if isinstance(d.get(f), str):
                    d[f] = json.loads(d[f])
            out.append(d)
        return {"items": out}


@router.post("/change-proposals/{proposal_id}/decide")
def decide_change_proposal(
    proposal_id: str,
    status: str = Query(...),
    note: str | None = None,
    actor=Depends(permission("audit")),
):
    site = current_site.get()
    with get_conn() as conn:
        try:
            return G.change_proposal_decide(
                conn, site, actor, proposal_id, status, note
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc))


class NotificationRouteIn(BaseModel):
    category: str
    role_name: str | None = None
    area: str | None = None
    shift_name: str | None = None


@router.post("/notification-routes")
def create_notification_route(
    body: NotificationRouteIn, actor=Depends(permission("write:all"))
):
    if body.category not in CATEGORIES:
        raise HTTPException(422, "unknown category")
    site = current_site.get()
    with get_conn() as conn:
        return G.notification_route_create(conn, site, actor, body.model_dump())


@router.get("/notification-routes")
def list_notification_routes(actor=Depends(get_current_actor)):
    site = actor["site_id"]
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM notification_routes WHERE site_id=:p0 ORDER BY created_at DESC",
            (site,),
        ).fetchall()
        return {"items": [dict(r) for r in rows]}


class EnqueueIn(BaseModel):
    category: str
    entity_id: str
    recipient: str
    route_id: str | None = None


@router.post("/notifications/enqueue")
def enqueue_notification(body: EnqueueIn, actor=Depends(permission("write:all"))):
    if body.category not in CATEGORIES:
        raise HTTPException(422, "unknown category")
    site = current_site.get()
    with get_conn() as conn:
        return G.notification_enqueue(
            conn, site, body.category, body.entity_id, body.recipient, body.route_id
        )


@router.post("/notification-routes/test")
def test_routing(body: dict[str, Any], actor=Depends(get_current_actor)):
    site = actor["site_id"]
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM notification_routes WHERE site_id=:p0", (site,)
        ).fetchall()
        routes = [dict(r) for r in rows]
    return {
        "routes": route_notifications(
            body.get("category", "INFORMATIONAL"),
            routes,
            role=body.get("role"),
            area=body.get("area"),
            shift=body.get("shift"),
        )
    }


class ConnectorIn(BaseModel):
    connector_id: str | None = None
    kind: str
    name: str
    config: dict[str, Any] = Field(default_factory=dict)
    read_only: bool = True
    enabled: bool = False


@router.post("/connectors")
def upsert_connector(body: ConnectorIn, actor=Depends(permission("write:all"))):
    site = current_site.get()
    with get_conn() as conn:
        return G.connector_upsert(conn, site, actor, body.model_dump())


@router.get("/connectors")
def list_connectors(actor=Depends(get_current_actor)):
    site = actor["site_id"]
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM connector_configs WHERE site_id=:p0 ORDER BY created_at DESC",
            (site,),
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            if isinstance(d.get("config"), str):
                d["config"] = json.loads(d["config"])
            if isinstance(d.get("last_health"), str):
                d["last_health"] = json.loads(d["last_health"])
            out.append(d)
        return {"items": out}


@router.post("/connectors/{connector_id}/health")
def connector_health(
    connector_id: str, health: dict[str, Any], actor=Depends(permission("write:all"))
):
    site = current_site.get()
    with get_conn() as conn:
        G.connector_health_update(conn, site, connector_id, health)
    return {"status": "updated"}


class CorrelationReviewIn(BaseModel):
    window_start: str
    window_end: str
    event_ids: list[str] = Field(default_factory=list)
    notes: str | None = None
    hypotheses: dict[str, Any] = Field(default_factory=dict)


@router.post("/correlation-reviews")
def create_correlation_review(
    body: CorrelationReviewIn, actor=Depends(permission("audit"))
):
    site = current_site.get()
    with get_conn() as conn:
        return G.correlation_review_create(conn, site, actor, body.model_dump())
