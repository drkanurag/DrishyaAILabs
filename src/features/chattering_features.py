"""Single-pass, site-scoped trailing history with chronological out-of-order replay.

Equal occurrence timestamps are evaluated as one batch. Late-arriving events
(released when received_at <= cutoff) are inserted in occurrence-time order and
derived statistics are rebuilt chronologically when an insertion precedes the
latest observed event timestamp.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict, deque
import heapq
import json
from math import sqrt
import pandas as pd


def canonical_key(
    site_id: str,
    asset_id: str | None,
    console_id: str | None,
    tag_name: str,
    alarm_type: str | None = None,
) -> str:
    """Compact JSON tuple matching backend.services.alarm_lifecycle.canonical_alarm_id."""
    return json.dumps(
        [site_id, asset_id, console_id, tag_name, alarm_type],
        ensure_ascii=False,
        separators=(",", ":"),
    )


def rolling_peak(timestamps: list[float], window_seconds: float) -> int:
    """Return the maximum count of timestamps inside any closed window of length window_seconds."""
    if window_seconds < 0:
        raise ValueError("window_seconds must be non-negative")
    window: deque[float] = deque()
    peak = 0
    for timestamp in sorted(timestamps):
        window.append(timestamp)
        while window and timestamp - window[0] > window_seconds:
            window.popleft()
        peak = max(peak, len(window))
    return peak


def has_60_second_repetition(timestamps: list[float]) -> bool:
    """Case-study chattering proxy: >= 3 events within a closed 60-second window."""
    return rolling_peak(timestamps, 60.0) >= 3


class History:
    """Chronologically ordered event history with O(1) in-order updates.

    Late-arriving records inserted earlier than the current tail trigger a
    chronological replay of that single history so all derived statistics
    (gaps, variance, streak, bursts, active start, last clear) stay exact.
    """

    def __init__(self) -> None:
        self._event_times: list[float] = []
        self._events: list[tuple[float, str, str]] = []
        self.times: list[float] = []
        self.tags: list[str] = []
        self.last_clear: float | None = None
        self.active: float | None = None
        self.streak = 0
        self.squares = 0.0
        self.bursts = 0

    def _apply_tail(self, ts: float, tag: str, state: str) -> None:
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

    def _rebuild(self) -> None:
        self.times = []
        self.tags = []
        self.last_clear = None
        self.active = None
        self.streak = 0
        self.squares = 0.0
        self.bursts = 0
        for ts, tag, state in self._events:
            self._apply_tail(ts, tag, state)

    def add(self, ts: float, tag: str, state: str) -> int:
        if not self._event_times or ts >= self._event_times[-1]:
            pos = len(self._event_times)
            self._event_times.append(ts)
            self._events.append((ts, tag, state))
            self._apply_tail(ts, tag, state)
            return pos
        pos = bisect_right(self._event_times, ts)
        self._event_times.insert(pos, ts)
        self._events.insert(pos, (ts, tag, state))
        self._rebuild()
        return pos

    def count(self, ts: float, m: int) -> int:
        return len(self.times) - bisect_left(self.times, ts - 60 * m)

    def diversity(self, ts: float) -> int:
        return len(set(self.tags[bisect_left(self.times, ts - 1800) :]))


def features(t: History, a: History, c: History, ts: float) -> dict[str, int | float]:
    n = len(t.times)
    mean = (t.times[-1] - t.times[0]) / (n - 1) if n > 1 else 0.0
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
        "recurrence_interval_std": sqrt(max(0.0, t.squares / max(n - 1, 1) - mean**2))
        / 60,
        "consecutive_repeat_count": t.streak,
        "active_alarm_duration": (ts - t.active) / 60 if t.active is not None else 0,
        "minutes_since_clear": (ts - t.last_clear) / 60
        if t.last_clear is not None
        else -1,
        "utc_hour": int(ts // 3600 % 24),
    }


def _release_into(
    pending: list,
    delayed: list,
    ts: float,
    last: float,
    has_received: bool,
    seq: int,
) -> int:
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
    while delayed and delayed[0][0] <= ts:
        _, _, occ_ts, h_list, tag, state = heapq.heappop(delayed)
        for h in h_list:
            h.add(occ_ts, tag, state)
    return seq


def build_point_in_time_matrix(
    events: pd.DataFrame,
    *,
    include_console: bool = True,
    include_alarm_type: bool = True,
) -> pd.DataFrame:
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
        site_id="", state="ACTIVE", asset_id="", console_id="", alarm_type=""
    ).items():
        df[name] = df[name].fillna(default) if name in df else default
    df = df.dropna(subset=["occurred_at"]).sort_values("occurred_at", kind="stable")
    histories: dict[tuple, History] = defaultdict(History)
    rows = []
    # Hold events whose received_at exceeds the current cutoff in a min-heap
    # keyed by receipt time so late-arriving records never leak into earlier cutoffs.
    delayed: list[tuple[float, int, float, list[History], str, str]] = []
    pending: list = []
    last: float | None = None
    seq = 0
    for row in df.itertuples():
        ts = row.occurred_at.timestamp()
        if last is not None and last != ts:
            seq = _release_into(pending, delayed, ts, last, has_received, seq)
            pending = []
        last = ts
        alarm_id = canonical_key(
            row.site_id,
            row.asset_id,
            row.console_id if include_console else None,
            row.tag_name,
            row.alarm_type if include_alarm_type else None,
        )
        h_tag = histories[(row.site_id, 0, alarm_id)]
        h_asset = histories[(row.site_id, 1, row.asset_id)]
        h_console = histories[(row.site_id, 2, row.console_id)]
        keys = [h_tag, h_asset, h_console]
        rows.append(features(h_tag, h_asset, h_console, ts))
        if has_received:
            recv_val = row.received_at
            recv_ts = None if pd.isna(recv_val) else recv_val.timestamp()
            pending.append(([*keys, recv_ts], row.tag_name, str(row.state).upper()))
        else:
            pending.append((keys, row.tag_name, str(row.state).upper()))
    return pd.DataFrame(rows)


def build_chattering_features(
    events: pd.DataFrame,
    cutoff,
    tag_name: str,
    asset_id: str,
    console_id: str | None = None,
    alarm_type: str | None = None,
) -> dict[str, int | float]:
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
                alarm_type=alarm_type if alarm_type is not None else "",
                state="QUERY",
            )
        ]
    )
    return (
        build_point_in_time_matrix(
            pd.concat([frame, query], ignore_index=True),
            include_console=console_id is not None,
            include_alarm_type=alarm_type is not None,
        )
        .iloc[-1]
        .to_dict()
    )


def eligible_forward_labels(
    occurred_at: pd.Series,
    coverage_end: pd.Timestamp | str,
    horizon_minutes: int,
) -> pd.Series:
    """Return True iff the full [t, t + horizon_minutes] observation window fits inside coverage."""
    if horizon_minutes <= 0:
        raise ValueError("horizon_minutes must be positive")
    event_time = pd.to_datetime(occurred_at, utc=True, format="mixed", errors="coerce")
    end_ts = pd.to_datetime(coverage_end, utc=True)
    return event_time.notna() & (
        event_time + pd.Timedelta(minutes=horizon_minutes) <= end_ts
    )


def label_forward_chattering(
    events: pd.DataFrame,
    *,
    horizon_minutes: int = 30,
    min_activations: int = 3,
    time_col: str = "occurred_at",
    group_cols: tuple[str, ...] = (
        "site_id",
        "asset_id",
        "console_id",
        "tag_name",
        "alarm_type",
    ),
    state_col: str | None = "state",
    coverage_end: pd.Timestamp | str | None = None,
) -> pd.Series:
    """Label each ACTIVE event as 1 iff >= min_activations of the same canonical
    identity occur within [t, t + horizon_minutes].

    When `coverage_end` is provided, ACTIVE events whose future window extends
    beyond `coverage_end` are marked `pd.NA` (unknown outcome) rather than `0`,
    using nullable pandas `Int64` dtype. Intended for offline training ONLY.
    """
    if min_activations < 2:
        raise ValueError("min_activations must be at least 2")
    if horizon_minutes <= 0:
        raise ValueError("horizon_minutes must be positive")
    if events.empty:
        return pd.Series(
            dtype="Int64" if coverage_end is not None else int, index=events.index
        )

    df = events.copy()
    df[time_col] = pd.to_datetime(
        df[time_col], utc=True, format="mixed", errors="coerce"
    )
    dtype = "Int64" if coverage_end is not None else int
    result = pd.Series(0, index=events.index, dtype=dtype)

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
    else:
        for _, group in active.groupby(present_groups, sort=False, dropna=False):
            ordered = group.sort_values(time_col, kind="stable")
            target_ts = ordered[time_col].shift(-needed_following)
            hits = (target_ts - ordered[time_col]) <= horizon
            result.loc[ordered.index] = hits.fillna(False).astype(int)

    if coverage_end is not None:
        eligible = eligible_forward_labels(df[time_col], coverage_end, horizon_minutes)
        unknown_mask = active_mask & ~eligible
        result.loc[unknown_mask] = pd.NA
    return result

