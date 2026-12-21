"""Regression tests for historical receipt-time leakage (DR-002).

An event that occurred before a historical cutoff but arrived after it must not
be visible to point-in-time inference at that cutoff.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import pytest

from backend.app.config import settings
from backend.core.database import database_engine, get_conn, init_database
from backend.services.prediction_service import predict_chattering_for_tag
from src.features.chattering_features import build_chattering_features

SITE = "receipt-test"


def test_feature_builder_excludes_late_arrival():
    events = pd.DataFrame(
        [
            # On time: occurred and received before the 10:10 cutoff.
            {
                "occurred_at": "2025-01-01 10:00:00+00:00",
                "received_at": "2025-01-01 10:01:00+00:00",
                "tag_name": "T-1",
                "asset_id": "A-1",
                "console_id": "C-1",
                "site_id": SITE,
                "state": "ACTIVE",
            },
            # Late: occurred 10:05 but received 10:20, after the cutoff.
            {
                "occurred_at": "2025-01-01 10:05:00+00:00",
                "received_at": "2025-01-01 10:20:00+00:00",
                "tag_name": "T-1",
                "asset_id": "A-1",
                "console_id": "C-1",
                "site_id": SITE,
                "state": "ACTIVE",
            },
        ]
    )
    cutoff = pd.Timestamp("2025-01-01 10:10:00+00:00")
    features = build_chattering_features(events, cutoff, "T-1", "A-1", "C-1")
    # Only the on-time activation is available. The late arrival must not leak.
    assert features["repeat_10m"] == 1
    assert features["repeat_30m"] == 1


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings, "DATABASE_URL", "sqlite:///" + str(tmp_path / "leak.db")
    )
    monkeypatch.setattr(settings, "ENVIRONMENT", "TEST")
    monkeypatch.setattr(settings, "SEED", False)
    monkeypatch.setattr(settings, "REDIS_URL", None)
    database_engine(settings.DATABASE_URL)
    init_database()
    with get_conn() as db:
        db.execute(
            "INSERT INTO sites(site_id,name,region,timezone,environment,created_at) VALUES (:p0,:p1,NULL,'UTC','SIMULATION',:p2)",
            (SITE, "Receipt test", datetime.now(timezone.utc).isoformat()),
        )
    yield
    database_engine(settings.DATABASE_URL).dispose()


def _insert(event_id, occurred_at, received_at, state="ACTIVE"):
    with get_conn() as db:
        db.execute(
            "INSERT INTO alarm_events(event_id,source_event_id,site_id,asset_id,console_id,tag_name,alarm_type,state,priority,message,occurred_at,received_at,provenance,raw_payload) "
            "VALUES (:p0,:p1,:p2,'A-1','C-1','T-1','Pressure',:p3,'HIGH',NULL,:p4,:p5,'SIMULATION','{}')",
            (event_id, event_id, SITE, state, occurred_at, received_at),
        )


def test_query_excludes_events_received_after_cutoff(isolated_db):
    # Three on-time activations within the 30 minute window before the cutoff.
    _insert("e1", "2025-01-01T09:50:00+00:00", "2025-01-01T09:51:00+00:00")
    _insert("e2", "2025-01-01T09:55:00+00:00", "2025-01-01T09:56:00+00:00")
    _insert("e3", "2025-01-01T10:05:00+00:00", "2025-01-01T10:06:00+00:00")
    # A fourth activation occurred at 10:00 but arrived at 10:20.
    _insert("late", "2025-01-01T10:00:00+00:00", "2025-01-01T10:20:00+00:00")

    result = predict_chattering_for_tag(
        site_id=SITE,
        tag_name="T-1",
        asset_id="A-1",
        console_id="C-1",
        cutoff=datetime(2025, 1, 1, 10, 10, tzinfo=timezone.utc),
    )

    assert result["historical_evidence"]["repeat_30m"] == 3
    assert result["prediction"] == "CHATTERING_OBSERVED"


def test_cutoff_after_arrival_includes_event(isolated_db):
    # All three arrived before the 10:30 cutoff and fall in its 30 minute window.
    _insert("e1", "2025-01-01T10:05:00+00:00", "2025-01-01T10:06:00+00:00")
    _insert("e2", "2025-01-01T10:10:00+00:00", "2025-01-01T10:11:00+00:00")
    _insert("e3", "2025-01-01T10:20:00+00:00", "2025-01-01T10:21:00+00:00")
    # Still late relative to 10:30, so it must remain excluded.
    _insert("e4", "2025-01-01T10:25:00+00:00", "2025-01-01T10:40:00+00:00")

    result = predict_chattering_for_tag(
        site_id=SITE,
        tag_name="T-1",
        asset_id="A-1",
        console_id="C-1",
        cutoff=datetime(2025, 1, 1, 10, 30, tzinfo=timezone.utc),
    )

    # The three arrived events are observable; the still-late one is not.
    assert result["historical_evidence"]["repeat_30m"] == 3


def test_batch_matrix_excludes_late_arrivals_at_cutoff():
    from src.features.chattering_features import build_point_in_time_matrix

    events = pd.DataFrame(
        [
            {
                "occurred_at": "2025-01-01 10:05:00+00:00",
                "received_at": "2025-01-01 10:20:00+00:00",
                "tag_name": "T-1",
                "asset_id": "A-1",
                "console_id": "C-1",
                "site_id": SITE,
                "state": "ACTIVE",
            },
            {
                "occurred_at": "2025-01-01 10:10:00+00:00",
                "received_at": "2025-01-01 10:10:00+00:00",
                "tag_name": "T-1",
                "asset_id": "A-1",
                "console_id": "C-1",
                "site_id": SITE,
                "state": "ACTIVE",
            },
            {
                "occurred_at": "2025-01-01 10:25:00+00:00",
                "received_at": "2025-01-01 10:25:00+00:00",
                "tag_name": "T-1",
                "asset_id": "A-1",
                "console_id": "C-1",
                "site_id": SITE,
                "state": "ACTIVE",
            },
        ]
    )
    matrix = build_point_in_time_matrix(events)
    assert matrix.iloc[1]["repeat_30m"] == 0
    assert matrix.iloc[2]["repeat_30m"] == 2
