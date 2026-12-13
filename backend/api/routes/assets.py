"""Plant Memory Graph & Asset registry routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.core.database import current_site, get_conn
from backend.core.security import selected_site
from backend.services.analytics import unresolved_alarms

router = APIRouter(prefix="/api/v1/assets", tags=["assets"])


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
            "SELECT tag_name, asset_id, alarm_type, default_priority, sop_reference FROM alarm_tags WHERE site_id = :p0",
            (site_id,),
        ).fetchall()
        incidents = conn.execute(
            "SELECT incident_id, title, severity, status, asset_id FROM incidents WHERE site_id = :p0 ORDER BY created_at DESC LIMIT 50",
            (site_id,),
        ).fetchall()

    active = unresolved_alarms(site_id)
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
        alarms = [e for e in active if e["asset_id"] == aid]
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
                    related_cases=[dict(r) for r in incidents if r["asset_id"] == aid],
                    maintenance="No maintenance source configured",
                    tags=[t["tag_name"] for t in tags if t["asset_id"] == aid],
                    incidents=[r["title"] for r in incidents if r["asset_id"] == aid],
                    relationships=[
                        dict(r)
                        for r in rels
                        if aid in (r["target_asset_id"], r["source_asset_id"])
                    ],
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
        tid = f"tag:{t['tag_name']}"
        nodes.append(
            {"id": tid, "type": "tag", "label": t["tag_name"], "data": dict(t)}
        )
        if t["asset_id"]:
            edges.append(
                {
                    "id": f"e-tag-{t['tag_name']}",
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
