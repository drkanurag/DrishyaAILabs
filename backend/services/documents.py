"""SOP document governance helpers (pure)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any


def is_approved(doc: dict[str, Any], now: datetime | None = None) -> bool:
    now = now or datetime.now(UTC)
    if doc.get("approval_status") != "APPROVED":
        return False
    effective = doc.get("effective_from")
    expires = doc.get("expires_at")
    try:
        return not (effective and parse_timestamp(effective) > now) and not (
            expires and parse_timestamp(expires) <= now
        )
    except (ValueError, TypeError):
        return False


def parse_timestamp(value: Any) -> datetime:
    parsed = (
        value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    )
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("SOP timestamps require an explicit timezone")
    return parsed.astimezone(UTC)


def citation_check(
    answer: str, citations: list[dict[str, Any]], approved_docs: list[dict[str, Any]]
) -> dict[str, Any]:
    approved_ids = {
        d["document_id"] + "@" + str(d["version"])
        for d in approved_docs
        if is_approved(d)
    }
    used = {
        c.get("document_id", "") + "@" + str(c.get("version", "")) for c in citations
    }
    missing = [c for c in used if c not in approved_ids]
    return {
        "answer": answer,
        "citation_count": len(citations),
        "approved_count": len(used & approved_ids),
        "unapproved_or_unknown": sorted(missing),
        "passed": not missing and len(citations) > 0,
    }


def evidence_citation_check(answer, citations, approved_docs):
    """Verify asserted excerpts against their exact currently approved revision."""
    documents = {
        (d["document_id"], str(d["version"])): d
        for d in approved_docs
        if is_approved(d)
    }
    verified = []
    for citation in citations:
        doc = documents.get(
            (str(citation.get("document_id", "")), str(citation.get("version", "")))
        )
        excerpt = citation.get("excerpt")
        if (
            doc
            and isinstance(excerpt, str)
            and len(excerpt.strip()) >= 12
            and excerpt.strip() in (doc.get("evidence_text") or "")
        ):
            verified.append(citation)
    result = citation_check(answer, citations, approved_docs)
    result["verified_excerpt_count"] = len(verified)
    result["passed"] = bool(citations) and len(verified) == len(citations)
    return result
