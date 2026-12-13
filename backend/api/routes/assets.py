"""Plant Memory Graph, Digital Twin asset intelligence, and Asset registry routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.core.database import get_db
from backend.core.models import (
    AlarmEvent,
    AlarmTag,
    Asset,
    AssetRelationship,
    Incident,
    ProcessUnit,
    Site,
)
from backend.core.security import get_current_actor, require_permission, require_site_access
from backend.services.prediction_service import predict_chattering_for_tag

router = APIRouter(prefix="/api/v1/assets", tags=["assets"])


@router.get("")
def list_assets(
    site_id: str = "sagd-demo-01",
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    assets = db.execute(select(Asset).where(Asset.site_id == site_id)).scalars().all()
    units = {u.unit_id: u for u in db.execute(select(ProcessUnit).where(ProcessUnit.site_id == site_id)).scalars().all()}
    items = []
    for a in assets:
        u = units.get(a.unit_id) if a.unit_id else None
        items.append(
            {
                "asset_id": a.asset_id,
                "site_id": a.site_id,
                "unit_id": a.unit_id,
                "name": a.name,
                "asset_type": a.asset_type,
                "criticality": a.criticality,
                "description": a.description,
                "metadata": a.metadata_json,
                "unit_name": u.name if u else None,
                "console_id": u.console_id if u else None,
            }
        )
    return {"items": items}


@router.get("/graph")
def get_plant_memory_graph(
    site_id: str = "sagd-demo-01",
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return React Flow-ready nodes and edges with active alarm overlays for Plant Memory Graph & Digital Twin."""
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)

    site = db.get(Site, site_id)
    units = db.execute(select(ProcessUnit).where(ProcessUnit.site_id == site_id)).scalars().all()
    assets = db.execute(select(Asset).where(Asset.site_id == site_id)).scalars().all()
    rels = db.execute(select(AssetRelationship).where(AssetRelationship.site_id == site_id)).scalars().all()
    tags = db.execute(select(AlarmTag).where(AlarmTag.site_id == site_id)).scalars().all()
    incidents = db.execute(select(Incident).where(Incident.site_id == site_id).limit(15)).scalars().all()
    active_events = (
        db.execute(select(AlarmEvent).where(AlarmEvent.site_id == site_id, AlarmEvent.state == "ACTIVE"))
        .scalars()
        .all()
    )

    active_by_asset: dict[str, int] = {}
    for ev in active_events:
        if ev.asset_id:
            active_by_asset[ev.asset_id] = active_by_asset.get(ev.asset_id, 0) + 1

    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []

    if site:
        nodes.append(
            {
                "id": f"site:{site.site_id}",
                "type": "plant",
                "label": site.name,
                "data": {"site_id": site.site_id, "name": site.name, "environment": site.environment},
            }
        )

    for u in units:
        uid = f"unit:{u.unit_id}"
        nodes.append(
            {
                "id": uid,
                "type": "unit",
                "label": u.name,
                "data": {"unit_id": u.unit_id, "name": u.name, "console_id": u.console_id},
            }
        )
        if site:
            edges.append({"id": f"e-site-{u.unit_id}", "source": f"site:{site.site_id}", "target": uid, "label": "CONTAINS"})

    for a in assets:
        aid = a.asset_id
        nodes.append(
            {
                "id": aid,
                "type": "asset",
                "label": a.name,
                "data": {
                    "asset_id": a.asset_id,
                    "unit_id": a.unit_id,
                    "name": a.name,
                    "asset_type": a.asset_type,
                    "criticality": a.criticality,
                    "active_alarms": active_by_asset.get(aid, 0),
                },
            }
        )
        if a.unit_id:
            edges.append({"id": f"e-unit-{aid}", "source": f"unit:{a.unit_id}", "target": aid, "label": "HOUSES"})

    for r in rels:
        edges.append(
            {
                "id": r.relationship_id,
                "source": r.source_asset_id,
                "target": r.target_asset_id,
                "label": r.relationship_type,
                "provenance": r.provenance,
            }
        )

    for t in tags:
        tid = f"tag:{t.tag_name}"
        nodes.append(
            {
                "id": tid,
                "type": "tag",
                "label": t.tag_name,
                "data": {
                    "tag_name": t.tag_name,
                    "asset_id": t.asset_id,
                    "alarm_type": t.alarm_type,
                    "default_priority": t.default_priority,
                    "sop_reference": t.sop_reference,
                },
            }
        )
        if t.asset_id:
            edges.append({"id": f"e-tag-{t.tag_name}", "source": t.asset_id, "target": tid, "label": "MONITORS"})

    for inc in incidents:
        iid = f"inc:{inc.incident_id}"
        nodes.append(
            {
                "id": iid,
                "type": "incident",
                "label": inc.title,
                "data": {
                    "incident_id": inc.incident_id,
                    "title": inc.title,
                    "severity": inc.severity,
                    "status": inc.status,
                    "asset_id": inc.asset_id,
                },
            }
        )
        if inc.asset_id:
            edges.append({"id": f"e-inc-{inc.incident_id}", "source": inc.asset_id, "target": iid, "label": "EXPERIENCED"})

    return {"site_id": site_id, "nodes": nodes, "edges": edges}


