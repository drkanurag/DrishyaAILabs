"""Plant Memory Graph & Asset registry routes."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from backend.core.database import current_site, get_conn
from backend.core.security import selected_site
from backend.services.analytics import unresolved_alarms

router = APIRouter(prefix="/api/v1/assets", tags=["assets"])


class TwinAsset(BaseModel):
    asset_id: str
    unit_id: str | None
    name: str
    asset_type: str | None
    criticality: str | None
    active_count: int
    unacknowledged_count: int
    critical_count: int
    high_count: int


class TwinRelation(BaseModel):
    relationship_id: str
    source_asset_id: str
    target_asset_id: str
    relationship_type: str
    provenance: str | None


class TwinSnapshot(BaseModel):
    site_id: str
    environment: str
    generated_at: str
    source: str
    total: int
    limit: int
    offset: int
    assets: list[TwinAsset]
    relationships: list[TwinRelation]
    relationships_truncated: bool = False


@router.get("")
def list_assets(site_id: str = Depends(selected_site)) -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT a.asset_id, a.site_id, a.unit_id, a.name, a.asset_type, a.criticality, a.metadata,
                      pu.name as unit_name, pu.console_id
               FROM assets a
               LEFT JOIN process_units pu ON a.unit_id = pu.unit_id AND a.site_id=pu.site_id
               WHERE a.site_id = :p0""",
            (site_id,),
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.get("/twin", response_model=TwinSnapshot)
def get_twin_snapshot(
    site_id: str = Depends(selected_site),
    unit_id: str | None = Query(None, max_length=128),
    limit: int = Query(24, ge=1, le=48),
    offset: int = Query(0, ge=0),
) -> TwinSnapshot:
    unit_filter = (unit_id or "").strip() or None
    with get_conn(site_id=site_id) as db:
        site_row = db.execute(
            "SELECT environment FROM sites WHERE site_id=:p0",
            (site_id,),
        ).fetchone()
        if site_row is None:
            raise HTTPException(status_code=404, detail="Site not found")
        total = db.execute(
            """SELECT COUNT(*) AS n FROM assets
               WHERE site_id=:p0
                 AND (CAST(:p1 AS VARCHAR) IS NULL OR unit_id=:p1)""",
            (site_id, unit_filter),
        ).fetchone()["n"]
        rows = db.execute(
            """WITH page_assets AS (
                   SELECT asset_id, unit_id, name, asset_type, criticality
                   FROM assets
                   WHERE site_id=:p0
                     AND (CAST(:p1 AS VARCHAR) IS NULL OR unit_id=:p1)
                   ORDER BY COALESCE(unit_id,''), asset_id
                   LIMIT :p2 OFFSET :p3
               ), counts AS (
                   SELECT ai.asset_id,
                       COUNT(*) AS active_count,
                       SUM(CASE WHEN ai.acknowledged_at IS NULL THEN 1 ELSE 0 END)
                           AS unacknowledged_count,
                       SUM(CASE WHEN UPPER(TRIM(COALESCE(
                               NULLIF(TRIM(ai.effective_priority), ''),
                               NULLIF(TRIM(ae.priority), ''),
                               'UNKNOWN'
                           )))='CRITICAL'
                           THEN 1 ELSE 0 END) AS critical_count,
                       SUM(CASE WHEN UPPER(TRIM(COALESCE(
                               NULLIF(TRIM(ai.effective_priority), ''),
                               NULLIF(TRIM(ae.priority), ''),
                               'UNKNOWN'
                           )))='HIGH'
                           THEN 1 ELSE 0 END) AS high_count
                   FROM alarm_instances ai
                   JOIN alarm_events ae
                     ON ae.site_id=ai.site_id
                    AND ae.event_id=ai.activation_event_id
                   JOIN page_assets pa ON pa.asset_id=ai.asset_id
                   WHERE ai.site_id=:p0 AND ai.cleared_at IS NULL
                   GROUP BY ai.asset_id
               )
               SELECT pa.*, COALESCE(c.active_count,0) AS active_count,
                   COALESCE(c.unacknowledged_count,0) AS unacknowledged_count,
                   COALESCE(c.critical_count,0) AS critical_count,
                   COALESCE(c.high_count,0) AS high_count
               FROM page_assets pa
               LEFT JOIN counts c ON c.asset_id=pa.asset_id
               ORDER BY COALESCE(pa.unit_id,''), pa.asset_id""",
            (site_id, unit_filter, limit, offset),
        ).fetchall()
        rel_rows = db.execute(
            """WITH page_assets AS (
                   SELECT asset_id FROM assets
                   WHERE site_id=:p0
                     AND (CAST(:p1 AS VARCHAR) IS NULL OR unit_id=:p1)
                   ORDER BY COALESCE(unit_id,''), asset_id
                   LIMIT :p2 OFFSET :p3
               )
               SELECT r.relationship_id, r.source_asset_id, r.target_asset_id,
                      r.relationship_type, r.provenance
               FROM asset_relationships r
               JOIN page_assets s ON s.asset_id=r.source_asset_id
               JOIN page_assets t ON t.asset_id=r.target_asset_id
               WHERE r.site_id=:p0
               ORDER BY r.relationship_id
               LIMIT 501""",
            (site_id, unit_filter, limit, offset),
        ).fetchall()

    relationships_truncated = len(rel_rows) > 500
    return TwinSnapshot(
        site_id=site_id,
        environment=site_row["environment"],
        generated_at=datetime.now(timezone.utc).isoformat(),
        source="OPERATIONAL_ACTIVATION_PROJECTION",
        total=int(total),
        limit=limit,
        offset=offset,
        assets=[TwinAsset(**dict(r)) for r in rows],
        relationships=[TwinRelation(**dict(r)) for r in rel_rows[:500]],
        relationships_truncated=relationships_truncated,
    )


