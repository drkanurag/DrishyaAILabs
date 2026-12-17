from datetime import datetime, timezone

import pytest

from backend.services.connectors import connector_config, detect_out_of_order
from backend.services.correlation import AlarmEvent, evidence_groups, load_evidence


def test_connector_config_rejects_inline_credentials_and_endpoint_urls():
    for config in [dict(password=object()), {"endpoint": "https://example.test"}]:
        with pytest.raises(ValueError):
            connector_config(config)
    assert connector_config({"source_ref": "approved-source"}) == {
        "source_ref": "approved-source"
    }


def test_out_of_order_uses_arrival_order_and_actual_timestamp():
    rows = [
        {"event_id": "first", "occurred_at": "2026-01-01T12:00:00+00:00"},
        {"event_id": "late", "occurred_at": "2026-01-01T12:30:00+01:00"},
    ]
    assert detect_out_of_order(rows) == [{"event_id": "late", "reason": "out of order"}]


def test_tied_first_alarm_does_not_invent_temporal_rank():
    when = datetime(2026, 1, 1, tzinfo=timezone.utc)
    result = evidence_groups(
        [
            AlarmEvent("e2", "B", "b", None, when),
            AlarmEvent("e1", "A", "a", None, when),
        ],
        [
            {
                "relationship_id": "r",
                "source_asset_id": "b",
                "target_asset_id": "a",
                "relationship_type": "PROCESS",
                "direction": "DOWNSTREAM",
                "provenance": "AUTHORIZED_REGISTRY",
            }
        ],
        10,
    )
    g = result["groups"][0]
    assert g["first_out"] is None
    assert [row["position"] for row in g["sequence"]] == [1, 1]
    assert g["asset_links"][0]["relationship_id"] == "r"


def test_evidence_rejects_unknown_site_event():
    class NoRows:
        def execute(self, statement, args):
            assert "e.site_id=:p0" in statement
            assert args == ("site-a", "other-event")
            return self

        def fetchall(self):
            return []

    with pytest.raises(LookupError):
        load_evidence(NoRows(), "site-a", ["other-event"])


def test_cross_site_connector_conflict_keeps_original_config():
    import sqlite3

    from backend.services.governance import connector_upsert

    raw = sqlite3.connect(":memory:")
    raw.row_factory = sqlite3.Row
    raw.execute(
        "CREATE TABLE connector_configs(id INTEGER,connector_id TEXT PRIMARY KEY,"
        "site_id TEXT,kind TEXT,name TEXT,config TEXT,read_only BOOLEAN,enabled BOOLEAN,"
        "created_by TEXT,created_at TEXT,last_health TEXT,last_checked_at TEXT)"
    )
    row = ("existing", "site-b", "rest", "original", "{}")
    raw.execute(
        "INSERT INTO connector_configs(connector_id,site_id,kind,name,config)"
        " VALUES (?,?,?,?,?)",
        row,
    )

    class Conn:
        def execute(self, statement, args):
            return raw.execute(statement, {f"p{i}": a for i, a in enumerate(args)})

    with pytest.raises(LookupError):
        connector_upsert(
            Conn(),
            "site-a",
            {"username": "admin", "role": "admin"},
            {
                "connector_id": "existing",
                "kind": "rest",
                "name": "overwrite",
                "config": {},
            },
        )
    assert (
        tuple(
            raw.execute(
                "SELECT connector_id,site_id,kind,name,config FROM connector_configs"
            ).fetchone()
        )
        == row
    )


def test_rest_connector_checks_real_read_without_leaking_errors():
    from backend.services.connectors import RestReadOnlyConnector

    def unavailable():
        raise RuntimeError("private provider detail")

    adapter = RestReadOnlyConnector(unavailable)
    adapter.connect()
    assert adapter.health().ok is False
    assert "private" not in adapter.health().message
    working = RestReadOnlyConnector(lambda: [])
    working.connect()
    assert working.health().ok is True
