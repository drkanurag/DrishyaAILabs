from backend.services.alarm_lifecycle import canonical_alarm_id


def test_delimiters_and_absent_fields_do_not_alias():
    values = [
        ("site", None, "c", "p", "PV"),
        ("site", "-", "c", "p", "PV"),
        ("site", "", "c", "p", "PV"),
        ("site", "a|b", "c", "p", "PV"),
        ("site", "a", "b|c", "p", "PV"),
        ("site", "a", "b", "Δ", "PV"),
    ]
    hashes = [canonical_alarm_id(*parts) for parts in values]
    assert len(set(hashes)) == len(values)
    assert all(h.startswith("v2:") and len(h) == 67 for h in hashes)


def test_migration_splits_aliased_events_but_preserves_acknowledged_instance():
    from runpy import run_path
    from types import SimpleNamespace

    migration = SimpleNamespace(
        **run_path("alembic/versions/0013_canonical_alarm_identity.py")
    )
    a = {
        "event_id": "activation-a",
        "site_id": "site",
        "asset_id": None,
        "console_id": "console",
        "tag_name": "tag",
        "alarm_type": "type",
        "state": "ACTIVE",
        "occurred_at": "2026-01-01T00:00:00+00:00",
        "received_at": "2026-01-01T00:00:00+00:00",
        "acknowledged_at": None,
        "acknowledged_by": None,
    }
    b = dict(a, event_id="activation-b", asset_id="-")
    c = dict(
        b,
        event_id="clearance-b",
        state="CLEARED",
        occurred_at="2026-01-01T01:00:00+00:00",
    )
    old = {
        "instance_id": "original",
        "canonical_alarm_id": "site|-|console|tag|type",
        "site_id": "site",
        "activation_event_id": a["event_id"],
        "clearance_event_id": c["event_id"],
        "acknowledged_at": "2026-01-01T00:30:00+00:00",
        "acknowledged_by": "operator",
    }
    _, updates, inserts, links = migration._plan(
        [a, b, c],
        [old],
        {e["event_id"]: "original" for e in [a, b, c]},
    )
    first, second = updates[0], inserts[0]
    assert first["instance_id"] == old["instance_id"]
    assert first["acknowledged_at"] == old["acknowledged_at"]
    assert first["acknowledged_by"] == old["acknowledged_by"]
    assert first["clearance_event_id"] is None
    assert second["clearance_event_id"] == c["event_id"]
    assert links[b["event_id"]] == links[c["event_id"]] == second["instance_id"]
    for e, r in [(a, first), (b, second)]:
        assert r["key"] == canonical_alarm_id(*(e[k] for k in migration._FIELDS))


def test_migration_refuses_to_discard_activation_after_aliased_clearance():
    from runpy import run_path

    import pytest

    plan = run_path("alembic/versions/0013_canonical_alarm_identity.py")["_plan"]

    def event(eid, asset, state, minute):
        return {
            "event_id": eid,
            "site_id": "site",
            "asset_id": asset,
            "console_id": "console",
            "tag_name": "tag",
            "alarm_type": "type",
            "state": state,
            "occurred_at": f"2026-01-01T00:{minute:02d}:00+00:00",
            "received_at": f"2026-01-01T00:{minute:02d}:00+00:00",
            "acknowledged_at": None,
            "acknowledged_by": None,
        }

    events = [
        event("a1", None, "ACTIVE", 0),
        event("b1", "-", "CLEARED", 1),
        event("a2", None, "ACTIVE", 2),
    ]
    old = [
        {
            "instance_id": activation,
            "canonical_alarm_id": "site|-|console|tag|type",
            "site_id": "site",
            "activation_event_id": activation,
            "clearance_event_id": clearance,
            "acknowledged_at": None,
            "acknowledged_by": None,
        }
        for activation, clearance in [("a1", "b1"), ("a2", None)]
    ]
    with pytest.raises(
        RuntimeError, match=r"orphan 1 existing instance ID.*restored backup"
    ):
        plan(events, old, {"a1": "a1", "b1": "a1", "a2": "a2"})
