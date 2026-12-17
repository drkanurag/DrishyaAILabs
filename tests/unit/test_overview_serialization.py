import json
from contextlib import contextmanager
from datetime import datetime, timezone

from backend.services import analytics


def test_activation_timestamps_are_serializable(monkeypatch):
    stamp = datetime(2026, 1, 1, tzinfo=timezone.utc)

    class Connection:
        def execute(self, query, params):
            return [
                {"event_id": "event-1", "occurred_at": stamp, "acknowledged_at": stamp}
            ]

    @contextmanager
    def connection():
        yield Connection()

    monkeypatch.setattr(analytics, "get_conn", connection)
    rows = analytics.unresolved_alarms("site-1")
    assert json.loads(json.dumps(rows))[0]["acknowledged_at"] == stamp.isoformat()
