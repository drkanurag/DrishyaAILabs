from datetime import datetime, timedelta, timezone

from backend.services.correlation import (
    AlarmEvent,
    fingerprint,
    group_by_window,
    hypotheses_for,
    ordered,
    repeated_patterns,
    sequence_view,
)


def _e(tag, minutes=0):
    return AlarmEvent(
        event_id=f"e{tag}{minutes}",
        tag_name=tag,
        asset_id=None,
        process_unit="U1",
        occurred_at=datetime(2026, 1, 1, tzinfo=timezone.utc)
        + timedelta(minutes=minutes),
    )


def test_ordered_by_time_then_id():
    a = _e("A", 5)
    b = _e("B", 1)
    assert [e.tag_name for e in ordered([a, b])] == ["B", "A"]


def test_grouping_window():
    events = [_e("A", 0), _e("B", 2), _e("C", 20)]
    groups = group_by_window(events, window_minutes=10)
    assert len(groups) == 2
    assert [e.tag_name for e in groups[0]] == ["A", "B"]


def test_first_out_is_first():
    group = [_e("A", 2), _e("B", 0)]
    assert group and min(g.occurred_at for g in group) == _e("B", 0).occurred_at


def test_sequence_view_marks_first():
    group = [_e("A", 0), _e("B", 3)]
    rows = sequence_view(group)
    assert rows[0]["is_first_observed"] is True
    assert rows[1]["lag_seconds"] == 180


def test_hypotheses_include_limits_and_alternatives():
    group = [_e("A", 0)] + [_e(f"T{i}", i + 1) for i in range(4)]
    hyps = hypotheses_for(group, {})
    assert all("confidence_limits" in h and "alternatives" in h for h in hyps)
    assert any("flood" in h["hypothesis"].lower() for h in hyps)


def test_fingerprint_and_repeated_patterns():
    g1 = [_e("A", 0), _e("B", 1)]
    g2 = [_e("A", 30), _e("B", 31)]
    assert fingerprint(g1) == fingerprint(g2)
    patterns = repeated_patterns([g1, g2], min_occurrences=2)
    assert patterns and patterns[0]["occurrences"] == 2
