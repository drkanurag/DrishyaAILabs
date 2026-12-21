"""Backend-derived operational analytics: KPIs, ISA-18.2 floods, Bad Actors, What-If, Shift Reports."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

import pandas as pd

from backend.core.database import get_conn

IDENTITY_COLUMNS = ["tag_name", "asset_id", "console_id", "alarm_type"]


def _norm_id_part(value: Any) -> str | None:
    if value is None or pd.isna(value):
        return None
    s = str(value).strip()
    return s if s else None


def _identity_tuple(
    tag_name: Any, asset_id: Any, console_id: Any, alarm_type: Any
) -> tuple[str | None, str | None, str | None, str | None]:
    return (
        _norm_id_part(tag_name),
        _norm_id_part(asset_id),
        _norm_id_part(console_id),
        _norm_id_part(alarm_type),
    )


def _load_events_df(site_id: str, hours: int = 24, end=None) -> pd.DataFrame:
    end = (end or datetime.now(timezone.utc)).astimezone(timezone.utc)
    cutoff = (end - timedelta(hours=hours)).isoformat()
    end_iso = end.isoformat()
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT ae.event_id, ae.source_event_id, ae.site_id, ae.asset_id,
                      ae.console_id, ae.tag_name, ae.alarm_type, ae.state,
                      ae.priority, ae.message, ae.acknowledged_by, ae.acknowledged_at,
                      ae.occurred_at, ae.received_at, ae.provenance, aie.instance_id
               FROM alarm_events ae
               LEFT JOIN alarm_instance_events aie
                 ON aie.site_id = ae.site_id AND aie.event_id = ae.event_id
               WHERE ae.site_id = :p0
                 AND ae.occurred_at >= :p1
                 AND ae.occurred_at <= :p2
               ORDER BY ae.occurred_at ASC, ae.received_at ASC, ae.event_id ASC""",
            (site_id, cutoff, end_iso),
        ).fetchall()
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame([dict(r) for r in rows])
    df["occurred_at_dt"] = pd.to_datetime(
        df["occurred_at"], errors="coerce", utc=True, format="mixed"
    )
    return (
        df.dropna(subset=["occurred_at_dt"])
        .sort_values("occurred_at_dt", kind="stable")
        .reset_index(drop=True)
    )


def activations(df):
    return df[df.state == "ACTIVE"].copy() if "state" in df else df.copy()


def policies(site):
    with get_conn() as db:
        return {
            r["console_id"]: (r["entry"], r["exit_count"])
            for r in db.execute("SELECT * FROM policies WHERE site_id=:p0", (site,))
        }


def rolling(times, minutes):
    left = 0
    width = timedelta(minutes=minutes)
    for right, now in enumerate(times):
        while now - times[left] > width:
            left += 1
        yield left, right, right - left + 1


