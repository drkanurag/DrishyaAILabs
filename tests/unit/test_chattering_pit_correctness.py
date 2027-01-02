"""Regression tests for point-in-time ordering, canonical identity, labels, and 60s windowing."""

from __future__ import annotations

import random

import pandas as pd
import pytest

from src.features.chattering_features import (
    History,
    build_chattering_features,
    build_point_in_time_matrix,
    canonical_key,
    eligible_forward_labels,
    features,
    has_60_second_repetition,
    label_forward_chattering,
    rolling_peak,
)


def _reference_row_features(
    events: pd.DataFrame, query_idx: int
) -> dict[str, int | float]:
    """Independent brute-force chronological reference for one row."""
    df = events.copy()
    df["occurred_at"] = pd.to_datetime(
        df["occurred_at"], utc=True, format="mixed", errors="coerce"
    )
    has_received = "received_at" in df.columns
    if has_received:
        df["received_at"] = pd.to_datetime(
            df["received_at"], utc=True, format="mixed", errors="coerce"
        )
    for col, default in dict(
        site_id="", state="ACTIVE", asset_id="", console_id="", alarm_type=""
    ).items():
        df[col] = df[col].fillna(default) if col in df else default
    df = df.dropna(subset=["occurred_at"]).sort_values("occurred_at", kind="stable")
    df = df.reset_index(drop=True)
    q = df.iloc[query_idx]
    q_ts = q["occurred_at"].timestamp()

    avail = df[df["occurred_at"] < q["occurred_at"]].copy()
    if has_received:
        avail = avail[
            avail["received_at"].notna() & (avail["received_at"] <= q["occurred_at"])
        ]
    avail = avail.sort_values("occurred_at", kind="stable")

    q_id = canonical_key(
        q["site_id"], q["asset_id"], q["console_id"], q["tag_name"], q["alarm_type"]
    )
    h_tag, h_asset, h_console = History(), History(), History()
    for row in avail.itertuples():
        ts = row.occurred_at.timestamp()
        state = str(row.state).upper()
        if row.site_id != q["site_id"]:
            continue
        r_id = canonical_key(
            row.site_id, row.asset_id, row.console_id, row.tag_name, row.alarm_type
        )
        if r_id == q_id:
            h_tag.add(ts, row.tag_name, state)
        if row.asset_id == q["asset_id"]:
            h_asset.add(ts, row.tag_name, state)
        if row.console_id == q["console_id"]:
            h_console.add(ts, row.tag_name, state)
    return features(h_tag, h_asset, h_console, q_ts)


def test_late_arrival_preserves_occurrence_order() -> None:
    rows = [
        ("ACTIVE", "00:00:00", "00:20:00"),
        ("ACTIVE", "00:10:00", "00:10:00"),
        ("QUERY", "00:21:00", "00:21:00"),
    ]
    events = pd.DataFrame(
        [
            {
                "site_id": "S1",
                "asset_id": "A1",
                "console_id": "C1",
                "tag_name": "T1",
                "state": state,
                "occurred_at": f"2026-01-01T{occurred}Z",
                "received_at": f"2026-01-01T{received}Z",
            }
            for state, occurred, received in rows
        ]
    )
    result = build_point_in_time_matrix(events).iloc[-1]
    assert result["average_recurrence_interval"] == pytest.approx(10.0)
    assert result["minutes_since_previous"] == pytest.approx(11.0)
    assert result["recurrence_interval_std"] >= 0.0


