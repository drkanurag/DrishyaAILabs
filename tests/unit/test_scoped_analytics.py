from datetime import datetime, timezone

import pandas as pd

from backend.services import analytics


def test_chattering_does_not_combine_reused_tags():
    frame = pd.DataFrame(
        {
            "tag_name": ["T1"] * 3,
            "asset_id": ["A", "B", "C"],
            "console_id": ["C1"] * 3,
            "state": ["ACTIVE"] * 3,
            "occurred_at_dt": pd.to_datetime(
                ["2026-01-01T00:00:00Z", "2026-01-01T00:01:00Z", "2026-01-01T00:02:00Z"]
            ),
        }
    )
    assert analytics.compute_chattering_tags(frame) == []
    frame["asset_id"] = "A"
    assert analytics.compute_chattering_tags(frame)[0]["peak_30m_repeats"] == 2


def test_what_if_does_not_use_another_assets_clearance(monkeypatch):
    frame = pd.DataFrame(
        {
            "tag_name": ["T1", "T1"],
            "asset_id": ["A", "B"],
            "console_id": ["C", "C"],
            "alarm_type": ["Pressure", "Pressure"],
            "state": ["ACTIVE", "CLEARED"],
            "priority": ["HIGH", "HIGH"],
            "occurred_at_dt": pd.to_datetime(
                ["2026-01-01T00:00:00Z", "2026-01-01T00:00:01Z"]
            ),
        }
    )
    monkeypatch.setattr(analytics, "_load_events_df", lambda *a, **k: frame.copy())
    monkeypatch.setattr(analytics, "policies", lambda site: {})
    result = analytics.simulate_what_if(
        "site", 0, 10, [], 24, end=datetime(2026, 1, 2, tzinfo=timezone.utc)
    )
    assert result["baseline_events"] == result["simulated_events"] == 1


def test_what_if_debounce_preserves_distinct_assets(monkeypatch):
    frame = pd.DataFrame(
        {
            "tag_name": ["T1", "T1"],
            "asset_id": ["A", "B"],
            "console_id": ["C", "C"],
            "alarm_type": ["Pressure", "Pressure"],
            "state": ["ACTIVE", "ACTIVE"],
            "priority": ["HIGH", "HIGH"],
            "occurred_at_dt": pd.to_datetime(
                ["2026-01-01T00:00:00Z", "2026-01-01T00:00:01Z"]
            ),
        }
    )
    monkeypatch.setattr(analytics, "_load_events_df", lambda *a, **k: frame.copy())
    monkeypatch.setattr(analytics, "policies", lambda site: {})
    result = analytics.simulate_what_if(
        "site", 5, 0, [], 24, end=datetime(2026, 1, 2, tzinfo=timezone.utc)
    )
    assert result["simulated_events"] == 2


def test_bad_actors_scoped_by_full_alarm_identity(monkeypatch):
    from contextlib import contextmanager

    class _FakeDB:
        def execute(self, sql, params=()):
            if "alarm_events" in sql:
                # Independent previous-period counts for same tag across two assets & consoles
                return [
                    {"tag_name": "T1", "asset_id": "A1", "console_id": "C1", "alarm_type": "Pressure", "n": 4},
                    {"tag_name": "T1", "asset_id": "A2", "console_id": "C1", "alarm_type": "Pressure", "n": 1},
                    {"tag_name": "T1", "asset_id": None, "console_id": None, "alarm_type": "Level", "n": 2},
                ]
            return []

    @contextmanager
    def _fake_conn():
        yield _FakeDB()

    monkeypatch.setattr(analytics, "get_conn", _fake_conn)

    # Same tag across two assets, two consoles, different alarm types, and missing identifiers
    frame = pd.DataFrame(
        {
            "tag_name": ["T1", "T1", "T1", "T1", "T1", "T1", "T1", "T1"],
            "asset_id": ["A1", "A1", "A2", "A2", "A1", "A1", None, ""],
            "console_id": ["C1", "C1", "C1", "C1", "C2", "C2", None, None],
            "alarm_type": ["Pressure", "Pressure", "Pressure", "Pressure", "Pressure", "Pressure", "Level", "Temperature"],
            "state": ["ACTIVE", "CLEARED", "ACTIVE", "CLEARED", "ACTIVE", "ACTIVE", "ACTIVE", "ACTIVE"],
            "priority": ["HIGH", "HIGH", "MEDIUM", "MEDIUM", "HIGH", "HIGH", "LOW", "LOW"],
            "occurred_at_dt": pd.to_datetime(
                [
                    "2026-01-01T00:00:00Z",
                    "2026-01-01T00:05:00Z",  # 5m closed duration on A1/C1/Pressure
                    "2026-01-01T00:00:00Z",
                    "2026-01-01T00:20:00Z",  # 20m closed duration on A2/C1/Pressure
                    "2026-01-01T00:01:00Z",
                    "2026-01-01T00:02:00Z",  # 2 ACTIVE on A1/C2/Pressure
                    "2026-01-01T00:03:00Z",  # missing asset/console, Level
                    "2026-01-01T00:04:00Z",  # empty asset_id normalized to None, Temperature
                ]
            ),
        }
    )
    actors = analytics.get_bad_actors("site", 24, events=frame, floods=[])
    assert len(actors) == 5

    by_id = {(a["tag_name"], a["asset_id"], a["console_id"], a["alarm_type"]): a for a in actors}
    assert by_id[("T1", "A1", "C1", "Pressure")]["closed_minutes"] == 5.0
    assert by_id[("T1", "A1", "C1", "Pressure")]["previous"] == 4
    assert by_id[("T1", "A2", "C1", "Pressure")]["closed_minutes"] == 20.0
    assert by_id[("T1", "A2", "C1", "Pressure")]["previous"] == 1
    assert by_id[("T1", "A1", "C2", "Pressure")]["occurrences"] == 2
    assert by_id[("T1", "A1", "C2", "Pressure")]["closed_minutes"] is None
    assert by_id[("T1", None, None, "Level")]["previous"] == 2
    assert by_id[("T1", None, None, "Temperature")]["occurrences"] == 1


def test_what_if_cycles_missing_clearances_and_boundary(monkeypatch):
    # Boundary: delay == 10s must NOT be suppressed when min_on_delay_seconds=10;
    # delay == 5s (< 10s) MUST be suppressed; missing clearance MUST NOT be suppressed.
    frame = pd.DataFrame(
        {
            "tag_name": ["T1", "T1", "T1", "T1", "T1"],
            "asset_id": ["A", "A", "A", "A", "A"],
            "console_id": ["C", "C", "C", "C", "C"],
            "alarm_type": ["Pressure"] * 5,
            "state": ["ACTIVE", "CLEARED", "ACTIVE", "CLEARED", "ACTIVE"],
            "priority": ["HIGH"] * 5,
            "occurred_at_dt": pd.to_datetime(
                [
                    "2026-01-01T00:00:00Z",
                    "2026-01-01T00:00:05Z",  # 5s < 10s -> suppressed
                    "2026-01-01T00:01:00Z",
                    "2026-01-01T00:01:10Z",  # 10s == 10s -> kept
                    "2026-01-01T00:02:00Z",  # no clearance -> kept
                ]
            ),
        }
    )
    monkeypatch.setattr(analytics, "_load_events_df", lambda *a, **k: frame.copy())
    monkeypatch.setattr(analytics, "policies", lambda site: {})
    result = analytics.simulate_what_if(
        "site", 0, 10, [], 24, end=datetime(2026, 1, 2, tzinfo=timezone.utc)
    )
    assert result["baseline_events"] == 3
    assert result["simulated_events"] == 2