def compute_flood_windows(
    df,
    threshold_per_10m=10,
    exit_threshold=None,
    configuration=None,
    as_of=None,
    *,
    entry_threshold=None,
):
    """Closed trailing interval. Exit when count falls below exit_count even during silence."""
    if entry_threshold is not None:
        threshold_per_10m = entry_threshold
    work = activations(df)
    if work.empty:
        return []
    now = as_of or datetime.now(timezone.utc)
    output = []
    settings = configuration or {}
    default = settings.get(
        "*", (threshold_per_10m, exit_threshold or max(1, threshold_per_10m // 2))
    )
    for console, g in work.groupby(work.console_id.fillna("UNASSIGNED")):
        entry, leave = settings.get(console, default)
        g = g.sort_values("occurred_at_dt", kind="stable")
        times = g.occurred_at_dt.tolist()
        start = None
        peak = episodes = 0
        for left, i, count in rolling(times, 10):
            if start is None and count >= entry:
                start = i
                first = left
                peak = 0
            if start is None:
                continue
            peak = max(peak, count)
            expires = times[i - leave + 1] + timedelta(minutes=10)
            if i + 1 < len(times) and times[i + 1] <= expires:
                continue
            ongoing = expires >= now
            end = min(expires, now)
            window = g.iloc[first : i + 1]
            episodes += 1
            output.append(
                dict(
                    console_id=str(console),
                    start_time=times[start].isoformat(),
                    window_start=times[first].isoformat(),
                    end_time=end.isoformat(),
                    active=ongoing,
                    duration_minutes=round(
                        max(0, (end - times[start]).total_seconds()) / 60, 2
                    ),
                    alarm_count=len(window),
                    peak_10m_rate=peak,
                    entry=entry,
                    exit_count=leave,
                    episode=episodes,
                    affected_tags=sorted(window.tag_name.unique().tolist()),
                    affected_identities=sorted(
                        {
                            _identity_tuple(
                                r.tag_name,
                                getattr(r, "asset_id", None),
                                getattr(r, "console_id", None),
                                getattr(r, "alarm_type", None),
                            )
                            for r in window.itertuples()
                        },
                        key=lambda t: tuple(x or "" for x in t),
                    ),
                    affected_assets=sorted(window.asset_id.dropna().unique().tolist()),
                    priorities=dict(Counter(window.priority.fillna("MEDIUM")))
                    if "priority" in window
                    else {},
                    repeated_alarm_contribution_pct=round(
                        100 * (1 - window.tag_name.nunique() / len(window)), 1
                    ),
                )
            )
            start = None
    return sorted(output, key=lambda f: f["start_time"], reverse=True)


def site_floods(df, site):
    return compute_flood_windows(df, configuration=policies(site))


def compute_chattering_tags(
    df: pd.DataFrame, min_repeats_30m: int = 2
) -> list[dict[str, Any]]:
    """Identify tags exhibiting >= min_repeats_30m repetitions after the first occurrence within any 30-minute window."""
    if df.empty:
        return []
    df = activations(df).copy()
    for col in IDENTITY_COLUMNS:
        if col not in df.columns:
            df[col] = None
        df[f"_norm_{col}"] = df[col].map(_norm_id_part)
    norm_cols = [f"_norm_{col}" for col in IDENTITY_COLUMNS]
    chattering: list[dict[str, Any]] = []
    for identity, grp in df.groupby(norm_cols, dropna=False):
        tag, asset, console, alarm_type = tuple(
            None if pd.isna(v) else v for v in identity
        )
        g = grp.sort_values("occurred_at_dt", kind="stable")
        times = g["occurred_at_dt"].tolist()
        max_30m = max(count for _, _, count in rolling(times, 30)) - 1
        if max_30m >= min_repeats_30m:
            intervals = g["occurred_at_dt"].diff().dropna().dt.total_seconds().div(60.0)
            chattering.append(
                {
                    "tag_name": str(tag),
                    "asset_id": None if asset is None else str(asset),
                    "console_id": None if console is None else str(console),
                    "alarm_type": None if alarm_type is None else str(alarm_type),
                    "total_events": int(len(g)),
                    "peak_30m_repeats": int(max_30m),
                    "repeated_occurrences": int(max_30m),
                    "avg_interval_minutes": round(float(intervals.mean()), 2)
                    if not intervals.empty
                    else 0.0,
                }
            )
    return sorted(chattering, key=lambda x: x["peak_30m_repeats"], reverse=True)


_KNOWN_PRIORITIES = {"CRITICAL", "HIGH", "MEDIUM", "LOW"}


def normalize_priority(value: Any) -> str:
    if value is None or pd.isna(value):
        return "UNKNOWN"
    s = str(value).strip().upper()
    return s if s in _KNOWN_PRIORITIES else "UNKNOWN"


def _as_utc_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


_NORM_PRIORITY_SQL = (
    "UPPER(TRIM(COALESCE(NULLIF(TRIM(ai.effective_priority), ''), "
    "NULLIF(TRIM(ae.priority), ''), 'UNKNOWN')))"
)

_SEVERITY_ORDER_SQL = f"""
CASE {_NORM_PRIORITY_SQL}
    WHEN 'CRITICAL' THEN 0
    WHEN 'HIGH' THEN 1
    WHEN 'MEDIUM' THEN 2
    WHEN 'LOW' THEN 3
    ELSE 4
END ASC, ai.activated_at DESC, ai.instance_id DESC
"""


def _format_active_row(row: Any, as_of_dt: datetime) -> dict[str, Any]:
    out = {
        key: value.isoformat() if isinstance(value, datetime) else value
        for key, value in row.items()
    }
    out["priority"] = normalize_priority(out.get("priority"))
    ack_dt = _as_utc_dt(out.get("acknowledged_at"))
    if ack_dt is None or ack_dt > as_of_dt:
        out["acknowledged_at"] = None
    return out


def unresolved_alarms(
    site: str,
    *,
    as_of: datetime | None = None,
    conn: Any = None,
) -> list[dict[str, Any]]:
    """Return active activation instances at ``as_of`` ordered by severity, time, ID."""
    as_of_dt = (as_of or datetime.now(timezone.utc)).astimezone(timezone.utc)
    as_of_iso = as_of_dt.isoformat()

    def _query(db: Any) -> list[dict[str, Any]]:
        rows = db.execute(
            f"""SELECT ai.instance_id, ae.event_id, ai.activation_event_id,
                       ai.asset_id, ai.console_id, ai.tag_name,
                       {_NORM_PRIORITY_SQL} AS priority,
                       ae.message, ae.state,
                       ae.occurred_at, ae.provenance,
                       ai.activated_at, ai.cleared_at, ai.acknowledged_at
                FROM alarm_instances ai
                JOIN alarm_events ae ON ae.event_id=ai.activation_event_id
                                    AND ae.site_id=ai.site_id
                WHERE ai.site_id=:p0
                  AND ai.activated_at <= :p1
                  AND (ai.cleared_at IS NULL OR ai.cleared_at > :p1)
                ORDER BY {_SEVERITY_ORDER_SQL}""",
            (site, as_of_iso),
        )
        items: list[dict[str, Any]] = []
        for row in rows:
            act_dt = _as_utc_dt(row.get("activated_at"))
            clr_dt = _as_utc_dt(row.get("cleared_at"))
            if act_dt is not None and act_dt > as_of_dt:
                continue
            if clr_dt is not None and clr_dt <= as_of_dt:
                continue
            items.append(_format_active_row(row, as_of_dt))
        return items

    if conn is not None:
        return _query(conn)
    with get_conn() as db:
        return _query(db)


def unresolved_unacknowledged_queue(
    site: str,
    limit: int = 50,
    offset: int = 0,
    *,
    as_of: datetime | None = None,
) -> dict[str, Any]:
    """Return paginated unacknowledged open activations with server-side total and severity ordering."""
    as_of_dt = (as_of or datetime.now(timezone.utc)).astimezone(timezone.utc)
    as_of_iso = as_of_dt.isoformat()
    with get_conn() as conn:
        total = int(
            conn.execute(
                """SELECT COUNT(*) AS n
                   FROM alarm_instances ai
                   WHERE ai.site_id=:p0
                     AND ai.activated_at <= :p1
                     AND (ai.cleared_at IS NULL OR ai.cleared_at > :p1)
                     AND (ai.acknowledged_at IS NULL OR ai.acknowledged_at > :p1)""",
                (site, as_of_iso),
            ).fetchone()["n"]
        )
        rows = conn.execute(
            f"""SELECT ai.instance_id, ae.event_id, ai.asset_id, ai.console_id,
                       ai.tag_name,
                       {_NORM_PRIORITY_SQL} AS priority,
                       ae.message, ae.state,
                       ae.occurred_at, ae.provenance, ai.acknowledged_at
                FROM alarm_instances ai
                JOIN alarm_events ae ON ae.event_id=ai.activation_event_id
                                    AND ae.site_id=ai.site_id
                WHERE ai.site_id=:p0
                  AND ai.activated_at <= :p1
                  AND (ai.cleared_at IS NULL OR ai.cleared_at > :p1)
                  AND (ai.acknowledged_at IS NULL OR ai.acknowledged_at > :p1)
                ORDER BY {_SEVERITY_ORDER_SQL}
                LIMIT :p2 OFFSET :p3""",
            (site, as_of_iso, limit, offset),
        ).fetchall()
        items = [_format_active_row(row, as_of_dt) for row in rows]
    return {"total": total, "limit": limit, "offset": offset, "items": items}


def get_overview_metrics(
    site_id: str,
    hours: int = 24,
    *,
    events=None,
    floods=None,
    as_of: datetime | None = None,
) -> dict[str, Any]:
    as_of_dt = (as_of or datetime.now(timezone.utc)).astimezone(timezone.utc)
    df = (
        events
        if events is not None
        else _load_events_df(site_id, hours=hours, end=as_of_dt)
    )
    with get_conn() as conn:
        open_incidents = conn.execute(
            "SELECT COUNT(*) AS n FROM incidents WHERE site_id = :p0 AND status != 'CLOSED'",
            (site_id,),
        ).fetchone()["n"]
        site_row = conn.execute(
            "SELECT environment FROM sites WHERE site_id = :p0", (site_id,)
        ).fetchone()
        env = site_row["environment"] if site_row else "SIMULATION"

        prev = conn.execute(
            "SELECT COUNT(*) AS n FROM alarm_events WHERE site_id=:p0 AND occurred_at>=:p1 AND occurred_at<:p2 AND state='ACTIVE'",
            (
                site_id,
                (as_of_dt - timedelta(hours=hours * 2)).isoformat(),
                (as_of_dt - timedelta(hours=hours)).isoformat(),
            ),
        ).fetchone()["n"]
        active = unresolved_alarms(site_id, as_of=as_of_dt, conn=conn)
        critical = {
            r["asset_id"]
            for r in conn.execute(
                "SELECT asset_id FROM assets WHERE site_id=:p0 AND criticality IN ('HIGH','CRITICAL')",
                (site_id,),
            )
        }
    active_df = pd.DataFrame(active, columns=["asset_id", "priority"])
    if df.empty:
        df = pd.DataFrame(columns=["console_id", "state", "priority", "tag_name"])
        df["occurred_at_dt"] = pd.Series(dtype="datetime64[ns, UTC]")
    df = activations(df)
    active_count = int(len(active_df))
    unack_items = [r for r in active if r["acknowledged_at"] is None]
    unack_count = int(len(unack_items))

    floods = floods if floods is not None else site_floods(df, site_id)
    chattering = compute_chattering_tags(df, min_repeats_30m=2)

    norm_df_prio = (
        df["priority"].map(normalize_priority)
        if not df.empty and "priority" in df.columns
        else pd.Series(dtype=str)
    )
    prio_counts = Counter(norm_df_prio)
    total_ev = max(len(df), 1)
    prio_dist = {
        k: {"count": int(v), "pct": round((v / total_ev) * 100.0, 1)}
        for k, v in prio_counts.items()
    }

    # Hourly timeline
    df["hour_bucket"] = df["occurred_at_dt"].dt.floor("h")
    timeline = []
    for hour, grp in df.groupby("hour_bucket", sort=True):
        p_grp = grp["priority"].map(normalize_priority).value_counts().to_dict()
        timeline.append(
            {
                "time": hour.isoformat(),
                "total": int(len(grp)),
                "high": int(p_grp.get("HIGH", 0) + p_grp.get("CRITICAL", 0)),
                "medium": int(p_grp.get("MEDIUM", 0)),
                "low": int(p_grp.get("LOW", 0)),
            }
        )

    # Console workload
    console_workload = []
    for console, grp in df.groupby(df["console_id"].fillna("UNASSIGNED")):
        rate_hr = round(len(grp) / max(hours, 1), 2)
        console_workload.append(
            {
                "console_id": str(console),
                "total_alarms": int(len(grp)),
                "alarms_per_hour": rate_hr,
                "isa18_status": "OVERLOADED"
                if rate_hr > 12
                else ("ELEVATED" if rate_hr > 6 else "MANAGEABLE"),
            }
        )

    active_norm = (
        active_df["priority"].map(normalize_priority)
        if not active_df.empty
        else pd.Series(dtype=str)
    )
    high_active = int(active_norm.isin(["HIGH", "CRITICAL"]).sum())
    factors = dict(
        high_active=high_active,
        peak_excess=sum(1 + f["peak_10m_rate"] - f["entry"] for f in floods),
        chattering=len(chattering),
        critical_assets=len(set(active_df.asset_id) & critical),
        open_incidents=int(open_incidents),
        repeat_floods=sum(f["episode"] > 1 for f in floods),
    )
    import os

    contributions = {
        k: v * int(os.getenv("RISK_" + k.upper(), w))
        for (k, v), w in zip(factors.items(), [10, 4, 6, 8, 5, 4])
    }
    risk_score = min(100, sum(contributions.values()))
    risk_level = (
        "Elevated"
        if risk_score >= 60
        else ("Moderate" if risk_score >= 30 else "Nominal")
    )

    return {
        "site_id": site_id,
        "environment": env,
        "last_updated": as_of_dt.isoformat(),
        "kpis": {
            "active_alarms": active_count,
            "critical_alarms": int((active_norm == "CRITICAL").sum()),
            "unacknowledged_alarms": unack_count,
            "flood_windows": int(len(floods)),
            "chattering_tags": int(len(chattering)),
            "open_incidents": int(open_incidents),
        },
        "priority_distribution": prio_dist,
        "timeline": timeline,
        "console_workload": console_workload,
        "plant_risk_score": int(risk_score),
        "risk_contributions": contributions,
        "previous_activations": prev,
        "activations": len(df),
        "risk_explanation": "Configurable workload points capped at 100. No failure probability is implied.",
        "plant_risk_level": risk_level
        if len(df) or active or open_incidents
        else "No observations",
        "is_simulation": env == "SIMULATION",
        "unresolved_unack_total": unack_count,
        "unresolved_unack": unack_items[:50],
    }


def get_bad_actors(
    site_id: str, hours: int = 24, *, events=None, floods=None
) -> list[dict[str, Any]]:
    df = events if events is not None else _load_events_df(site_id, hours=hours)
    if df.empty:
        return []
    work = df.copy()
    for col in IDENTITY_COLUMNS:
        if col not in work.columns:
            work[col] = None
        work[f"_norm_{col}"] = work[col].map(_norm_id_part)
    norm_cols = [f"_norm_{col}" for col in IDENTITY_COLUMNS]

    end = datetime.now(timezone.utc)
    with get_conn() as db:
        previous: dict[tuple[str | None, str | None, str | None, str | None], int] = {}
        for r in db.execute(
            """SELECT tag_name, asset_id, console_id, alarm_type, COUNT(*) AS n
               FROM alarm_events
               WHERE site_id=:p0 AND occurred_at>=:p1 AND occurred_at<:p2 AND state='ACTIVE'
               GROUP BY tag_name, asset_id, console_id, alarm_type""",
            (
                site_id,
                (end - timedelta(hours=2 * hours)).isoformat(),
                (end - timedelta(hours=hours)).isoformat(),
            ),
        ):
            key = _identity_tuple(
                r["tag_name"], r["asset_id"], r["console_id"], r["alarm_type"]
            )
            previous[key] = previous.get(key, 0) + int(r["n"])
        changes: dict[str, pd.Timestamp] = {}
        import json

        for r in db.execute(
            "SELECT tag_name,revision_history FROM rationalization_requests WHERE site_id=:p0 AND status='IMPLEMENTED_MANUALLY'",
            (site_id,),
        ):
            for revision in json.loads(r["revision_history"] or "[]"):
                if revision.get("action") == "IMPLEMENTED_MANUALLY":
                    timestamp = pd.to_datetime(revision["timestamp"], utc=True)
                    changes[r["tag_name"]] = max(
                        timestamp, changes.get(r["tag_name"], timestamp)
                    )
    observed: dict[
        tuple[str | None, str | None, str | None, str | None], float | None
    ] = {}
    for identity, g in work.groupby(norm_cols, dropna=False):
        g_sorted = g.sort_values("occurred_at_dt", kind="stable")
        start = None
        minutes = 0.0
        complete = False
        for r in g_sorted.itertuples():
            if r.state == "ACTIVE" and start is None:
                start = r.occurred_at_dt
            if r.state == "CLEARED" and start is not None:
                minutes += (r.occurred_at_dt - start).total_seconds() / 60
                start = None
                complete = True
        id_key = tuple(None if pd.isna(v) else str(v) for v in identity)
        observed[(id_key[0], id_key[1], id_key[2], id_key[3])] = (
            round(minutes, 2) if complete else None
        )

    act_df = activations(work)
    if act_df.empty:
        return []
    total = len(act_df)
    floods = floods if floods is not None else site_floods(act_df, site_id)
    has_identity_floods = any("affected_identities" in f for f in floods)
    flood_identities = {
        tuple(ident) for f in floods for ident in f.get("affected_identities", [])
    }
    flood_tags = {tag for f in floods for tag in f.get("affected_tags", [])}

    actors: list[dict[str, Any]] = []
    for identity, grp in act_df.groupby(norm_cols, dropna=False):
        parts = tuple(None if pd.isna(v) else str(v) for v in identity)
        norm_key = (parts[0], parts[1], parts[2], parts[3])
        tag, asset_id, console_id, alarm_type = norm_key
        g = grp.sort_values("occurred_at_dt", kind="stable")
        intervals = g["occurred_at_dt"].diff().dropna().dt.total_seconds().div(60.0)
        count = int(len(g))
        is_flood_contributor = (
            norm_key in flood_identities if has_identity_floods else (tag in flood_tags)
        )
        actors.append(
            {
                "tag_name": str(tag),
                "asset_id": asset_id,
                "console_id": console_id,
                "alarm_type": alarm_type or "-",
                "occurrences": count,
                "repeats": count - 1,
                "repeat_ratio": round((count - 1) / count, 3),
                "priorities": dict(Counter(g.priority)),
                "volume_pct": round((count / total) * 100.0, 1),
                "recurrence_rate_per_hour": round(count / max(hours, 1), 2),
                "avg_recurrence_interval_min": round(float(intervals.mean()), 2)
                if not intervals.empty
                else 0.0,
                "flood_contributor": is_flood_contributor,
                "previous": previous.get(norm_key, 0),
                "closed_minutes": observed.get(norm_key),
                "since_implementation": int((g.occurred_at_dt > changes[tag]).sum())
                if tag in changes
                else None,
                "high_priority_count": int(
                    g["priority"]
                    .fillna("")
                    .str.upper()
                    .isin(["HIGH", "CRITICAL"])
                    .sum()
                ),
            }
        )
    actors.sort(key=lambda x: x["occurrences"], reverse=True)
    cum = 0.0
    for a in actors:
        cum += a["occurrences"]
        a["cumulative_pct"] = round(100 * cum / total, 1)
    return actors


def simulate_what_if(
    site_id: str,
    suppress_chattering_window_minutes: int,
    min_on_delay_seconds: int,
    exclude_tags: list[str],
    hours: int,
    group_seconds=0,
    baseline_seconds=None,
    proposed_seconds=None,
    end=None,
) -> dict[str, Any]:
    end = (end or datetime.now(timezone.utc)).astimezone(timezone.utc)
    df = _load_events_df(site_id, hours=hours, end=end)
    if df.empty:
        return {
            "is_simulation": True,
            "events_suppressed": 0,
            "disclaimer": "SIMULATION ONLY — Not an actual operational outcome.",
            "baseline_events": 0,
            "simulated_events": 0,
            "reduction_pct": 0.0,
        }

    # An on-delay only excludes activations with an observed, prompt clear.
    df = df.sort_values("occurred_at_dt", kind="stable").reset_index(drop=True)
    for col in IDENTITY_COLUMNS:
        if col not in df.columns:
            df[col] = None
    if "instance_id" not in df.columns:
        df["instance_id"] = None
    unmatched_events = int(df["instance_id"].isna().sum())
    group_key = pd.Series(
        [
            ("inst", str(row["instance_id"]))
            if pd.notna(row["instance_id"])
            else (
                "ident",
                *(_norm_id_part(row[col]) for col in IDENTITY_COLUMNS),
            )
            for _, row in df.iterrows()
        ],
        index=df.index,
    )
    clear = (
        df.occurred_at_dt.where(df.state == "CLEARED")
        .groupby(group_key, dropna=False)
        .bfill()
    )
    delay = (clear - df.occurred_at_dt).dt.total_seconds()
    short = delay.ge(0) & delay.lt(min_on_delay_seconds) & clear.notna()
    df = activations(df)
    baseline_count = int(len(df))
    sim_df = df[~df["tag_name"].isin(exclude_tags) & ~short.loc[df.index]].copy()

    # Simulate debounce / chattering suppression window per tag
    if suppress_chattering_window_minutes > 0:
        kept_indices = []
        last_seen: dict[tuple, pd.Timestamp] = {}
        window = timedelta(minutes=suppress_chattering_window_minutes)
        for idx, row in sim_df.iterrows():
            key = tuple(_norm_id_part(row[column]) for column in IDENTITY_COLUMNS)
            ts = row["occurred_at_dt"]
            if key not in last_seen or (ts - last_seen[key]) >= window:
                kept_indices.append(idx)
                last_seen[key] = ts
        sim_df = sim_df.loc[kept_indices]

    before_group = len(sim_df)
    if group_seconds:
        # Preserve priority boundaries and unassigned assets. Count the first annunciation of each group.
        group_starts: dict[Any, Any] = {}
        keep = []
        for r in sim_df.itertuples():
            key = (r.console_id, r.asset_id, r.priority)
            if (
                not r.asset_id
                or not r.console_id
                or key not in group_starts
                or (r.occurred_at_dt - group_starts[key]).total_seconds()
                >= group_seconds
            ):
                keep.append(r.Index)
                group_starts[key] = r.occurred_at_dt
        sim_df = sim_df.loc[keep]
    config = policies(site_id)
    before = compute_flood_windows(df, configuration=config, as_of=end)
    after = compute_flood_windows(sim_df, configuration=config, as_of=end)
    sim_count = int(len(sim_df))
    reduction = round(
        ((baseline_count - sim_count) / max(baseline_count, 1)) * 100.0, 1
    )
    return {
        "is_simulation": True,
        "disclaimer": "SIMULATION ONLY — Estimated impact under proposed alarm-rationalization rules; not an actual plant outcome.",
        "baseline_events": baseline_count,
        "simulated_events": sim_count,
        "events_suppressed": baseline_count - sim_count,
        "grouped": before_group - sim_count,
        "handling_minutes_before": round(baseline_count * baseline_seconds / 60, 2)
        if baseline_seconds
        else None,
        "handling_minutes_after": round(sim_count * proposed_seconds / 60, 2)
        if proposed_seconds
        else None,
        "period_end": end.isoformat(),
        "reduction_pct": reduction,
        "priorities_before": dict(Counter(df.priority)),
        "priorities_after": dict(Counter(sim_df.priority)),
        "repeat_reduction": baseline_count
        - df.tag_name.nunique()
        - sim_count
        + sim_df.tag_name.nunique(),
        "minutes_before": sum(f["duration_minutes"] for f in before),
        "minutes_after": sum(f["duration_minutes"] for f in after),
        "baseline_floods": len(before),
        "simulated_floods": len(after),
        "unmatched_events": unmatched_events,
    }


def build_shift_report(
    site_id: str, shift_name: str = "Day Shift (06:00-14:00)", hours: int = 8
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    df = _load_events_df(site_id, hours=hours, end=now)
    floods = site_floods(df, site_id)
    overview = get_overview_metrics(site_id, hours, events=df, floods=floods, as_of=now)
    bad_actors = get_bad_actors(site_id, hours, events=df, floods=floods)[:5]

    with get_conn() as conn:
        incidents = [
            dict(r)
            for r in conn.execute(
                "SELECT incident_id, title, severity, status, asset_id, assigned_to, created_at FROM incidents WHERE site_id = :p0 AND status!='CLOSED' ORDER BY created_at DESC LIMIT 10",
                (site_id,),
            ).fetchall()
        ]
        investigations = [
            dict(r)
            for r in conn.execute(
                "SELECT investigation_id, question, answer, confidence, created_at FROM investigations WHERE site_id = :p0 ORDER BY created_at DESC LIMIT 5",
                (site_id,),
            ).fetchall()
        ]

    unresolved = unresolved_alarms(site_id, as_of=now)
    major_events = []
    if not df.empty:
        major_events = (
            df[df["priority"].map(normalize_priority).isin(["HIGH", "CRITICAL"])][
                ["tag_name", "asset_id", "state", "priority", "message", "occurred_at"]
            ]
            .tail(15)
            .to_dict(orient="records")
        )

    return {
        "site_id": site_id,
        "shift_name": shift_name,
        "period_start": (now - timedelta(hours=hours)).isoformat(),
        "period_end": now.isoformat(),
        "environment": overview["environment"],
        "kpis": overview["kpis"],
        "workload": overview["console_workload"],
        "chattering": compute_chattering_tags(df),
        "major_alarm_events": major_events,
        "unresolved_alarms": unresolved,
        "review_actions": [
            {
                "task": "Review unresolved critical alarms with the outgoing operator",
                "count": sum(
                    normalize_priority(r["priority"]) == "CRITICAL" for r in unresolved
                ),
            },
            {
                "task": "Review active flood episodes by console",
                "count": sum(f["active"] for f in floods),
            },
            {
                "task": "Confirm ownership of listed open incidents",
                "count": len(incidents),
            },
        ],
        "repeated_tags": bad_actors,
        "flood_periods": floods,
        "incidents_requiring_followup": incidents,
        "ai_investigation_summaries": investigations,
    }
