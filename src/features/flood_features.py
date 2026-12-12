"""Alarm-flood intensity features."""

from __future__ import annotations

import pandas as pd

from src.features.temporal_features import count_recent


def build_flood_features(
    events: pd.DataFrame,
    cutoff: pd.Timestamp,
    asset_id: str | None = None,
    console_id: str | None = None,
) -> dict[str, int | float]:
    """Build trailing alarm-flood and scope-intensity features."""
    events = events.copy()
    events["occurred_at"] = pd.to_datetime(events["occurred_at"], errors="coerce")
    history = events[events["occurred_at"] < cutoff]
    scope = history
    if asset_id is not None:
        scope = scope[scope["asset_id"] == asset_id]
    elif console_id is not None:
        scope = scope[scope["console_id"] == console_id]

    return {
        "flood_intensity_10m": count_recent(scope, cutoff, 10),
        "flood_intensity_30m": count_recent(scope, cutoff, 30),
        "unique_alarm_tags_10m": int(scope[
            (scope["occurred_at"] >= cutoff - pd.Timedelta(minutes=10))
            & (scope["occurred_at"] < cutoff)
        ]["tag_name"].nunique()),
    }
