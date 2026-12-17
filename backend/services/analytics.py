"""Backend-derived operational analytics: KPIs, ISA-18.2 floods, Bad Actors, What-If, Shift Reports."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

import pandas as pd

from backend.core.database import get_conn
from backend.services.alarm_lifecycle import canonical_alarm_id


# Both the operator queue and analytical counts are derived from the same
# site-scoped activation rows, including acknowledged but uncleared alarms.
OPEN_INSTANCE_SCOPE = """
    FROM alarm_instances ai
    JOIN alarm_events ae ON ae.event_id=ai.activation_event_id
                        AND ae.site_id=ai.site_id
    WHERE ai.site_id=:p0 AND ai.cleared_at IS NULL AND ai.activated_at<=:p1
"""
INSTANCE_PRIORITY = "UPPER(TRIM(ae.priority))"
OPERATIONAL_REPETITION_WINDOW_MINUTES = 30
OPERATIONAL_MIN_REPETITIONS = 2


def _load_events_df(site_id: str, hours: int = 24, end=None) -> pd.DataFrame:
    end = (end or datetime.now(timezone.utc)).astimezone(timezone.utc)
    cutoff = (end - timedelta(hours=hours)).isoformat()
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT event_id, source_event_id, site_id, asset_id, console_id, tag_name,
                      alarm_type, state, priority, message, acknowledged_by, acknowledged_at,
                      occurred_at, received_at, provenance
               FROM alarm_events
               WHERE site_id = :p0 AND occurred_at >= :p1 AND occurred_at <= :p2
               ORDER BY occurred_at ASC, received_at ASC, event_id ASC""",
            (site_id, cutoff, end.isoformat()),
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
    df: pd.DataFrame, min_repeats_30m: int = OPERATIONAL_MIN_REPETITIONS
) -> list[dict[str, Any]]:
    """Identify tags exhibiting >= min_repeats_30m repetitions after the first occurrence within any 30-minute window."""
    if df.empty:
        return []
    df = activations(df)
    chattering: list[dict[str, Any]] = []
    # Group on the canonical identity tuple, not a tag or a delimiter-joined key.
    identity_columns = [
        column
        for column in ("site_id", "asset_id", "console_id", "tag_name", "alarm_type")
        if column in df
    ]
    for _, grp in df.groupby(identity_columns, dropna=False, sort=False):
        tag = grp["tag_name"].iloc[0]
        g = grp.sort_values("occurred_at_dt", kind="stable")
        times = g["occurred_at_dt"].tolist()
        max_30m = (
            max(
                count
                for _, _, count in rolling(times, OPERATIONAL_REPETITION_WINDOW_MINUTES)
            )
            - 1
        )
        if max_30m >= min_repeats_30m:
            intervals = g["occurred_at_dt"].diff().dropna().dt.total_seconds().div(60.0)
            chattering.append(
                {
                    "tag_name": str(tag),
                    "asset_id": str(g["asset_id"].dropna().iloc[-1])
                    if not g["asset_id"].dropna().empty
                    else None,
                    "console_id": str(g["console_id"].dropna().iloc[-1])
                    if not g["console_id"].dropna().empty
                    else None,
                    "total_events": int(len(g)),
                    "peak_30m_repeats": int(max_30m),
                    "repeated_occurrences": int(max_30m),
                    "avg_interval_minutes": round(float(intervals.mean()), 2)
                    if not intervals.empty
                    else 0.0,
                }
            )
    return sorted(chattering, key=lambda x: x["peak_30m_repeats"], reverse=True)


def unresolved_alarms(site):
    """Read uncleared instances independently of event window and acknowledgement."""
    with get_conn() as conn:
        rows = conn.execute(
            f"""SELECT ai.instance_id, ai.activation_event_id, ai.asset_id,
                      ai.tag_name, ai.console_id, {INSTANCE_PRIORITY} AS priority, ae.message,
                      ai.activated_at AS occurred_at, ai.acknowledged_at
               {OPEN_INSTANCE_SCOPE}
               ORDER BY ai.activated_at, ai.instance_id""",
            (site, datetime.now(timezone.utc).isoformat()),
        )
        entries = [dict(row) for row in rows]
    # PostgreSQL returns TIMESTAMPTZ objects; handover bundles must remain JSON-safe.
    for entry in entries:
        for name in ("occurred_at", "acknowledged_at"):
            if isinstance(entry[name], datetime):
                entry[name] = entry[name].astimezone(timezone.utc).isoformat()
    return entries


