from datetime import datetime, timedelta

import pytest

from src.sagd_windows import (
    case_chattering_proxy,
    case_flood_crossing,
    duplicate_sensitivity,
    flood_episodes,
    percent_of_monitored_time,
    rolling_counts,
    union_intervals,
)


ORIGIN = datetime(2020, 12, 11, 12)


def test_case_chattering_includes_exact_60_second_boundary_but_not_61():
    assert case_chattering_proxy(
        [ORIGIN, ORIGIN + timedelta(seconds=30), ORIGIN + timedelta(seconds=60)]
    )
    assert not case_chattering_proxy(
        [ORIGIN, ORIGIN + timedelta(seconds=30), ORIGIN + timedelta(seconds=61)]
    )


def test_flood_threshold_requires_eleven_records_and_batches_ties():
    ten = [ORIGIN] * 10
    eleven = [ORIGIN] * 11

    assert not case_flood_crossing(ten)
    assert case_flood_crossing(eleven)
    assert list(rolling_counts(eleven, 600)) == [(ORIGIN, 11)]
    episodes = flood_episodes(eleven, window_seconds=600, threshold=10)
    assert episodes == [
        {
            "started_at": ORIGIN,
            "ended_at": ORIGIN + timedelta(minutes=10),
            "peak_count": 11,
        }
    ]


def test_rolling_window_rejects_non_positive_width():
    with pytest.raises(ValueError, match="positive"):
        list(rolling_counts([ORIGIN], 0))


def test_overlapping_flood_intervals_are_unioned_and_clipped():
    intervals = [
        (ORIGIN, ORIGIN + timedelta(minutes=10)),
        (ORIGIN + timedelta(minutes=5), ORIGIN + timedelta(minutes=15)),
    ]
    assert union_intervals(intervals) == [(ORIGIN, ORIGIN + timedelta(minutes=15))]
    assert union_intervals(
        intervals,
        start=ORIGIN + timedelta(minutes=7),
        end=ORIGIN + timedelta(minutes=12),
    ) == [(ORIGIN + timedelta(minutes=7), ORIGIN + timedelta(minutes=12))]


def test_unknown_monitoring_coverage_is_not_zero_percent():
    assert percent_of_monitored_time(20, None) is None
    assert percent_of_monitored_time(0, 100) == 0
    with pytest.raises(ValueError, match="coverage"):
        percent_of_monitored_time(101, 100)


def test_duplicate_sensitivity_keeps_source_rows_but_returns_distinct_times():
    distinct, repeats = duplicate_sensitivity(
        [
            (ORIGIN, "same"),
            (ORIGIN + timedelta(seconds=1), "same"),
            (ORIGIN + timedelta(seconds=2), "other"),
        ]
    )
    assert distinct == [ORIGIN, ORIGIN + timedelta(seconds=2)]
    assert repeats == 1
