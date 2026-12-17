from datetime import datetime, timezone

import pytest

from backend.services.shelving import (
    build_review_entry,
    expiry_for,
    is_expired,
    needs_review,
    validate_duration,
)
from backend.services.performance import (
    acknowledgement_time_seconds,
    average_alarm_rate,
    data_completeness,
    metric_catalogue,
    peak_alarm_rate,
)
from backend.services.documents import citation_check, is_approved
from backend.services.notifications import dedupe_key, is_duplicate, route
from backend.services.connectors import dedupe, quality_check
from backend.services.data_quality import (
    detect_duplicates,
    detect_missing_sequences,
    detect_out_of_order,
    quality_status,
    validate_timezone_naive,
)


def test_shelving_duration_and_expiry():
    assert validate_duration(30, 60) == 30
    try:
        validate_duration(90, 60)
        assert False
    except ValueError:
        pass
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    exp = expiry_for(start, 30)
    assert is_expired({"status": "ACTIVE", "expires_at": exp}, exp) is True
    history = [{"tag_name": "T1"} for _ in range(3)]
    assert needs_review(history, "T1") is True
    entry = build_review_entry("u", "APPROVED", None, start)
    assert entry["action"] == "APPROVED"


def test_performance_metrics():
    assert average_alarm_rate(10, 2) == 5.0
    try:
        average_alarm_rate(1, 0)
        assert False
    except ValueError:
        pass
    assert peak_alarm_rate([3, 9, 1]) == 9
    pairs = [
        (
            datetime(2026, 1, 1, tzinfo=timezone.utc),
            datetime(2026, 1, 1, 0, 0, 10, tzinfo=timezone.utc),
        )
    ]
    assert acknowledgement_time_seconds(pairs) == 10.0
    assert acknowledgement_time_seconds([]) is None
    assert data_completeness([{"a": 1, "b": None}, {"a": 2, "b": 3}], ["a", "b"]) == 0.5
    catalog = metric_catalogue()
    assert len(catalog) >= 5
    assert all("definition" in m and "denominator" in m for m in catalog)


def test_documents_approval_and_citation():
    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    doc = {
        "document_id": "D1",
        "version": "1",
        "approval_status": "APPROVED",
        "effective_from": None,
        "expires_at": None,
    }
    assert is_approved(doc, now) is True
    expired = {**doc, "expires_at": datetime(2026, 5, 1, tzinfo=timezone.utc)}
    assert is_approved(expired, now) is False
    result = citation_check("answer", [{"document_id": "D1", "version": "1"}], [doc])
    assert result["passed"] is True
    result2 = citation_check("answer", [{"document_id": "X", "version": "1"}], [doc])
    assert result2["passed"] is False


def test_notifications_routing_and_dedupe():
    routes = [
        {
            "category": "CRITICAL_ALARM",
            "role_name": "operator",
            "area": "A",
            "shift_name": None,
            "active": True,
        },
        {
            "category": "CRITICAL_ALARM",
            "role_name": "engineer",
            "area": None,
            "shift_name": None,
            "active": True,
        },
    ]
    with pytest.raises(ValueError, match="trusted recipient assignments"):
        route("CRITICAL_ALARM", routes, role="operator", area="A", shift="day")
    try:
        route("UNKNOWN", routes, role="operator")
        assert False
    except ValueError:
        pass
    assert (
        is_duplicate({dedupe_key("C", "e1", "u")}, dedupe_key("C", "e1", "u")) is True
    )


def test_connectors_quality_and_dedupe():
    event = {
        "occurred_at": "2026-01-01T00:00:00+00:00",
        "received_at": "2026-01-01T00:00:00+00:00",
        "source_id": "s1",
    }
    assert quality_check(event) == []
    assert dedupe(
        [{"source_event_id": "a"}, {"source_event_id": "a"}, {"source_event_id": "b"}]
    ) == [{"source_event_id": "a"}, {"source_event_id": "b"}]


def test_data_quality_helpers():
    events = [
        {
            "event_id": "1",
            "occurred_at": "2026-01-01T00:00:00+00:00",
            "source_event_id": "a",
        },
        {
            "event_id": "2",
            "occurred_at": "2026-01-01T00:00:00+00:00",
            "source_event_id": "a",
        },
    ]
    assert detect_duplicates(events) == ["a"]
    assert detect_out_of_order(
        [
            {"event_id": "1", "occurred_at": "2026-01-01T00:02:00+00:00"},
            {"event_id": "2", "occurred_at": "2026-01-01T00:01:00+00:00"},
        ]
    )
    assert detect_missing_sequences([1, 2, 4]) == [3]
    assert validate_timezone_naive("2026-01-01T00:00:00") is True
    assert validate_timezone_naive("2026-01-01T00:00:00+00:00") is False
    assert (
        quality_status(
            {"source_event_id": "a", "occurred_at": "2026-01-01T00:00:00+00:00"}
        )
        == "OK"
    )