def _identity(site, asset, console, tag, alarm_type):
    return canonical_alarm_id(site, asset, console, tag, alarm_type)


def get_overview_metrics(site_id: str, hours: int = 24) -> dict[str, Any]:
    df = _load_events_df(site_id, hours=hours)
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
                (datetime.now(timezone.utc) - timedelta(hours=hours * 2)).isoformat(),
                (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(),
            ),
        ).fetchone()["n"]
    active = unresolved_alarms(site_id)
    active_df = pd.DataFrame(active, columns=["asset_id", "priority"])
    if df.empty:
        df = pd.DataFrame(columns=["console_id", "state", "priority", "tag_name"])
        df["occurred_at_dt"] = pd.Series(dtype="datetime64[ns, UTC]")
    df = activations(df)
    active_count = int(len(active_df))

    floods = site_floods(df, site_id)
    chattering = compute_chattering_tags(df)

    prio_counts = Counter(df["priority"].fillna("MEDIUM").str.upper())
    total_ev = max(len(df), 1)
    prio_dist = {
        k: {"count": int(v), "pct": round((v / total_ev) * 100.0, 1)}
        for k, v in prio_counts.items()
    }

    # Hourly timeline
    df["hour_bucket"] = df["occurred_at_dt"].dt.floor("h")
    timeline = []
    for hour, grp in df.groupby("hour_bucket", sort=True):
        p_grp = grp["priority"].fillna("MEDIUM").str.upper().value_counts().to_dict()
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

    high_active = int(
        (active_df["priority"].fillna("").str.upper().isin(["HIGH", "CRITICAL"])).sum()
    )
    with get_conn() as db:
        critical = {
            r["asset_id"]
            for r in db.execute(
                "SELECT asset_id FROM assets WHERE site_id=:p0 AND criticality IN ('HIGH','CRITICAL')",
                (site_id,),
            )
        }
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
        "last_updated": datetime.now(timezone.utc).isoformat(),
        "kpis": {
            "active_alarms": active_count,
            "critical_alarms": int((active_df.priority == "CRITICAL").sum()),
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
    }