def test_late_cleared_event_restores_exact_active_duration_and_clear_time() -> None:
    events = pd.DataFrame(
        [
            {
                "site_id": "S1",
                "asset_id": "A1",
                "console_id": "C1",
                "tag_name": "T1",
                "state": "ACTIVE",
                "occurred_at": "2026-01-01T00:00:00Z",
                "received_at": "2026-01-01T00:00:00Z",
            },
            {
                "site_id": "S1",
                "asset_id": "A1",
                "console_id": "C1",
                "tag_name": "T1",
                "state": "CLEARED",
                "occurred_at": "2026-01-01T00:05:00Z",
                "received_at": "2026-01-01T00:18:00Z",
            },
            {
                "site_id": "S1",
                "asset_id": "A1",
                "console_id": "C1",
                "tag_name": "T1",
                "state": "ACTIVE",
                "occurred_at": "2026-01-01T00:10:00Z",
                "received_at": "2026-01-01T00:10:00Z",
            },
            {
                "site_id": "S1",
                "asset_id": "A1",
                "console_id": "C1",
                "tag_name": "T1",
                "state": "QUERY",
                "occurred_at": "2026-01-01T00:20:00Z",
                "received_at": "2026-01-01T00:20:00Z",
            },
        ]
    )
    matrix = build_point_in_time_matrix(events)
    before_clear = matrix.iloc[2]
    after_clear = matrix.iloc[3]
    # At 00:10 the late clear has not arrived yet.
    assert before_clear["minutes_since_clear"] == -1
    assert before_clear["active_alarm_duration"] == pytest.approx(10.0)
    # At 00:20 the 00:05 clear has arrived, so active started at 00:10 (duration=10m, since_clear=15m).
    assert after_clear["minutes_since_clear"] == pytest.approx(15.0)
    assert after_clear["active_alarm_duration"] == pytest.approx(10.0)


def test_randomized_streams_match_chronological_reference() -> None:
    rng = random.Random(42)
    base = pd.Timestamp("2026-02-01T00:00:00Z")
    for seed_idx in range(10):
        rows = []
        for _ in range(35):
            occ_min = rng.randint(0, 60)
            recv_delay = rng.choice([0, 0, 2, 5, 15, 30])
            occ = base + pd.Timedelta(minutes=occ_min)
            recv = occ + pd.Timedelta(minutes=recv_delay)
            rows.append(
                {
                    "site_id": rng.choice(["S1", "S2"]),
                    "asset_id": rng.choice(["A1", "A2"]),
                    "console_id": rng.choice(["C1", "C2"]),
                    "tag_name": rng.choice(["T1", "T2"]),
                    "alarm_type": rng.choice(["Pressure", "Level"]),
                    "state": rng.choice(["ACTIVE", "ACTIVE", "CLEARED"]),
                    "occurred_at": occ.isoformat(),
                    "received_at": recv.isoformat(),
                }
            )
        events = pd.DataFrame(rows)
        matrix = build_point_in_time_matrix(events)
        assert (matrix["average_recurrence_interval"] >= 0).all()
        assert (matrix["minutes_since_previous"] >= 0).all()
        assert (matrix["recurrence_interval_std"] >= 0).all()
        for idx in range(len(matrix)):
            ref = _reference_row_features(events, idx)
            actual = matrix.iloc[idx].to_dict()
            for key, expected_val in ref.items():
                assert actual[key] == pytest.approx(expected_val, abs=1e-9), (
                    f"seed={seed_idx} idx={idx} key={key}: {actual[key]} != {expected_val}"
                )


def test_missing_received_at_and_timezone_normalization_and_batch_parity() -> None:
    events = pd.DataFrame(
        [
            {
                "site_id": "S1",
                "asset_id": "A1",
                "console_id": "C1",
                "tag_name": "T1",
                "alarm_type": "Pressure",
                "state": "ACTIVE",
                "occurred_at": "2026-01-01T05:30:00+05:30",  # 00:00 UTC
                "received_at": "2026-01-01T00:05:00Z",
            },
            {
                "site_id": "S1",
                "asset_id": "A1",
                "console_id": "C1",
                "tag_name": "T1",
                "alarm_type": "Pressure",
                "state": "ACTIVE",
                "occurred_at": "2026-01-01T00:02:00Z",
                "received_at": None,  # unknown receipt -> excluded
            },
            {
                "site_id": "S1",
                "asset_id": "A1",
                "console_id": "C1",
                "tag_name": "T1",
                "alarm_type": "Pressure",
                "state": "QUERY",
                "occurred_at": "2026-01-01T00:10:00Z",
                "received_at": "2026-01-01T00:10:00Z",
            },
        ]
    )
    batch = build_point_in_time_matrix(events).iloc[-1].to_dict()
    single = build_chattering_features(
        events.iloc[:2],
        cutoff="2026-01-01T00:10:00Z",
        tag_name="T1",
        asset_id="A1",
        console_id="C1",
        alarm_type="Pressure",
    )
    assert batch["repeat_30m"] == 1
    assert single["repeat_30m"] == 1
    assert batch["minutes_since_previous"] == pytest.approx(10.0)
    assert single == pytest.approx(batch)