@router.get("/{asset_id}/intelligence")
@router.get("/{asset_id}/relationships")
def get_asset_intelligence(
    asset_id: str,
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Complete Digital Twin asset intelligence panel: registry metadata, active/historical alarms, incidents, dependencies, and predictions."""
    require_permission(actor, "read:all")
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found")
    require_site_access(db, actor, asset.site_id)

    rels = (
        db.execute(
            select(AssetRelationship).where(
                or_(AssetRelationship.source_asset_id == asset_id, AssetRelationship.target_asset_id == asset_id)
            )
        )
        .scalars()
        .all()
    )
    tags = db.execute(select(AlarmTag).where(AlarmTag.asset_id == asset_id)).scalars().all()
    incidents = (
        db.execute(select(Incident).where(Incident.asset_id == asset_id).order_by(Incident.created_at.desc()))
        .scalars()
        .all()
    )
    recent_alarms = (
        db.execute(
            select(AlarmEvent)
            .where(AlarmEvent.asset_id == asset_id)
            .order_by(AlarmEvent.occurred_at.desc())
            .limit(25)
        )
        .scalars()
        .all()
    )

    predictions = []
    for t in tags[:3]:
        predictions.append(
            predict_chattering_for_tag(
                site_id=asset.site_id,
                tag_name=t.tag_name,
                asset_id=asset.asset_id,
                console_id=t.console_id,
            )
        )

    return {
        "asset": {
            "asset_id": asset.asset_id,
            "site_id": asset.site_id,
            "unit_id": asset.unit_id,
            "name": asset.name,
            "asset_type": asset.asset_type,
            "criticality": asset.criticality,
            "description": asset.description,
            "metadata": asset.metadata_json,
        },
        "relationships": [
            {
                "relationship_id": r.relationship_id,
                "source_asset_id": r.source_asset_id,
                "target_asset_id": r.target_asset_id,
                "relationship_type": r.relationship_type,
                "direction": r.direction,
                "provenance": r.provenance,
            }
            for r in rels
        ],
        "tags": [
            {
                "tag_name": t.tag_name,
                "alarm_type": t.alarm_type,
                "default_priority": t.default_priority,
                "description": t.description,
                "sop_reference": t.sop_reference,
            }
            for t in tags
        ],
        "current_alarms": [
            {
                "event_id": ev.event_id,
                "tag_name": ev.tag_name,
                "priority": ev.priority,
                "state": ev.state,
                "message": ev.message,
                "occurred_at": ev.occurred_at.isoformat(),
            }
            for ev in recent_alarms
            if ev.state == "ACTIVE"
        ],
        "historical_alarms": [
            {
                "event_id": ev.event_id,
                "tag_name": ev.tag_name,
                "priority": ev.priority,
                "state": ev.state,
                "message": ev.message,
                "occurred_at": ev.occurred_at.isoformat(),
            }
            for ev in recent_alarms
        ],
        "incidents": [
            {
                "incident_id": i.incident_id,
                "title": i.title,
                "severity": i.severity,
                "status": i.status,
                "root_cause_status": i.root_cause_status,
                "created_at": i.created_at.isoformat(),
            }
            for i in incidents
        ],
        "predictions": predictions,
    }