def _graph_tag_id(
    canonical_alarm_id: str | None, tag_name: str, asset_id: str | None
) -> str:
    identity = canonical_alarm_id or f"{asset_id or ''}\x1f{tag_name}"
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    return f"tag:{digest}"


@router.get("/graph")
def get_plant_memory_graph(site_id: str = Depends(selected_site)) -> dict[str, Any]:
    """Return React Flow-ready nodes and edges connecting site, units, assets, tags, incidents, and SOPs."""
    with get_conn() as conn:
        site = conn.execute(
            "SELECT site_id, name, environment FROM sites WHERE site_id = :p0",
            (site_id,),
        ).fetchone()
        units = conn.execute(
            "SELECT unit_id, name, console_id FROM process_units WHERE site_id = :p0",
            (site_id,),
        ).fetchall()
        assets = conn.execute(
            "SELECT asset_id, unit_id, name, asset_type, criticality FROM assets WHERE site_id = :p0",
            (site_id,),
        ).fetchall()
        rels = conn.execute(
            "SELECT relationship_id, source_asset_id, target_asset_id, relationship_type, provenance FROM asset_relationships WHERE site_id = :p0",
            (site_id,),
        ).fetchall()
        tags = conn.execute(
            """SELECT canonical_alarm_id, tag_name, asset_id, console_id,
                      alarm_type, default_priority, sop_reference
               FROM alarm_tags WHERE site_id = :p0""",
            (site_id,),
        ).fetchall()
        incidents = conn.execute(
            "SELECT incident_id, title, severity, status, asset_id FROM incidents WHERE site_id = :p0 ORDER BY created_at DESC LIMIT 50",
            (site_id,),
        ).fetchall()

    active = unresolved_alarms(site_id)
    alarms_by_asset: dict[str, list[dict[str, Any]]] = {}
    for alarm in active:
        alarm_asset_id = alarm.get("asset_id")
        if alarm_asset_id:
            alarms_by_asset.setdefault(str(alarm_asset_id), []).append(alarm)
    incidents_by_asset: dict[str, list[dict[str, Any]]] = {}
    tags_by_asset: dict[str, list[dict[str, Any]]] = {}
    relations_by_asset: dict[str, list[dict[str, Any]]] = {}
    for incident in incidents:
        incident_asset_id = incident["asset_id"]
        if incident_asset_id:
            incidents_by_asset.setdefault(str(incident_asset_id), []).append(
                dict(incident)
            )
    for tag in tags:
        tag_asset_id = tag["asset_id"]
        if tag_asset_id:
            tags_by_asset.setdefault(str(tag_asset_id), []).append(dict(tag))
    for relation in rels:
        relation_dict = dict(relation)
        for endpoint in (
            relation["source_asset_id"],
            relation["target_asset_id"],
        ):
            relations_by_asset.setdefault(str(endpoint), []).append(relation_dict)
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []

    if site:
        nodes.append(
            {
                "id": f"site:{site['site_id']}",
                "type": "plant",
                "label": site["name"],
                "data": dict(site),
            }
        )

    for u in units:
        uid = f"unit:{u['unit_id']}"
        nodes.append({"id": uid, "type": "unit", "label": u["name"], "data": dict(u)})
        if site:
            edges.append(
                {
                    "id": f"e-site-{u['unit_id']}",
                    "source": f"site:{site['site_id']}",
                    "target": uid,
                    "label": "CONTAINS",
                }
            )

    for a in assets:
        aid = a["asset_id"]
        alarms = alarms_by_asset.get(str(aid), [])
        asset_incidents = incidents_by_asset.get(str(aid), [])
        asset_tags = tags_by_asset.get(str(aid), [])
        asset_relations = relations_by_asset.get(str(aid), [])
        nodes.append(
            {
                "id": aid,
                "type": "asset",
                "label": a["name"] + " · " + str(len(alarms)) + " active",
                "data": dict(
                    a,
                    alarms=alarms,
                    priority_alarms=sum(
                        e["priority"] in {"HIGH", "CRITICAL"} for e in alarms
                    ),
                    related_cases=asset_incidents,
                    maintenance="No maintenance source configured",
                    tags=[tag["tag_name"] for tag in asset_tags],
                    incidents=[incident["title"] for incident in asset_incidents],
                    relationships=asset_relations,
                ),
            }
        )
        if a["unit_id"]:
            edges.append(
                {
                    "id": f"e-unit-{aid}",
                    "source": f"unit:{a['unit_id']}",
                    "target": aid,
                    "label": "HOUSES",
                }
            )

    for r in rels:
        edges.append(
            {
                "id": r["relationship_id"],
                "source": r["source_asset_id"],
                "target": r["target_asset_id"],
                "label": r["relationship_type"],
                "provenance": r["provenance"],
            }
        )

    for t in tags:
        tid = _graph_tag_id(t["canonical_alarm_id"], t["tag_name"], t["asset_id"])
        nodes.append(
            {"id": tid, "type": "tag", "label": t["tag_name"], "data": dict(t)}
        )
        if t["asset_id"]:
            edges.append(
                {
                    "id": f"e-{tid}",
                    "source": t["asset_id"],
                    "target": tid,
                    "label": "MONITORS",
                }
            )

    for inc in incidents:
        iid = f"inc:{inc['incident_id']}"
        nodes.append(
            {"id": iid, "type": "incident", "label": inc["title"], "data": dict(inc)}
        )
        if inc["asset_id"]:
            edges.append(
                {
                    "id": f"e-inc-{inc['incident_id']}",
                    "source": inc["asset_id"],
                    "target": iid,
                    "label": "EXPERIENCED",
                }
            )

    return {"site_id": site_id, "nodes": nodes, "edges": edges}