def get_bad_actors(site_id: str, hours: int = 24) -> list[dict[str, Any]]:
    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=hours)
    df = _load_events_df(site_id, hours=hours, end=end)
    if df.empty:
        return []
    df["identity"] = [
        _identity(site_id, row.asset_id, row.console_id, row.tag_name, row.alarm_type)
        for row in df.itertuples()
    ]
    with get_conn() as db:
        previous = Counter()
        for row in db.execute(
            """SELECT asset_id, console_id, tag_name, alarm_type, COUNT(*) AS n
               FROM alarm_events WHERE site_id=:p0 AND occurred_at>=:p1
                 AND occurred_at<:p2 AND state='ACTIVE'
               GROUP BY asset_id, console_id, tag_name, alarm_type""",
            (site_id, (start - timedelta(hours=hours)).isoformat(), start.isoformat()),
        ):
            key = _identity(
                site_id,
                row["asset_id"],
                row["console_id"],
                row["tag_name"],
                row["alarm_type"],
            )
            previous[key] += row["n"]
        observed = Counter()
        for row in db.execute(
            """SELECT canonical_alarm_id, activated_at, cleared_at
               FROM alarm_instances WHERE site_id=:p0 AND activated_at>=:p1
                 AND cleared_at<=:p2""",
            (site_id, start.isoformat(), end.isoformat()),
        ):
            observed[row["canonical_alarm_id"]] += (
                pd.Timestamp(row["cleared_at"]) - pd.Timestamp(row["activated_at"])
            ).total_seconds() / 60
        changes = {}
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
    df = activations(df)
    identity_counts = df.groupby("tag_name")["identity"].nunique()
    total = len(df)
    floods = site_floods(df, site_id)
    flood_identities = set()
    consoles = dict(tuple(df.groupby(df["console_id"].fillna("UNASSIGNED"))))
    for flood in floods:
        group = consoles[flood["console_id"]]
        times = group["occurred_at_dt"]
        left = times.searchsorted(pd.Timestamp(flood["window_start"]), side="left")
        right = times.searchsorted(pd.Timestamp(flood["end_time"]), side="right")
        flood_identities.update(group["identity"].iloc[left:right])

    actors = []
    for identity, grp in df.groupby("identity"):
        tag = grp["tag_name"].iloc[0]
        g = grp.sort_values("occurred_at_dt", kind="stable")
        intervals = g["occurred_at_dt"].diff().dropna().dt.total_seconds().div(60.0)
        asset_id = (
            str(g["asset_id"].dropna().iloc[-1])
            if not g["asset_id"].dropna().empty
            else None
        )
        count = int(len(g))
        actors.append(
            {
                "tag_name": str(tag),
                "asset_id": asset_id,
                "console_id": str(g["console_id"].dropna().iloc[-1])
                if not g["console_id"].dropna().empty
                else None,
                "alarm_type": str(g["alarm_type"].iloc[-1]),
                "occurrences": count,
                "repeats": count - 1,
                "repeat_ratio": round((count - 1) / count, 3),
                "priorities": dict(Counter(g.priority)),
                "volume_pct": round((count / total) * 100.0, 1),
                "recurrence_rate_per_hour": round((count - 1) / max(hours, 1), 2),
                "avg_recurrence_interval_min": round(float(intervals.mean()), 2)
                if not intervals.empty
                else 0.0,
                "flood_contributor": identity in flood_identities,
                "previous": previous[identity],
                "closed_minutes": round(observed[identity], 2)
                if identity in observed
                else None,
                "since_implementation": int((g.occurred_at_dt > changes[tag]).sum())
                if tag in changes and identity_counts[tag] == 1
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
    clear = df.occurred_at_dt.where(df.state == "CLEARED").groupby(df.tag_name).bfill()
    short = (clear - df.occurred_at_dt).dt.total_seconds() < min_on_delay_seconds
    df = activations(df)
    baseline_count = int(len(df))
    sim_df = df[~df["tag_name"].isin(exclude_tags) & ~short.loc[df.index]].copy()

    # Simulate debounce / chattering suppression window per tag
    if suppress_chattering_window_minutes > 0:
        kept_indices = []
        last_seen: dict[str, pd.Timestamp] = {}
        window = timedelta(minutes=suppress_chattering_window_minutes)
        for idx, row in sim_df.iterrows():
            tag = str(row["tag_name"])
            ts = row["occurred_at_dt"]
            if tag not in last_seen or (ts - last_seen[tag]) >= window:
                kept_indices.append(idx)
                last_seen[tag] = ts
        sim_df = sim_df.loc[kept_indices]

    before_group = len(sim_df)
    if group_seconds:
        # Preserve priority boundaries and unassigned assets. Count the first annunciation of each group.
        group_starts = {}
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
    }


def build_shift_report(
    site_id: str, shift_name: str = "Day Shift (06:00-14:00)", hours: int = 8
) -> dict[str, Any]:
    overview = get_overview_metrics(site_id=site_id, hours=hours)
    df = _load_events_df(site_id, hours=hours)
    bad_actors = get_bad_actors(site_id=site_id, hours=hours)[:5]
    floods = site_floods(df, site_id)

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

    unresolved = unresolved_alarms(site_id)
    major_events = []
    if not df.empty:
        major_events = (
            df[df["priority"].fillna("").str.upper().isin(["HIGH", "CRITICAL"])][
                ["tag_name", "asset_id", "state", "priority", "message", "occurred_at"]
            ]
            .tail(15)
            .to_dict(orient="records")
        )

    now = datetime.now(timezone.utc)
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
                "count": sum(r["priority"] == "CRITICAL" for r in unresolved),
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
