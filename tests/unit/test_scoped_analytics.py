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
