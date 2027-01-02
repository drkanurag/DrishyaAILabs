"""Window calculations for timestamp-only historical alarm observations."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Iterable, TypedDict


class FloodEpisode(TypedDict):
    started_at: datetime
    ended_at: datetime
    peak_count: int


def rolling_counts(
    times: Iterable[datetime], window_seconds: int
) -> Iterable[tuple[datetime, int]]:
    """Yield the count in each closed-left window [t-window, t], grouped by time."""
    if window_seconds <= 0:
        raise ValueError("Window must be positive.")
    ordered = sorted(times)
    if not ordered:
        return
    width = timedelta(seconds=window_seconds)
    left = 0
    right = 0
    while right < len(ordered):
        timestamp = ordered[right]
        while right < len(ordered) and ordered[right] == timestamp:
            right += 1
        while timestamp - ordered[left] > width:
            left += 1
        yield timestamp, right - left


def peak_count(times: Iterable[datetime], window_seconds: int) -> int:
    return max((count for _, count in rolling_counts(times, window_seconds)), default=0)


def case_chattering_proxy(times: Iterable[datetime]) -> bool:
    """Return whether 3+ same-tag observations fit in a closed 60-second window."""
    return peak_count(times, 60) >= 3


def case_flood_crossing(times: Iterable[datetime]) -> bool:
    """Return whether more than 10 observations fit in a closed 10-minute window."""
    return peak_count(times, 600) > 10


def flood_episodes(
    times: Iterable[datetime],
    *,
    window_seconds: int = 600,
    threshold: int = 10,
) -> list[FloodEpisode]:
    """Build unioned flood intervals; counts use [t-window, t] boundary semantics."""
    if window_seconds <= 0:
        raise ValueError("Window must be positive.")
    if threshold < 0:
        raise ValueError("Threshold cannot be negative.")
    ordered = sorted(times)
    if not ordered:
        return []

    width = timedelta(seconds=window_seconds)
    left = 0
    intervals: list[tuple[datetime, datetime, int]] = []
    right = 0
    while right < len(ordered):
        timestamp = ordered[right]
        while right < len(ordered) and ordered[right] == timestamp:
            right += 1
        while timestamp - ordered[left] > width:
            left += 1
        count = right - left
        if count > threshold:
            first_contributor = ordered[right - threshold - 1]
            intervals.append((timestamp, first_contributor + width, count))

    merged: list[FloodEpisode] = []
    for start, end, peak in intervals:
        if merged and start <= merged[-1]["ended_at"]:
            merged[-1]["ended_at"] = max(merged[-1]["ended_at"], end)
            merged[-1]["peak_count"] = max(merged[-1]["peak_count"], peak)
        else:
            merged.append({"started_at": start, "ended_at": end, "peak_count": peak})
    return merged


def union_intervals(
    intervals: Iterable[tuple[datetime, datetime]],
    *,
    start: datetime | None = None,
    end: datetime | None = None,
) -> list[tuple[datetime, datetime]]:
    clipped = []
    for left, right in intervals:
        left = max(left, start) if start is not None else left
        right = min(right, end) if end is not None else right
        if left < right:
            clipped.append((left, right))
    clipped.sort()
    merged: list[tuple[datetime, datetime]] = []
    for left, right in clipped:
        if merged and left <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], right))
        else:
            merged.append((left, right))
    return merged


def percent_of_monitored_time(
    flood_seconds: float, monitored_seconds: float | None
) -> float | None:
    if monitored_seconds is None or monitored_seconds <= 0:
        return None
    if not 0 <= flood_seconds <= monitored_seconds:
        raise ValueError("Invalid flood and coverage intervals.")
    return 100.0 * flood_seconds / monitored_seconds


def flood_rate_per_1000_hours(
    flood_bins: int, monitored_hours: float | None
) -> float | None:
    if monitored_hours is None or monitored_hours <= 0:
        return None
    return 1000.0 * flood_bins / monitored_hours


def duplicate_sensitivity(
    observations: Iterable[tuple[datetime, str]],
) -> tuple[list[datetime], int]:
    """Keep the first source row per fingerprint and report repeated row count."""
    rows = list(observations)
    seen: set[str] = set()
    distinct: list[datetime] = []
    repeated = 0
    for timestamp, fingerprint in rows:
        if fingerprint in seen:
            repeated += 1
        else:
            seen.add(fingerprint)
            distinct.append(timestamp)
    return distinct, repeated
