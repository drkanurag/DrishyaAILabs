"""Single-pass, site-scoped trailing history. Equal timestamps are one batch."""

from collections import defaultdict
from bisect import bisect_left
import heapq
from math import sqrt
import pandas as pd


class History:
    def __init__(self):
        self.times = []
        self.tags = []
        self.last_clear = None
        self.active = None
        self.streak = self.squares = self.bursts = 0

    def add(self, ts, tag, state):
        if state == "CLEARED":
            self.last_clear = ts
            self.active = None
        if state != "ACTIVE":
            return
        if self.active is None:
            self.active = ts
        if self.times:
            gap = ts - self.times[-1]
            self.squares += gap * gap
            self.streak = self.streak + 1 if gap <= 600 else 0
        self.times.append(ts)
        self.tags.append(tag)
        self.bursts += int(self.count(ts, 30) >= 3)

    def count(self, ts, m):
        return len(self.times) - bisect_left(self.times, ts - 60 * m)

    def diversity(self, ts):
        return len(set(self.tags[bisect_left(self.times, ts - 1800) :]))


def features(t, a, c, ts):
    n = len(t.times)
    mean = (t.times[-1] - t.times[0]) / (n - 1) if n > 1 else 0
    return {
        **{f"repeat_{m}m": t.count(ts, m) for m in (1, 5, 10, 30, 60)},
        "asset_alarms_5m": a.count(ts, 5),
        "asset_alarms_10m": a.count(ts, 10),
        "asset_recurrence_rate_60m": a.count(ts, 60) / 60,
        "console_alarms_10m": c.count(ts, 10),
        "console_alarms_60m": c.count(ts, 60),
        "console_recurrence_rate_60m": c.count(ts, 60) / 60,
        "flood_intensity_10m": c.count(ts, 10) if c is not None else a.count(ts, 10),
        "historical_chattering_frequency": t.bursts / max(n, 1),
        "unique_tags_asset": a.diversity(ts),
        "unique_tags_console": c.diversity(ts),
        "minutes_since_previous": (ts - t.times[-1]) / 60 if n else 0,
        "average_recurrence_interval": mean / 60,
        "recurrence_interval_std": sqrt(max(0, t.squares / max(n - 1, 1) - mean**2))
        / 60,
        "consecutive_repeat_count": t.streak,
        "active_alarm_duration": (ts - t.active) / 60 if t.active is not None else 0,
        "minutes_since_clear": (ts - t.last_clear) / 60
        if t.last_clear is not None
        else -1,
        "utc_hour": int(ts // 3600 % 24),
    }


def build_point_in_time_matrix(events):
    if events.empty:
        return pd.DataFrame()
    df = events.copy()
    df["occurred_at"] = pd.to_datetime(
        df.occurred_at, utc=True, format="mixed", errors="coerce"
    )
    has_received = "received_at" in df.columns
    if has_received:
        df["received_at"] = pd.to_datetime(
            df["received_at"], utc=True, format="mixed", errors="coerce"
        )
    for name, default in dict(
        site_id="", state="ACTIVE", asset_id="", console_id=""
    ).items():
        df[name] = df[name].fillna(default) if name in df else default
    df = df.dropna(subset=["occurred_at"]).sort_values("occurred_at", kind="stable")
    histories = defaultdict(History)
    rows = []
    # When received_at is present, hold events in a min-heap keyed by receipt
    # time so late-arriving records never leak into earlier cutoffs.
    delayed: list[tuple[float, int, float, list[History], str, str]] = []
    pending = []
    last = None
    seq = 0
    for row in df.itertuples():
        ts = row.occurred_at.timestamp()
        if last != ts:
            for histories_row, tag, state in pending:
                if has_received:
                    recv_ts = histories_row[3]
                    if recv_ts is None:
                        continue
                    if recv_ts <= ts:
                        for h in histories_row[:3]:
                            h.add(last, tag, state)
                    else:
                        seq += 1
                        heapq.heappush(
                            delayed, (recv_ts, seq, last, histories_row[:3], tag, state)
                        )
                else:
                    for h in histories_row:
                        h.add(last, tag, state)
            pending = []
            while delayed and delayed[0][0] <= ts:
                _, _, occ_ts, h_list, tag, state = heapq.heappop(delayed)
                for h in h_list:
                    h.add(occ_ts, tag, state)
            last = ts
        keys = [
            histories[row.site_id, 0, (row.asset_id, row.tag_name)],
            histories[row.site_id, 1, row.asset_id],
            histories[row.site_id, 2, row.console_id],
        ]
        rows.append(features(*keys, ts))
        if has_received:
            recv_val = row.received_at
            recv_ts = None if pd.isna(recv_val) else recv_val.timestamp()
            pending.append(([*keys, recv_ts], row.tag_name, row.state))
        else:
            pending.append((keys, row.tag_name, row.state))
    return pd.DataFrame(rows)


def build_chattering_features(events, cutoff, tag_name, asset_id, console_id=None):
    frame = events.copy()
    frame["occurred_at"] = pd.to_datetime(frame.occurred_at, utc=True, format="mixed")
    ts = pd.to_datetime(cutoff, utc=True)
    available = frame["occurred_at"] < ts
    if "received_at" in frame.columns:
        # Point-in-time inference must also exclude events that arrived after the
        # cutoff, otherwise a late record leaks future knowledge into the result.
        received = pd.to_datetime(
            frame["received_at"], utc=True, format="mixed", errors="coerce"
        )
        available &= received <= ts
    frame = frame[available]
    sites = frame.site_id.unique() if "site_id" in frame else []
    if len(sites) > 1:
        raise ValueError("Provide one site at a time")
    query = pd.DataFrame(
        [
            dict(
                occurred_at=ts,
                site_id=sites[0] if len(sites) else "",
                tag_name=tag_name,
                asset_id=asset_id,
                console_id=console_id,
                state="QUERY",
            )
        ]
    )
    return (
        build_point_in_time_matrix(pd.concat([frame, query], ignore_index=True))
        .iloc[-1]
        .to_dict()
    )


def label_forward_chattering(
    events: pd.DataFrame,
    *,
    horizon_minutes: int = 30,
    min_activations: int = 3,
    time_col: str = "occurred_at",
    group_cols: tuple[str, ...] = ("site_id", "tag_name"),
    state_col: str | None = "state",
) -> pd.Series:
    """Label each ACTIVE event as 1 iff >= min_activations of the same tag occur
    within [t, t + horizon_minutes] (i.e., >= min_activations - 1 subsequent
    activations within the forward horizon).

    Computed strictly from ordered event timestamps — never from a random counter.
    Intended for offline training target construction ONLY, never inference.
    """
    if min_activations < 2:
        raise ValueError("min_activations must be at least 2")
    if horizon_minutes <= 0:
        raise ValueError("horizon_minutes must be positive")
    if events.empty:
        return pd.Series(dtype=int, index=events.index)

    df = events.copy()
    df[time_col] = pd.to_datetime(df[time_col], utc=True, format="mixed", errors="coerce")
    result = pd.Series(0, index=events.index, dtype=int)

    active_mask = df[time_col].notna()
    if state_col and state_col in df.columns:
        active_mask &= df[state_col].astype(str).str.upper() == "ACTIVE"
    active = df.loc[active_mask].sort_values(time_col, kind="stable")
    if active.empty:
        return result

    present_groups = [c for c in group_cols if c in active.columns]
    horizon = pd.Timedelta(minutes=horizon_minutes)
    needed_following = min_activations - 1

    if not present_groups:
        target_ts = active[time_col].shift(-needed_following)
        hits = (target_ts - active[time_col]) <= horizon
        result.loc[active.index] = hits.fillna(False).astype(int)
        return result

    for _, group in active.groupby(present_groups, sort=False, dropna=False):
        ordered = group.sort_values(time_col, kind="stable")
        target_ts = ordered[time_col].shift(-needed_following)
        hits = (target_ts - ordered[time_col]) <= horizon
        result.loc[ordered.index] = hits.fillna(False).astype(int)
    return result

