"""Point-in-time features for chattering and alarm recurrence (strictly causal, UTC-aware)."""

from __future__ import annotations

from collections import deque
from typing import Any

import numpy as np
import pandas as pd

from src.features.temporal_features import count_recent, recurrence_stats


def _compute_active_duration_minutes(tag_history: pd.DataFrame, cutoff_ts: pd.Timestamp) -> float:
    """Compute actual active-state duration from alarm lifecycle events (ACTIVE vs CLEARED)."""
    if tag_history.empty or "state" not in tag_history.columns:
        return 0.0
    ordered = tag_history.sort_values("occurred_at")
    last_state = str(ordered["state"].iloc[-1]).upper()
    if last_state == "CLEARED":
        return 0.0
    cleared = ordered[ordered["state"].astype(str).str.upper() == "CLEARED"]
    if cleared.empty:
        active_since = ordered["occurred_at"].iloc[0]
    else:
        last_clear = cleared["occurred_at"].max()
        after_clear = ordered[ordered["occurred_at"] > last_clear]
        if after_clear.empty:
            return 0.0
        active_since = after_clear["occurred_at"].iloc[0]
    return float(max((cutoff_ts - active_since).total_seconds() / 60.0, 0.0))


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
        "historical_chattering_frequency": float(tag_history["is_chattering"].mean())
        if not tag_history.empty and "is_chattering" in tag_history.columns
        else 0.0,
        "unique_tags_asset": int(
            asset_history[
                (asset_history["occurred_at"] >= cutoff_ts - pd.Timedelta(minutes=30))
                & (asset_history["occurred_at"] < cutoff_ts)
            ]["tag_name"].nunique()
        )
        if not asset_history.empty
        else 0,
    }
    features.update(recurrence_stats(tag_history, cutoff_ts))
    features["active_alarm_duration"] = _compute_active_duration_minutes(tag_history, cutoff_ts)
    return features


