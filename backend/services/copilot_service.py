"""Site-filtered retrieval with optional extractive, citation-constrained generation."""

import json
import os
import re
import uuid
from datetime import datetime, timezone

import httpx

from backend.core.database import get_conn, record_audit


def terms(text):
    return set(re.findall(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", text.lower()))


def retrieve(db, site, question):
    words = terms(question) - set(
        "why is are with the a an has had on of this in and what which for how did to about does was we have there do show me can please happening explain alarm alarms incident incidents related repeated".split()
    )
    ids = {w for w in words if any(c.isdigit() for c in w)}
    evidence = []
    assets = set()
    tags = set()

    def add(kind, key, title, excerpt, score):
        evidence.append(
            dict(
                source_id=kind + ":" + key,
                reference_id=key,
                source_type=kind,
                title=title,
                excerpt=excerpt[:600],
                relevance_score=round(score, 3),
            )
        )

    for r in db.execute("SELECT * FROM alarm_tags WHERE site_id=:p0", (site,)):
        tag = r["tag_name"]
        asset = r["asset_id"]
        if (ids or words) & terms(
            tag + " " + (asset or "") + " " + (r["description"] or "")
        ):
            tags.add(tag)
            if asset:
                assets.add(asset)
            if r["sop_reference"]:
                add("SOP", tag, tag, r["sop_reference"], 0.96 if ids else 0.55)
    for r in db.execute("SELECT * FROM assets WHERE site_id=:p0", (site,)):
        if r["asset_id"] in assets or (ids or words) & terms(
            r["asset_id"] + " " + r["name"]
        ):
            assets.add(r["asset_id"])
            add(
                "ASSET",
                r["asset_id"],
                r["name"],
                r["name"] + " · " + r["criticality"],
                0.9 if ids else 0.55,
            )
    for r in db.execute("SELECT * FROM asset_relationships WHERE site_id=:p0", (site,)):
        if {r["source_asset_id"], r["target_asset_id"]} & assets:
            add(
                "ASSET",
                r["relationship_id"],
                "Registry relationship",
                f"{r['source_asset_id']} {r['relationship_type']} {r['target_asset_id']}",
                0.72,
            )
    for r in db.execute(
        "SELECT * FROM incidents WHERE site_id=:p0 ORDER BY created_at DESC LIMIT 250",
        (site,),
    ):
        body = r["title"] + " " + (r["summary"] or "")
        if r["asset_id"] in assets or (ids or words) & terms(
            body + " " + r["incident_id"]
        ):
            add(
                "INCIDENT",
                r["incident_id"],
                r["title"],
                r["status"] + " · " + body,
                0.9 if ids else 0.62,
            )
    for r in db.execute(
        "SELECT c.*,s.asset_id,s.title FROM document_sources s JOIN document_chunks c ON c.document_id=s.document_id WHERE s.site_id=:p0 ORDER BY s.created_at DESC LIMIT 500",
        (site,),
    ):
        tokens = terms(r["title"] + " " + r["excerpt"])
        if r["asset_id"] in assets or (ids or words) & tokens:
            add(
                "SOP",
                r["chunk_id"],
                r["title"],
                r["excerpt"],
                min(1, 0.7 + 0.3 * len(words & tokens) / max(1, len(words))),
            )
    for r in db.execute(
        "SELECT * FROM alarm_events WHERE site_id=:p0 ORDER BY occurred_at DESC LIMIT 500",
        (site,),
    ):
        if (
            r["tag_name"] in tags
            or r["asset_id"] in assets
            or r["tag_name"].lower() in words
        ):
            add(
                "ALARM",
                r["event_id"],
                r["tag_name"],
                f"{r['tag_name']} · {r['state']} · {r['occurred_at']} · {r['message'] or ''}",
                0.85,
            )
    if tags or assets:
        for r in db.execute(
            "SELECT feedback_id,target_id,feedback_category,created_at FROM operator_feedback WHERE site_id=:p0 AND target_type IN ('PREDICTION','BAD_ACTOR') ORDER BY created_at DESC LIMIT 100",
            (site,),
        ):
            if r["target_id"] in tags | assets:
                add(
                    "FEEDBACK",
                    r["feedback_id"],
                    r["target_id"],
                    f"Unverified feedback for {r['target_id']} at {r['created_at']}: {r['feedback_category']}",
                    0.86,
                )
    if not ids and "repeated" in terms(question):
        for r in db.execute(
            "SELECT tag_name,COUNT(*) AS n,MAX(event_id) AS ref FROM alarm_events WHERE site_id=:p0 AND state='ACTIVE' GROUP BY tag_name HAVING COUNT(*)>1 ORDER BY n DESC LIMIT 5",
            (site,),
        ):
            add(
                "ALARM",
                r["ref"],
                r["tag_name"],
                f"{r['tag_name']} · {r['n']} historical activations",
                1,
            )
    return sorted(
        {x["source_id"]: x for x in evidence}.values(),
        key=lambda x: -x["relevance_score"],
    )[:10]


def generate(question, items):
    """Configured HTTPS provider selects verbatim quotes only, never commands."""
    url = os.getenv("DRISHYA_RAG_URL", "")
    if not url.startswith("https://"):
        return "RETRIEVAL_ONLY", items
    try:
        response = httpx.post(
            url,
            json={"question": question, "evidence": items},
            headers={"Authorization": "Bearer " + os.environ["DRISHYA_RAG_KEY"]},
            timeout=6,
        )
        response.raise_for_status()
        chosen = response.json()["citation_ids"]
        by_id = {x["source_id"]: x for x in items}
        if (
            not isinstance(chosen, list)
            or not chosen
            or len(chosen) > 10
            or len(set(chosen)) != len(chosen)
        ):
            raise ValueError()
        return "EXTRACTIVE", [by_id[k] for k in chosen]
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        return "LLM_UNAVAILABLE", items


def investigate_question(site_id, question, actor, role_name):
    with get_conn() as db:
        items = retrieve(db, site_id, question)
    mode, citations = generate(question, items) if items else ("RETRIEVAL_ONLY", [])
    status = (
        "INSUFFICIENT_EVIDENCE"
        if not citations
        else ("LLM_UNAVAILABLE" if mode == "LLM_UNAVAILABLE" else "ANSWERED")
    )
    answer = "Insufficient matching evidence at this site. Try an exact asset or tag identifier."
    confidence = "LOW"
    if citations:
        types = {x["source_type"] for x in citations}
        if (
            citations[0]["relevance_score"] >= 0.85
            and "ALARM" in types
            and types & {"INCIDENT", "SOP"}
        ):
            confidence = "MEDIUM"
        feedback = [x for x in citations if x["source_type"] == "FEEDBACK"]
        caution = (
            " A reviewer disputed a prior result. Reconcile the feedback against event timestamps."
            if any(
                "FALSE_ALERT" in x["excerpt"] or "PREDICTION_INCORRECT" in x["excerpt"]
                for x in feedback
            )
            else ""
        )
        hypothesis = (
            " Hypothesis to check: a shared upstream disturbance could account for related events. Verify the order across linked equipment."
            if any(x["title"] == "Registry relationship" for x in citations)
            and "ALARM" in types
            else ""
        )
        answer = (
            mode.replace("_", " ").title()
            + " · Observed records\n"
            + "\n".join(x["excerpt"] for x in citations[:5])
            + "\n\nCause remains unconfirmed. Compare the event sequence with the incident timeline and the approved site procedure."
            + caution
            + hypothesis
        )
    uid = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as db:
        db.execute(
            "INSERT INTO investigations(investigation_id,site_id,question,answer,citations,confidence,created_by,created_at) VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,:p7)",
            (
                uid,
                site_id,
                question,
                answer,
                json.dumps(citations),
                confidence,
                actor,
                now,
            ),
        )
        for item in citations:
            db.execute(
                "INSERT INTO investigation_evidence VALUES (:p0,:p1,:p2)",
                (uid, item["source_id"], json.dumps(item)),
            )
        record_audit(
            db,
            actor,
            role_name,
            "COPILOT_INVESTIGATION",
            "investigation",
            uid,
            {"mode": mode, "count": len(citations)},
        )
    return dict(
        investigation_id=uid,
        site_id=site_id,
        question=question,
        answer=answer,
        mode=mode,
        status=status,
        citations=citations,
        confidence=confidence,
        created_at=now,
    )
