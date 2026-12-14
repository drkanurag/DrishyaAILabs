"""Site-filtered retrieval with optional extractive, citation-constrained generation."""

import json
import os
import re
import uuid
from datetime import datetime, timezone

import httpx

from backend.core.database import get_conn, record_audit
from backend.services.governance import sop_list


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
    revisions = sorted(
        sop_list(db, site, approved_only=True),
        key=lambda row: (
            str(row["effective_from"] or row["approved_at"]),
            row["record_id"],
        ),
        reverse=True,
    )
    seen_docs = set()
    for r in revisions:
        if r["document_id"] in seen_docs or not r.get("evidence_text"):
            continue
        seen_docs.add(r["document_id"])
        evidence_text = r["evidence_text"]
        tokens = terms(r["title"] + " " + evidence_text)
        raw_tags, raw_assets = r["tag_names"], r["equipment_ids"]
        doc_tags = set(json.loads(raw_tags) if isinstance(raw_tags, str) else raw_tags)
        doc_assets = set(
            json.loads(raw_assets) if isinstance(raw_assets, str) else raw_assets
        )
        if doc_assets & assets or doc_tags & tags or (ids or words) & tokens:
            sections = [
                line.strip() for line in evidence_text.splitlines() if line.strip()
            ]
            excerpt = max(sections, key=lambda line: len(terms(line) & words))
            add(
                "SOP",
                r["record_id"],
                f"{r['title']} ({r['document_id']} v{r['version']})",
                excerpt,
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
    # Only include reports with a matching observed event, never an answer generated by a prior query.
    if ids and ("shift" in words or "handover" in words or "report" in words):
        for r in db.execute(
            "SELECT report_id,period_end,summary FROM shift_reports WHERE site_id=:p0 AND approved_by IS NOT NULL ORDER BY period_end DESC LIMIT 30",
            (site,),
        ):
            for alarm in json.loads(r["summary"]).get("major_alarm_events", []):
                if ids & terms(
                    str(alarm.get("tag_name")) + " " + str(alarm.get("asset_id"))
                ):
                    add(
                        "REPORT",
                        r["report_id"],
                        "Approved shift ending " + r["period_end"],
                        str(alarm["tag_name"])
                        + " "
                        + str(alarm["state"])
                        + " at "
                        + alarm["occurred_at"],
                        0.97,
                    )
                    break
    if (
        not ids
        and "repeated" in terms(question)
        and words <= {"tags", "generating", "most", "frequently"}
    ):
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
    ranked = sorted(
        {x["source_id"]: x for x in evidence}.values(),
        key=lambda x: -x["relevance_score"],
    )
    # Keep repeated readings from displacing independent evidence.
    seen = {}
    result = []
    for item in ranked:
        kind = item["source_type"]
        seen[kind] = seen.get(kind, 0) + 1
        if seen[kind] <= 5:
            result.append(item)
    return result[:10]


def semantic_rank(question, items):
    """Optional HTTPS embeddings rerank only records that passed site and lexical filters."""
    import math

    url = os.getenv("DRISHYA_EMBED_URL", "")
    if not items or not url.startswith("https://"):
        return items
    try:
        result = httpx.post(
            url,
            json={"input": [question] + [x["excerpt"] for x in items]},
            headers={"Authorization": "Bearer " + os.environ["DRISHYA_EMBED_KEY"]},
            timeout=3,
        )
        result.raise_for_status()
        vectors = result.json()["embeddings"]
        if len(vectors) != len(items) + 1:
            return items

        def cosine(a, b):
            return sum(x * y for x, y in zip(a, b, strict=True)) / (
                math.hypot(*a) * math.hypot(*b)
            )

        scores = [cosine(vectors[0], v) for v in vectors[1:]]
        if not all(math.isfinite(s) for s in scores):
            return items
        return sorted(
            [
                dict(
                    item,
                    relevance_score=round(
                        0.75 * item["relevance_score"] + 0.25 * max(0, min(score, 1)), 3
                    ),
                )
                for item, score in zip(items, scores)
            ],
            key=lambda item: -item["relevance_score"],
        )
    except (httpx.HTTPError, KeyError, TypeError, ValueError, ArithmeticError):
        return items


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
    items = semantic_rank(question, items)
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
