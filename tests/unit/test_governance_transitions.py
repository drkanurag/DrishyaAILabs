from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine

from backend.core.database import Database
from backend.core.models import Base
from backend.services import governance as gov


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    monkeypatch.setattr(gov, "record_audit", lambda *_, **__: None)
    with engine.begin() as conn:
        yield Database(conn)


def actor(name):
    return {"username": name, "role": "supervisor"}


def enqueue(db, *args, **kwargs):
    kwargs.setdefault("inbox_category", "INFORMATIONAL")
    kwargs.setdefault("priority", "MEDIUM")
    kwargs.setdefault("message", "maintenance notification")
    return gov.notification_enqueue(db, *args, **kwargs)


def test_shelving_cannot_approve_own_or_overdue_request(db, monkeypatch):
    time = datetime(2026, 1, 1, tzinfo=UTC)
    monkeypatch.setattr(gov, "_now", lambda: time)
    sid = gov.shelving_request(
        db,
        "site",
        actor("author"),
        {"tag_name": "A", "reason": "Test", "duration_minutes": 10},
        20,
    )["shelving_id"]
    with pytest.raises(ValueError):
        gov.shelving_approve(db, "site", actor("author"), sid)
    time += timedelta(minutes=10)
    with pytest.raises(ValueError):
        gov.shelving_approve(db, "site", actor("reviewer"), sid)
    assert gov.expire_overdue(db, "site") == [sid]
    with pytest.raises(ValueError):
        gov.shelving_revoke(db, "site", actor("reviewer"), sid)
    assert gov.shelving_list(db, "site")[0]["status"] == "EXPIRED"


def test_change_proposal_requires_sequential_independent_evidence(db):
    pid = gov.change_proposal_create(
        db,
        "site",
        actor("author"),
        {
            "tag_name": "A",
            "title": "A change",
            "technical_reason": "Evidence",
            "evidence": {"ticket": "T-1"},
            "proposed_config": {"priority": "LOW"},
            "consequence_assessment": "reviewed",
            "process_review": "reviewed",
            "safety_review": "reviewed",
        },
    )["proposal_id"]

    def decide(user, state, note="evidence"):
        return gov.change_proposal_decide(db, "site", actor(user), pid, state, note)

    with pytest.raises(ValueError):
        decide("reviewer", "IMPLEMENTED")
    with pytest.raises(ValueError):
        decide("author", "APPROVED")
    with pytest.raises(ValueError):
        decide("reviewer", "APPROVED", " ")
    assert decide("reviewer", "APPROVED")["status"] == "APPROVED"
    assert decide("author", "IMPLEMENTED")["status"] == "IMPLEMENTED"
    with pytest.raises(ValueError):
        decide("author", "VERIFIED")
    assert decide("reviewer", "VERIFIED")["status"] == "VERIFIED"


def test_notification_enqueue_deduplicates_and_initializes_attempts(db):
    assert enqueue(db, "site", "MAINTENANCE", "one", "u")["status"] == "PENDING"
    assert enqueue(db, "site", "MAINTENANCE", "one", "u")["status"] == "DEDUPED"
    assert (
        db.execute("SELECT attempts FROM notification_deliveries").fetchone()[
            "attempts"
        ]
        == 0
    )


def test_sop_requires_independent_approval_and_exact_evidence(db, monkeypatch):
    from backend.services.documents import evidence_citation_check

    data = {
        "document_id": "D",
        "title": "Approved evidence",
        "doc_type": "SOP",
        "version": "1",
        "evidence_text": "Use the approved human review checklist.",
    }
    rid = gov.sop_create(db, "site", actor("author"), data)["record_id"]
    assert gov.sop_list(db, "site", approved_only=True) == []
    with pytest.raises(ValueError):
        gov.sop_approve(db, "site", actor("author"), rid)
    gov.sop_approve(db, "site", actor("reviewer"), rid)
    docs = gov.sop_list(db, "site", approved_only=True)
    citation = {"document_id": "D", "version": "1", "excerpt": data["evidence_text"]}
    assert evidence_citation_check("answer", [citation], docs)["passed"]
    assert not evidence_citation_check(
        "answer", [{**citation, "excerpt": "A fabricated quotation"}], docs
    )["passed"]
    assert not gov.sop_list(db, "another-site", approved_only=True)


def test_delivery_lease_retry_and_stale_completion(db):
    from backend.services.notifications import claim_delivery, finish_delivery

    now = datetime(2026, 1, 1, tzinfo=UTC)
    enqueue(db, "site", "MAINTENANCE", "one", "u")
    assert not claim_delivery(db, "another", now)
    first = claim_delivery(db, "site", now)
    assert first["attempts"] == 1
    assert not claim_delivery(db, "site", now + timedelta(seconds=1))
    assert finish_delivery(db, "site", first, now, delivered=False)
    assert not claim_delivery(db, "site", now + timedelta(seconds=1))
    retry_time = now + timedelta(seconds=15)
    second = claim_delivery(db, "site", retry_time)
    assert second["attempts"] == 2
    assert not finish_delivery(db, "site", first, retry_time, delivered=True)
    assert finish_delivery(db, "site", second, retry_time, delivered=True)


def test_notification_delivery_audit_has_every_accepted_transition(db):
    from backend.services.notifications import claim_delivery, finish_delivery

    now = datetime(2026, 1, 1, tzinfo=UTC)
    queued = enqueue(db, "site", "MAINTENANCE", "one", "u")
    delivery = claim_delivery(db, "site", now)
    assert finish_delivery(db, "site", delivery, now, delivered=False)
    later = now + timedelta(seconds=15)
    second = claim_delivery(db, "site", later, max_attempts=2)
    assert not finish_delivery(db, "site", delivery, later, delivered=True)
    assert not claim_delivery(db, "site", later + timedelta(seconds=60), max_attempts=2)
    assert second["attempts"] == 2
    actions = db.execute(
        """SELECT action FROM audit_logs WHERE site_id=:p0 AND resource_id=:p1
           ORDER BY created_at""",
        ("site", queued["delivery_id"]),
    )
    assert [r["action"] for r in actions] == [
        "NOTIFICATION_CLAIMED",
        "NOTIFICATION_RETRY",
        "NOTIFICATION_CLAIMED",
        "NOTIFICATION_LEASE_EXHAUSTED",
    ]


def test_notification_dedup_does_not_alias_entity_and_recipient(db):
    first = enqueue(db, "site", "MAINTENANCE", "part:x", "u")
    second = enqueue(db, "site", "MAINTENANCE", "part", "x:u")
    assert first["status"] == second["status"] == "PENDING"
    assert first["delivery_id"] != second["delivery_id"]


def test_notification_hash_constraint_deduplicates_without_legacy_key_predicate(db):
    db.execute(
        """INSERT INTO notification_deliveries
           (delivery_id,site_id,category,dedupe_key,recipient,status,attempts,created_at)
           VALUES ('legacy','site','MAINTENANCE','MAINTENANCE:part:x:u','u',
                   'DELIVERED',1,'2026-01-01T00:00:00+00:00')"""
    )
    assert enqueue(db, "site", "MAINTENANCE", "part:x", "u")["status"] == "PENDING"
    assert enqueue(db, "site", "MAINTENANCE", "part", "x:u")["status"] == "PENDING"