def build_point_in_time_matrix(events: pd.DataFrame) -> pd.DataFrame:
    """Construct a leakage-free point-in-time feature matrix using O(n) sliding queues per entity."""
    if events.empty:
        return pd.DataFrame()
    df = events.copy()
    df["occurred_at"] = pd.to_datetime(df["occurred_at"], errors="coerce", utc=True)
    df = df.dropna(subset=["occurred_at"]).sort_values("occurred_at").reset_index(drop=True)

    tag_times: dict[str, deque[float]] = {}
    asset_events: dict[str, deque[tuple[float, str]]] = {}
    console_times: dict[str, deque[float]] = {}
    tag_active_since: dict[str, float | None] = {}
    tag_chatter_sum: dict[str, tuple[int, int]] = {}

    has_state = "state" in df.columns
    has_chatter = "is_chattering" in df.columns

    # Batch-flush events with identical timestamps so strictly "< cutoff" holds
    rows: list[dict[str, Any]] = []
    ts_secs = (df["occurred_at"].astype("int64") // 10**9).to_numpy()
    n = len(df)
    i = 0

    while i < n:
        cur_t = float(ts_secs[i])
        j = i
        while j < n and float(ts_secs[j]) == cur_t:
            j += 1

        # Compute features for rows [i, j) strictly from prior timestamps (< cur_t)
        for k in range(i, j):
            row = df.iloc[k]
            tag_name = str(row["tag_name"])
            asset_id = str(row.get("asset_id", ""))
            console_id = str(row["console_id"]) if pd.notna(row.get("console_id")) else None

            tq = tag_times.get(tag_name)
            r1 = r5 = r10 = r30 = r60 = 0
            min_since_prev = 0.0
            avg_int = 0.0
            std_int = 0.0
            consec = 0
            if tq:
                for t in tq:
                    dt_min = (cur_t - t) / 60.0
                    if dt_min <= 60.0:
                        r60 += 1
                        if dt_min <= 30.0:
                            r30 += 1
                            if dt_min <= 10.0:
                                r10 += 1
                                if dt_min <= 5.0:
                                    r5 += 1
                                    if dt_min <= 1.0:
                                        r1 += 1
                t_list = list(tq)
                min_since_prev = float(max((cur_t - t_list[-1]) / 60.0, 0.0))
                if len(t_list) >= 2:
                    diffs = np.diff(t_list) / 60.0
                    avg_int = float(np.mean(diffs))
                    std_int = float(np.std(diffs))
                consec = len(t_list)

            aq = asset_events.get(asset_id)
            a5 = a10 = a60 = 0
            uniq_tags: set[str] = set()
            if aq:
                for t, tg in aq:
                    dt_min = (cur_t - t) / 60.0
                    if dt_min <= 60.0:
                        a60 += 1
                        if dt_min <= 30.0:
                            uniq_tags.add(tg)
                            if dt_min <= 10.0:
                                a10 += 1
                                if dt_min <= 5.0:
                                    a5 += 1

            cq = console_times.get(console_id) if console_id is not None else None
            c10 = c60 = 0
            if cq:
                for t in cq:
                    dt_min = (cur_t - t) / 60.0
                    if dt_min <= 60.0:
                        c60 += 1
                        if dt_min <= 10.0:
                            c10 += 1

            act_since = tag_active_since.get(tag_name)
            active_dur = float(max((cur_t - act_since) / 60.0, 0.0)) if act_since is not None else 0.0
            csum, ccnt = tag_chatter_sum.get(tag_name, (0, 0))
            hist_freq = float(csum / ccnt) if ccnt > 0 else 0.0

            rows.append(
                {
                    "repeat_1m": r1,
                    "repeat_5m": r5,
                    "repeat_10m": r10,
                    "repeat_30m": r30,
                    "repeat_60m": r60,
                    "asset_alarms_5m": a5,
                    "asset_alarms_10m": a10,
                    "asset_recurrence_rate_60m": float(a60 / 60.0),
                    "console_alarms_10m": c10,
                    "console_alarms_60m": c60,
                    "console_recurrence_rate_60m": float(c60 / 60.0),
                    "flood_intensity_10m": c10 if console_id is not None else a10,
                    "historical_chattering_frequency": hist_freq,
                    "unique_tags_asset": len(uniq_tags),
                    "minutes_since_previous": min_since_prev,
                    "average_recurrence_interval": avg_int,
                    "recurrence_interval_std": std_int,
                    "consecutive_repeat_count": consec,
                    "active_alarm_duration": active_dur,
                }
            )

        # Update histories after computing features for the timestamp batch
        for k in range(i, j):
            row = df.iloc[k]
            tag_name = str(row["tag_name"])
            asset_id = str(row.get("asset_id", ""))
            console_id = str(row["console_id"]) if pd.notna(row.get("console_id")) else None

            tq = tag_times.setdefault(tag_name, deque())
            tq.append(cur_t)
            while tq and (cur_t - tq[0]) > 86400.0:
                tq.popleft()

            aq = asset_events.setdefault(asset_id, deque())
            aq.append((cur_t, tag_name))
            while aq and (cur_t - aq[0][0]) > 3600.0:
                aq.popleft()

            if console_id is not None:
                cq = console_times.setdefault(console_id, deque())
                cq.append(cur_t)
                while cq and (cur_t - cq[0]) > 3600.0:
                    cq.popleft()

            if has_state:
                st = str(row["state"]).upper()
                if st == "CLEARED":
                    tag_active_since[tag_name] = None
                elif tag_active_since.get(tag_name) is None:
                    tag_active_since[tag_name] = cur_t

            if has_chatter:
                prev_s, prev_c = tag_chatter_sum.get(tag_name, (0, 0))
                tag_chatter_sum[tag_name] = (prev_s + int(row["is_chattering"]), prev_c + 1)

        i = j

    return pd.DataFrame(rows)