def test_canonical_identity_isolates_site_asset_console_and_alarm_type() -> None:
    events = pd.DataFrame(
        [
            dict(
                site_id="S2",
                asset_id="A1",
                console_id="C1",
                tag_name="PT-101",
                alarm_type="Pressure",
                state="ACTIVE",
                occurred_at="2026-01-01T00:00:00Z",
            ),
            dict(
                site_id="S1",
                asset_id="A2",
                console_id="C1",
                tag_name="PT-101",
                alarm_type="Pressure",
                state="ACTIVE",
                occurred_at="2026-01-01T00:01:00Z",
            ),
            dict(
                site_id="S1",
                asset_id="A1",
                console_id="C2",
                tag_name="PT-101",
                alarm_type="Pressure",
                state="ACTIVE",
                occurred_at="2026-01-01T00:02:00Z",
            ),
            dict(
                site_id="S1",
                asset_id="A1",
                console_id="C1",
                tag_name="PT-101",
                alarm_type="Level",
                state="ACTIVE",
                occurred_at="2026-01-01T00:03:00Z",
            ),
            dict(
                site_id="S1",
                asset_id="A1",
                console_id="C1",
                tag_name="PT-101",
                alarm_type="Pressure",
                state="QUERY",
                occurred_at="2026-01-01T00:10:00Z",
            ),
        ]
    )
    row = build_point_in_time_matrix(events).iloc[-1]
    assert row["repeat_30m"] == 0
    assert row["asset_alarms_10m"] == 2
    assert row["console_alarms_10m"] == 2


def test_forward_labels_mark_truncated_horizon_as_unknown() -> None:
    events = pd.DataFrame(
        [
            dict(
                site_id="S1",
                asset_id="A1",
                console_id="C1",
                tag_name="T1",
                alarm_type="Pressure",
                state="ACTIVE",
                occurred_at="2026-01-01T11:00:00Z",
            ),
            dict(
                site_id="S1",
                asset_id="A1",
                console_id="C1",
                tag_name="T1",
                alarm_type="Pressure",
                state="ACTIVE",
                occurred_at="2026-01-01T11:10:00Z",
            ),
            dict(
                site_id="S1",
                asset_id="A1",
                console_id="C1",
                tag_name="T1",
                alarm_type="Pressure",
                state="ACTIVE",
                occurred_at="2026-01-01T11:20:00Z",
            ),
            dict(
                site_id="S1",
                asset_id="A1",
                console_id="C1",
                tag_name="T1",
                alarm_type="Pressure",
                state="ACTIVE",
                occurred_at="2026-01-01T11:50:00Z",
            ),
        ]
    )
    eligible = eligible_forward_labels(
        events["occurred_at"], "2026-01-01T12:00:00Z", horizon_minutes=30
    )
    assert eligible.tolist() == [True, True, True, False]
    labels = label_forward_chattering(
        events, horizon_minutes=30, min_activations=3, coverage_end="2026-01-01T12:00:00Z"
    )
    assert labels.iloc[0] == 1
    assert labels.iloc[1] == 0
    assert labels.iloc[2] == 0
    assert pd.isna(labels.iloc[3])


def test_rolling_peak_60_second_boundaries() -> None:
    # Exactly 60s closed window counts all 3.
    assert has_60_second_repetition([0.0, 30.0, 60.0]) is True
    # 60.001s exceeds the closed 60s window.
    assert has_60_second_repetition([0.0, 30.0, 60.001]) is False
    assert rolling_peak([59.0, 60.0, 119.0], 60.0) == 3
    assert rolling_peak([10.0, 10.0, 10.0], 60.0) == 3
