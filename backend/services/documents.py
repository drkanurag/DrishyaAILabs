"""SOP document governance helpers (pure)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def is_approved(doc: dict[str, Any], now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    if doc.get("approval_status") != "APPROVED":
        return False
    effective = doc.get("effective_from")
    if effective and _parse(effective) > now:
        return False
    expires = doc.get("expires_at")
    if expires and _parse(expires) <= now:
        return False
    return True


def _parse(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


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