@router.get("/{asset_id}/relationships")
def get_asset_relationships(
    asset_id: str, hours: int = Query(24, ge=1, le=720)
) -> dict[str, Any]:
    with get_conn() as conn:
        asset = conn.execute(
            "SELECT * FROM assets WHERE asset_id = :p0 AND site_id = :p1",
            (asset_id, current_site.get()),
        ).fetchone()
        if not asset:
            raise HTTPException(status_code=404, detail="Asset not found")
        rels = conn.execute(
            "SELECT * FROM asset_relationships WHERE (source_asset_id = :p0 OR target_asset_id = :p1) AND site_id = :p2",
            (asset_id, asset_id, current_site.get()),
        ).fetchall()
        tags = conn.execute(
            "SELECT * FROM alarm_tags WHERE asset_id = :p0 AND site_id = :p1",
            (asset_id, current_site.get()),
        ).fetchall()
        incidents = conn.execute(
            "SELECT * FROM incidents WHERE asset_id = :p0 AND site_id = :p1 ORDER BY created_at DESC LIMIT 50",
            (asset_id, current_site.get()),
        ).fetchall()
        end = datetime.now(timezone.utc)
        # A single first observation per registered neighbor. The order is descriptive only.
        first = {
            r["asset_id"]: dict(r)
            for r in conn.execute(
                """
        WITH neighbors AS (
            SELECT asset_id FROM assets WHERE site_id=:p0 AND asset_id=:p1
            UNION SELECT source_asset_id FROM asset_relationships WHERE site_id=:p0 AND target_asset_id=:p1
            UNION SELECT target_asset_id FROM asset_relationships WHERE site_id=:p0 AND source_asset_id=:p1
        ), ranked AS (
            SELECT e.asset_id,e.tag_name,e.event_id,e.occurred_at,
                   ROW_NUMBER() OVER(PARTITION BY e.asset_id ORDER BY e.occurred_at,e.received_at,e.event_id) AS rn
            FROM alarm_events e JOIN neighbors n ON e.asset_id=n.asset_id
            JOIN assets a ON a.site_id=e.site_id AND a.asset_id=e.asset_id
            WHERE e.site_id=:p0 AND e.occurred_at BETWEEN :p2 AND :p3 AND e.state='ACTIVE'
        ) SELECT asset_id,tag_name,event_id,occurred_at FROM ranked WHERE rn=1""",
                (
                    current_site.get(),
                    asset_id,
                    (end - timedelta(hours=hours)).isoformat(),
                    end.isoformat(),
                ),
            )
        }
    comparisons = []
    for rel in rels:
        src = first.get(rel["source_asset_id"])
        dst = first.get(rel["target_asset_id"])
        lag = None
        if src and dst:
            lag = (
                datetime.fromisoformat(dst["occurred_at"])
                - datetime.fromisoformat(src["occurred_at"])
            ).total_seconds()
        comparisons.append(
            dict(
                source=rel["source_asset_id"],
                target=rel["target_asset_id"],
                relationship=rel["relationship_type"],
                source_event=src,
                target_event=dst,
                lag_seconds=lag,
            )
        )
    return {
        "first_activations": comparisons,
        "hours": hours,
        "asset": dict(asset),
        "relationships": [dict(r) for r in rels],
        "alarm_tags": [dict(t) for t in tags],
        "incidents": [dict(i) for i in incidents],
    }
