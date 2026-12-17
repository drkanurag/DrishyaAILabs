"""Historical freshness must use the analysis cutoff, not wall-clock time."""

from datetime import datetime, timezone

from backend.services import prediction_service


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class _Connection:
    def __init__(self, rows):
        self._rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, statement, params=None):
        return _Result(self._rows)


def _rows():
    return [
        {
            "event_id": "e1",
            "site_id": "PLANT-A",
            "asset_id": "P-204",
            "console_id": "CONSOLE-EVAP",
            "tag_name": "PIT-100",
            "alarm_type": "Pressure",
            "state": "ACTIVE",
            "priority": "HIGH",
            "occurred_at": "2026-01-01T10:00:00+00:00",
            "received_at": "2026-01-01T10:01:00+00:00",
        },
        {
            "event_id": "e2",
            "site_id": "PLANT-A",
            "asset_id": "P-204",
            "console_id": "CONSOLE-EVAP",
            "tag_name": "PIT-100",
            "alarm_type": "Pressure",
            "state": "ACTIVE",
            "priority": "HIGH",
            "occurred_at": "2026-01-01T11:00:00+00:00",
            "received_at": "2026-01-01T11:01:00+00:00",
        },
    ]


def test_freshness_is_measured_against_the_cutoff(monkeypatch):
    monkeypatch.setattr(
        prediction_service, "get_conn", lambda: _Connection(_rows())
    )
    cutoff = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    result = prediction_service.predict_chattering_for_tag(
        "PLANT-A", "PIT-100", "P-204", "CONSOLE-EVAP", cutoff
    )
    assert result["data_freshness_minutes"] == 60.0


def test_freshness_ignores_other_tags(monkeypatch):
    rows = _rows() + [
        {
            "event_id": "e3",
            "site_id": "PLANT-A",
            "asset_id": "P-204",
            "console_id": "CONSOLE-EVAP",
            "tag_name": "OTHER-TAG",
            "alarm_type": "Level",
            "state": "ACTIVE",
            "priority": "LOW",
            "occurred_at": "2026-01-01T11:59:00+00:00",
            "received_at": "2026-01-01T11:59:30+00:00",
        }
    ]
    monkeypatch.setattr(prediction_service, "get_conn", lambda: _Connection(rows))
    cutoff = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    result = prediction_service.predict_chattering_for_tag(
        "PLANT-A", "PIT-100", "P-204", "CONSOLE-EVAP", cutoff
    )
    assert result["data_freshness_minutes"] == 60.0


def test_freshness_without_matching_scope_is_unknown(monkeypatch):
    monkeypatch.setattr(prediction_service, "get_conn", lambda: _Connection(_rows()))
    cutoff = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    result = prediction_service.predict_chattering_for_tag(
        "PLANT-A", "MISSING", "P-204", "CONSOLE-EVAP", cutoff
    )
    assert result["data_freshness_minutes"] is None
