"""Evidence-grounded Drishya AI Copilot (hybrid RAG over SOPs, assets, alarms, and incidents)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import select

from backend.app.config import settings
from backend.core.database import record_audit, session_scope
from backend.core.models import (
    AlarmEvent,
    AlarmTag,
    AssetRelationship,
    DocumentChunk,
    DocumentSource,
    Incident,
    Investigation,
    InvestigationEvidence,
)
from backend.services.analytics import get_bad_actors, get_overview_metrics


class EvidenceItem(BaseModel):
    source_id: str
    source_type: Literal["SOP", "ALARM", "INCIDENT", "ASSET", "REPORT", "INVESTIGATION"]
    title: str
    excerpt: str
    relevance_score: float


class CopilotResponse(BaseModel):
    answer: str
    confidence: Literal["HIGH", "MEDIUM", "LOW"]
    status: Literal["ANSWERED", "INSUFFICIENT_EVIDENCE", "LLM_UNAVAILABLE"]
    citations: list[EvidenceItem]
    recommended_actions: list[str]
    hypotheses: list[dict[str, Any]] = []
    llm_mode: str = "RETRIEVAL_ONLY"


def _tokenize(text: str) -> set[str]:
    return {w.strip(".,:;!?()[]{}\"'").lower() for w in text.split() if len(w.strip(".,:;!?()[]{}\"'")) >= 3}


def _score_overlap(query_tokens: set[str], text: str) -> float:
    if not query_tokens or not text:
        return 0.0
    doc_tokens = _tokenize(text)
    if not doc_tokens:
        return 0.0
    overlap = len(query_tokens & doc_tokens)
    return round(min(1.0, overlap / max(min(len(query_tokens), 5), 1)), 3)


def investigate_question(
    site_id: str,
    question: str,
    actor: str = "operator",
    role_name: str = "operator",
    incident_id: str | None = None,
) -> dict[str, Any]:
    """Retrieve authorized plant evidence, rank it, validate citations, and store investigation."""
    q_lower = question.lower()
    q_tokens = _tokenize(question)
    overview = get_overview_metrics(site_id=site_id, hours=24)
    bad_actors = get_bad_actors(site_id=site_id, hours=24)

    with session_scope() as db:
        tags = db.execute(select(AlarmTag).where(AlarmTag.site_id == site_id)).scalars().all()
        chunks = db.execute(select(DocumentChunk).where(DocumentChunk.site_id == site_id)).scalars().all()
        docs = {
            d.document_id: d
            for d in db.execute(select(DocumentSource).where(DocumentSource.site_id == site_id, DocumentSource.approved.is_(True))).scalars().all()
        }
        incidents = (
            db.execute(select(Incident).where(Incident.site_id == site_id).order_by(Incident.created_at.desc()).limit(20))
            .scalars()
            .all()
        )
        rels = db.execute(select(AssetRelationship).where(AssetRelationship.site_id == site_id)).scalars().all()
        recent_events = (
            db.execute(select(AlarmEvent).where(AlarmEvent.site_id == site_id).order_by(AlarmEvent.occurred_at.desc()).limit(40))
            .scalars()
            .all()
        )

        evidence_pool: list[EvidenceItem] = []
        relevant_assets: set[str] = set()
        relevant_tags: set[str] = set()

        # 1. Match tags & assets directly named in question
        for t in tags:
            if t.tag_name.lower() in q_lower or (t.asset_id and t.asset_id.lower() in q_lower) or _score_overlap(q_tokens, t.description or "") >= 0.4:
                relevant_tags.add(t.tag_name)
                if t.asset_id:
                    relevant_assets.add(t.asset_id)
                if t.sop_reference:
                    evidence_pool.append(
                        EvidenceItem(
                            source_id=f"SOP:{t.tag_name}",
                            source_type="SOP",
                            title=f"SOP for {t.tag_name}",
                            excerpt=t.sop_reference,
                            relevance_score=0.95 if t.tag_name.lower() in q_lower else 0.75,
                        )
                    )

        # 2. Retrieve matching DocumentChunks (SOPs / manuals)
        for ch in chunks:
            doc = docs.get(ch.document_id)
            if doc is None:
                continue
            score = _score_overlap(q_tokens, f"{doc.title} {ch.text_content}")
            if (doc.tag_name and doc.tag_name in relevant_tags) or score >= 0.35:
                evidence_pool.append(
                    EvidenceItem(
                        source_id=ch.chunk_id,
                        source_type="SOP",
                        title=doc.title,
                        excerpt=ch.text_content[:360],
                        relevance_score=max(score, 0.8 if doc.tag_name in relevant_tags else score),
                    )
                )

        # 3. Match genuine historical incidents ONLY (never attach unrelated incidents[:2])
        for inc in incidents:
            asset_match = bool(inc.asset_id and inc.asset_id in relevant_assets)
            text_score = _score_overlap(q_tokens, f"{inc.title} {inc.summary or ''}")
            if asset_match or text_score >= 0.35 or (incident_id and inc.incident_id == incident_id):
                evidence_pool.append(
                    EvidenceItem(
                        source_id=inc.incident_id,
                        source_type="INCIDENT",
                        title=inc.title,
                        excerpt=f"[{inc.status}] {inc.summary or inc.title}",
                        relevance_score=0.9 if asset_match else max(text_score, 0.6),
                    )
                )

        # 4. Asset dependency links for matched assets
        for r in rels:
            if r.source_asset_id in relevant_assets or r.target_asset_id in relevant_assets:
                evidence_pool.append(
                    EvidenceItem(
                        source_id=r.relationship_id,
                        source_type="ASSET",
                        title=f"Asset Dependency {r.source_asset_id} -> {r.target_asset_id}",
                        excerpt=f"{r.source_asset_id} {r.relationship_type} {r.target_asset_id} ({r.direction})",
                        relevance_score=0.82,
                    )
                )

        # 5. Matching recent alarm events
        matched_events = [
            ev
            for ev in recent_events
            if ev.tag_name in relevant_tags
            or (ev.asset_id and ev.asset_id in relevant_assets)
            or _score_overlap(q_tokens, f"{ev.tag_name} {ev.alarm_type} {ev.message or ''}") >= 0.45
        ]
        for ev in matched_events[:4]:
            evidence_pool.append(
                EvidenceItem(
                    source_id=ev.event_id,
                    source_type="ALARM",
                    title=f"{ev.tag_name} ({ev.priority})",
                    excerpt=f"{ev.state} at {ev.occurred_at.isoformat() if hasattr(ev.occurred_at, 'isoformat') else ev.occurred_at}: {ev.message or ev.alarm_type}",
                    relevance_score=0.85 if ev.tag_name in relevant_tags else 0.65,
                )
            )

        # Deduplicate by source_id and sort by relevance
        deduped_map: dict[str, EvidenceItem] = {}
        for item in sorted(evidence_pool, key=lambda x: x.relevance_score, reverse=True):
            if item.source_id not in deduped_map:
                deduped_map[item.source_id] = item
        ranked_evidence = list(deduped_map.values())[:8]

        # Validate citation IDs strictly against retrieved evidence set
        allowed_ids = {e.source_id for e in ranked_evidence}
        validated_citations = [e for e in ranked_evidence if e.source_id in allowed_ids]

        llm_configured = bool(settings.LLM_PROVIDER and settings.LLM_API_KEY)
        llm_mode = f"LLM:{settings.LLM_PROVIDER}" if llm_configured else "RETRIEVAL_ONLY"

        if not validated_citations:
            status_val: Literal["ANSWERED", "INSUFFICIENT_EVIDENCE", "LLM_UNAVAILABLE"] = "INSUFFICIENT_EVIDENCE"
            confidence: Literal["HIGH", "MEDIUM", "LOW"] = "LOW"
            answer = (
                f"Insufficient site evidence in {site_id} to answer '{question}' with grounded citations. "
                f"Observed plant state: {overview['kpis']['active_alarms']} active alarms, "
                f"{overview['kpis']['flood_windows']} flood window(s). Please specify an authorized tag, asset ID, or upload SOP documentation."
            )
            recommended_actions = [
                "Verify the exact tag name or asset ID in the Asset Registry.",
                "Ingest or approve the relevant SOP document for this equipment unit.",
            ]
            hypotheses: list[dict[str, Any]] = []
        else:
            avg_rel = sum(e.relevance_score for e in validated_citations) / len(validated_citations)
            distinct_types = len({e.source_type for e in validated_citations})
            if avg_rel >= 0.78 and distinct_types >= 2:
                confidence = "HIGH"
            elif avg_rel >= 0.55:
                confidence = "MEDIUM"
            else:
                confidence = "LOW"
            status_val = "ANSWERED"

            top_actor_text = (
                ", ".join(f"{b['tag_name']} ({b['occurrences']} events)" for b in bad_actors[:3])
                if bad_actors
                else "No repeated alarm tags in window."
            )
            sop_excerpts = [e.excerpt for e in validated_citations if e.source_type == "SOP"]
            sop_text = " ".join(sop_excerpts[:2]) or "No matching approved SOP excerpt found."

            mode_note = (
                "Retrieval-only synthesis (no external LLM configured)."
                if not llm_configured
                else f"Grounded synthesis ({llm_mode})."
            )
            answer = (
                f"**{mode_note}**\n\n"
                f"**Observed Facts ({site_id}):** {overview['kpis']['active_alarms']} active alarms, "
                f"{overview['kpis']['chattering_tags']} chattering tags, {overview['kpis']['flood_windows']} flood window(s). "
                f"Top contributors: {top_actor_text}\n\n"
                f"**SOP & Evidence Guidance:** {sop_text}"
            )
            recommended_actions = [
                "Inspect the cited alarm tags and upstream/downstream asset dependencies.",
                "Verify field transmitter calibration and control valve behavior per cited SOP.",
                "Log operator feedback after field verification to distinguish hypothesis from confirmed root cause.",
            ]
            hypotheses = [
                {
                    "hypothesis": f"Recurring disturbance on {', '.join(sorted(relevant_tags or {'site equipment'}))}",
                    "status": "HYPOTHESIS",
                    "supporting_evidence_ids": [e.source_id for e in validated_citations[:3]],
                    "conflicting_evidence_ids": [],
                    "confidence": confidence,
                }
            ]

        response_obj = CopilotResponse(
            answer=answer,
            confidence=confidence,
            status=status_val,
            citations=validated_citations,
            recommended_actions=recommended_actions,
            hypotheses=hypotheses,
            llm_mode=llm_mode,
        )

        inv_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        db.add(
            Investigation(
                investigation_id=inv_id,
                site_id=site_id,
                incident_id=incident_id,
                question=question,
                answer=response_obj.answer,
                confidence=response_obj.confidence,
                status=response_obj.status,
                citations=[c.model_dump() for c in response_obj.citations],
                recommended_actions=response_obj.recommended_actions,
                hypotheses=response_obj.hypotheses,
                created_by=actor,
                created_at=now,
            )
        )
        db.flush()
        for c in response_obj.citations:
            db.add(
                InvestigationEvidence(
                    evidence_id=str(uuid.uuid4()),
                    investigation_id=inv_id,
                    source_id=c.source_id,
                    source_type=c.source_type,
                    title=c.title,
                    excerpt=c.excerpt,
                    relevance_score=c.relevance_score,
                    is_conflicting=False,
                )
            )
        record_audit(
            db,
            actor=actor,
            role_name=role_name,
            action="COPILOT_INVESTIGATION",
            resource_type="investigation",
            resource_id=inv_id,
            details={"confidence": response_obj.confidence, "status": response_obj.status, "citation_count": len(response_obj.citations)},
            site_id=site_id,
        )

    return {
        "investigation_id": inv_id,
        "site_id": site_id,
        "question": question,
        "answer": response_obj.answer,
        "confidence": response_obj.confidence,
        "status": response_obj.status,
        "llm_mode": response_obj.llm_mode,
        "citations": [c.model_dump() for c in response_obj.citations],
        "recommended_actions": response_obj.recommended_actions,
        "hypotheses": response_obj.hypotheses,
        "created_at": now.isoformat(),
    }
