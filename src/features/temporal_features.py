"""Trailing-window temporal features built without future-event leakage."""

from __future__ import annotations

import pandas as pd


def _to_utc_series(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, errors="coerce", utc=True)


def _to_utc_ts(ts: pd.Timestamp) -> pd.Timestamp:
    t = pd.Timestamp(ts)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def count_recent(frame: pd.DataFrame, cutoff: pd.Timestamp, minutes: int) -> int:
    """Count events in the trailing window ending immediately before cutoff."""
    if frame.empty:
        return 0
    cutoff_ts = _to_utc_ts(cutoff)
    start = cutoff_ts - pd.Timedelta(minutes=minutes)
    occurred = _to_utc_series(frame["occurred_at"])
    return int(((occurred >= start) & (occurred < cutoff_ts)).sum())


def recurrence_stats(frame: pd.DataFrame, cutoff: pd.Timestamp) -> dict[str, float]:
    """Calculate recurrence timing from prior occurrences only."""
    if frame.empty:
        return {
            "minutes_since_previous": 0.0,
            "average_recurrence_interval": 0.0,
            "recurrence_interval_std": 0.0,
            "consecutive_repeat_count": 0,
        }
    cutoff_ts = _to_utc_ts(cutoff)
    times = _to_utc_series(frame["occurred_at"]).dropna()
    times = times[times < cutoff_ts].sort_values()
    if times.empty:
        return {
            "minutes_since_previous": 0.0,
            "average_recurrence_interval": 0.0,
            "recurrence_interval_std": 0.0,
            "consecutive_repeat_count": 0,
        }

    intervals = times.diff().dropna().dt.total_seconds().div(60.0)
    # Count consecutive repeats at the tail of history within 10-minute gaps
    diffs = times.diff().fillna(pd.Timedelta(minutes=0))
    consecutive = 0
    for delta in reversed(diffs.iloc[1:].tolist()):
        if delta <= pd.Timedelta(minutes=10):
            consecutive += 1
        else:
            break

    return {
        "minutes_since_previous": float((cutoff_ts - times.iloc[-1]).total_seconds() / 60.0),
        "average_recurrence_interval": float(intervals.mean()) if not intervals.empty else 0.0,
        "recurrence_interval_std": float(intervals.std(ddof=0)) if not intervals.empty else 0.0,
        "consecutive_repeat_count": int(consecutive),
    }
