"""Evidence-backed Drishya AI Copilot (RAG over SOPs, asset graph, events, and incidents)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from backend.core.database import get_conn, record_audit
from backend.services.analytics import compute_chattering_tags, get_bad_actors, get_overview_metrics


def investigate_question(
    site_id: str,
    question: str,
    actor: str = "operator",
    role_name: str = "operator",
) -> dict[str, Any]:
    """Retrieve plant records, SOPs, and incidents before synthesizing a grounded response."""
    q_lower = question.lower()
    overview = get_overview_metrics(site_id=site_id, hours=24)
    bad_actors = get_bad_actors(site_id=site_id, hours=24)

    with get_conn() as conn:
        tags = [
            dict(r)
            for r in conn.execute(
                "SELECT tag_name, asset_id, console_id, alarm_type, default_priority, description, sop_reference FROM alarm_tags WHERE site_id = ?",
                (site_id,),
            ).fetchall()
        ]
        incidents = [
            dict(r)
            for r in conn.execute(
                "SELECT incident_id, title, summary, severity, status, asset_id, created_at FROM incidents WHERE site_id = ? ORDER BY created_at DESC LIMIT 10",
                (site_id,),
            ).fetchall()
        ]
        rels = [
            dict(r)
            for r in conn.execute(
                "SELECT source_asset_id, target_asset_id, relationship_type FROM asset_relationships WHERE site_id = ?",
                (site_id,),
            ).fetchall()
        ]
        recent_events = [
            dict(r)
            for r in conn.execute(
                "SELECT event_id, tag_name, asset_id, priority, state, message, occurred_at FROM alarm_events WHERE site_id = ? ORDER BY occurred_at DESC LIMIT 25",
                (site_id,),
            ).fetchall()
        ]

    citations: list[dict[str, str]] = []
    relevant_assets: set[str] = set()
    relevant_alarms: list[str] = []

    # Match tags/assets mentioned in question or top bad actors
    matched_tags = [
        t for t in tags
        if t["tag_name"].lower() in q_lower or (t["asset_id"] and t["asset_id"].lower() in q_lower)
    ]
    if not matched_tags and bad_actors:
        top_tag_names = {b["tag_name"] for b in bad_actors[:2]}
        matched_tags = [t for t in tags if t["tag_name"] in top_tag_names]

    for t in matched_tags:
        if t.get("asset_id"):
            relevant_assets.add(t["asset_id"])
        relevant_alarms.append(t["tag_name"])
        if t.get("sop_reference"):
            citations.append({
                "source_type": "APPROVED_SOP",
                "reference_id": t["tag_name"],
                "excerpt": t["sop_reference"],
            })

    # Match incidents
    matched_incidents = [
        inc for inc in incidents
        if (inc.get("asset_id") and inc["asset_id"] in relevant_assets)
        or any(w in (inc["title"] + " " + (inc.get("summary") or "")).lower() for w in q_lower.split() if len(w) > 3)
    ] or incidents[:2]

    for inc in matched_incidents[:3]:
        citations.append({
            "source_type": "HISTORICAL_INCIDENT",
            "reference_id": inc["incident_id"],
            "excerpt": f"[{inc['status']}] {inc['title']}: {inc.get('summary') or ''}",
        })

    # Asset graph links
    matched_rels = [
        r for r in rels
        if r["source_asset_id"] in relevant_assets or r["target_asset_id"] in relevant_assets
    ]
    for r in matched_rels:
        citations.append({
            "source_type": "ASSET_GRAPH",
            "reference_id": f"{r['source_asset_id']}->{r['target_asset_id']}",
            "excerpt": f"{r['source_asset_id']} {r['relationship_type']} {r['target_asset_id']}",
        })

    # Construct grounded, transparent response
    top_actor_text = (
        ", ".join(f"{b['tag_name']} ({b['occurrences']} events, {b['volume_pct']}%)" for b in bad_actors[:3])
        if bad_actors
        else "No repeated alarm tags observed in the selected window."
    )
    sop_text = (
        " ".join(f"[{t['tag_name']}] {t['sop_reference']}" for t in matched_tags if t.get("sop_reference"))
        or "No matching SOP document found for the queried tag; consult site alarm philosophy."
    )

    answer_parts = [
        f"**Observed Plant State ({overview['environment']}):** {overview['kpis']['active_alarms']} active alarms, {overview['kpis']['chattering_tags']} chattering tags, and {overview['kpis']['flood_windows']} flood window(s) in the last 24h.",
        f"**Top Alarm Contributors:** {top_actor_text}",
        f"**Relevant SOP Guidance:** {sop_text}",
    ]
    if matched_rels:
        rel_desc = "; ".join(f"{r['source_asset_id']} -> {r['relationship_type']} -> {r['target_asset_id']}" for r in matched_rels)
        answer_parts.append(f"**Connected Equipment:** {rel_desc}")
    answer_parts.append(
        "**Governance & Uncertainty Note:** This investigation summarizes retrieved historical records and SOPs. Drishya AI Copilot cannot modify PLC/DCS setpoints or suppress alarms."
    )

    answer = "\n\n".join(answer_parts)
    confidence = "HIGH_EVIDENCE" if citations else "INSUFFICIENT_EVIDENCE"
    inv_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO investigations (investigation_id, site_id, question, answer, citations, confidence, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (inv_id, site_id, question, answer, json.dumps(citations), confidence, actor, now_iso),
        )
        record_audit(
            conn,
            actor=actor,
            role_name=role_name,
            action="COPILOT_INVESTIGATION",
            resource_type="investigation",
            resource_id=inv_id,
            details={"question": question[:120], "citations_count": len(citations)},
        )

    return {
        "investigation_id": inv_id,
        "site_id": site_id,
        "question": question,
        "answer": answer,
        "relevant_assets": sorted(relevant_assets),
        "relevant_alarms": relevant_alarms,
        "citations": citations,
        "supporting_events_count": len(recent_events),
        "confidence": confidence,
        "created_at": now_iso,
    }
