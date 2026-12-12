"""Point-in-time features for chattering and alarm recurrence."""

from __future__ import annotations

import pandas as pd

from src.features.temporal_features import count_recent, recurrence_stats


def build_chattering_features(
    events: pd.DataFrame,
    cutoff: pd.Timestamp,
    tag_name: str,
    asset_id: str,
    console_id: str | None = None,
) -> dict[str, float | int]:
    """Build only from events strictly earlier than the prediction cutoff."""
    events = events.copy()
    events["occurred_at"] = pd.to_datetime(events["occurred_at"], errors="coerce", utc=True)
    cutoff_ts = pd.Timestamp(cutoff)
    if cutoff_ts.tzinfo is None:
        cutoff_ts = cutoff_ts.tz_localize("UTC")
    else:
        cutoff_ts = cutoff_ts.tz_convert("UTC")

    history = events[events["occurred_at"] < cutoff_ts]
    tag_history = history[history["tag_name"] == tag_name]
    asset_history = history[history["asset_id"] == asset_id] if "asset_id" in history.columns else history.iloc[0:0]
    console_history = (
        history[history["console_id"] == console_id]
        if console_id is not None and "console_id" in history.columns
        else history.iloc[0:0]
    )

    asset_10m = count_recent(asset_history, cutoff_ts, 10)
    asset_60m = count_recent(asset_history, cutoff_ts, 60)
    console_10m = count_recent(console_history, cutoff_ts, 10)
    console_60m = count_recent(console_history, cutoff_ts, 60)

    features: dict[str, float | int] = {
        "repeat_1m": count_recent(tag_history, cutoff_ts, 1),
        "repeat_5m": count_recent(tag_history, cutoff_ts, 5),
        "repeat_10m": count_recent(tag_history, cutoff_ts, 10),
        "repeat_30m": count_recent(tag_history, cutoff_ts, 30),
        "repeat_60m": count_recent(tag_history, cutoff_ts, 60),
        "asset_alarms_5m": count_recent(asset_history, cutoff_ts, 5),
        "asset_alarms_10m": asset_10m,
        "asset_recurrence_rate_60m": float(asset_60m / 60.0),
        "console_alarms_10m": console_10m,
        "console_alarms_60m": console_60m,
        "console_recurrence_rate_60m": float(console_60m / 60.0),
        "flood_intensity_10m": console_10m if console_id is not None else asset_10m,
        "historical_chattering_frequency": float(
            tag_history["is_chattering"].mean()
        ) if not tag_history.empty and "is_chattering" in tag_history.columns else 0.0,
        "unique_tags_asset": int(asset_history[
            (asset_history["occurred_at"] >= cutoff_ts - pd.Timedelta(minutes=30))
            & (asset_history["occurred_at"] < cutoff_ts)
        ]["tag_name"].nunique()) if not asset_history.empty else 0,
    }
    features.update(recurrence_stats(tag_history, cutoff_ts))
    features["active_alarm_duration"] = float(max(
        (cutoff_ts - tag_history["occurred_at"].max()).total_seconds() / 60.0,
        0.0,
    )) if not tag_history.empty else 0.0
    return features


def build_point_in_time_matrix(events: pd.DataFrame) -> pd.DataFrame:
    """Construct a leakage-free point-in-time feature matrix for a sorted event dataframe."""
    if events.empty:
        return pd.DataFrame()
    df = events.copy()
    df["occurred_at"] = pd.to_datetime(df["occurred_at"], errors="coerce", utc=True)
    df = df.dropna(subset=["occurred_at"]).sort_values("occurred_at").reset_index(drop=True)

    rows = []
    for idx, row in df.iterrows():
        cutoff = row["occurred_at"]
        tag_name = str(row["tag_name"])
        asset_id = str(row.get("asset_id") or "")
        console_id = str(row["console_id"]) if pd.notna(row.get("console_id")) else None
        prior = df.iloc[:idx]
        feats = build_chattering_features(prior, cutoff, tag_name, asset_id, console_id=console_id)
        rows.append(feats)
    return pd.DataFrame(rows, index=df.index)
