"""Backend-derived operational analytics: KPIs, ISA-18.2 floods, Bad Actors, What-If, Shift Reports."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

import pandas as pd

from backend.core.database import get_conn


def _load_events_df(site_id: str, hours: int = 24) -> pd.DataFrame:
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT event_id, source_event_id, site_id, asset_id, console_id, tag_name,
                      alarm_type, state, priority, message, acknowledged_by, acknowledged_at,
                      occurred_at, received_at, provenance
               FROM alarm_events
               WHERE site_id = ? AND occurred_at >= ?
               ORDER BY occurred_at ASC""",
            (site_id, cutoff),
        ).fetchall()
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame([dict(r) for r in rows])
    df["occurred_at_dt"] = pd.to_datetime(df["occurred_at"], errors="coerce", utc=True)
    return df.dropna(subset=["occurred_at_dt"]).sort_values("occurred_at_dt").reset_index(drop=True)


def compute_flood_windows(df: pd.DataFrame, threshold_per_10m: int = 10) -> list[dict[str, Any]]:
    """ISA-18.2 per-console rolling 10-minute alarm flood detection (never mixes consoles)."""
    if df.empty:
        return []
    work = df.copy()
    work["console"] = work["console_id"].fillna("UNASSIGNED_CONSOLE")
    floods: list[dict[str, Any]] = []

    for console, group in work.groupby("console"):
        g = group.sort_values("occurred_at_dt").reset_index(drop=True)
        times = g["occurred_at_dt"].tolist()
        in_flood = False
        start_idx = 0
        peak_rate = 0
        for i, t in enumerate(times):
            window_start = t - timedelta(minutes=10)
            count_10m = sum(1 for x in times[: i + 1] if x >= window_start)
            if count_10m >= threshold_per_10m:
                if not in_flood:
                    in_flood = True
                    start_idx = max(0, i - count_10m + 1)
                    peak_rate = count_10m
                else:
                    peak_rate = max(peak_rate, count_10m)
            elif in_flood:
                # End flood when rolling 10m rate drops below half threshold (ISA-18.2 exit criteria)
                if count_10m < max(5, threshold_per_10m // 2):
                    sub = g.iloc[start_idx : i + 1]
                    tag_counts = sub["tag_name"].value_counts()
                    repeated = int((tag_counts[tag_counts > 1] - 1).sum())
                    floods.append({
                        "console_id": str(console),
                        "start_time": sub["occurred_at_dt"].iloc[0].isoformat(),
                        "end_time": sub["occurred_at_dt"].iloc[-1].isoformat(),
                        "duration_minutes": round(
                            (sub["occurred_at_dt"].iloc[-1] - sub["occurred_at_dt"].iloc[0]).total_seconds() / 60.0, 2
                        ),
                        "alarm_count": int(len(sub)),
                        "peak_10m_rate": int(peak_rate),
                        "affected_assets": sorted(sub["asset_id"].dropna().unique().tolist()),
                        "repeated_alarm_contribution_pct": round((repeated / max(len(sub), 1)) * 100.0, 1),
                    })
                    in_flood = False
        if in_flood:
            sub = g.iloc[start_idx:]
            tag_counts = sub["tag_name"].value_counts()
            repeated = int((tag_counts[tag_counts > 1] - 1).sum())
            floods.append({
                "console_id": str(console),
                "start_time": sub["occurred_at_dt"].iloc[0].isoformat(),
                "end_time": sub["occurred_at_dt"].iloc[-1].isoformat(),
                "duration_minutes": round(
                    max((sub["occurred_at_dt"].iloc[-1] - sub["occurred_at_dt"].iloc[0]).total_seconds() / 60.0, 1.0), 2
                ),
                "alarm_count": int(len(sub)),
                "peak_10m_rate": int(peak_rate),
                "affected_assets": sorted(sub["asset_id"].dropna().unique().tolist()),
                "repeated_alarm_contribution_pct": round((repeated / max(len(sub), 1)) * 100.0, 1),
            })
    return floods


def compute_chattering_tags(df: pd.DataFrame, min_repeats_30m: int = 3) -> list[dict[str, Any]]:
    """Identify tags exhibiting >= min_repeats_30m occurrences within any 30-minute window."""
    if df.empty:
        return []
    chattering: list[dict[str, Any]] = []
    for tag, grp in df.groupby("tag_name"):
        g = grp.sort_values("occurred_at_dt")
        times = g["occurred_at_dt"].tolist()
        max_30m = 0
        for i, t in enumerate(times):
            cnt = sum(1 for x in times[: i + 1] if x >= t - timedelta(minutes=30))
            max_30m = max(max_30m, cnt)
        if max_30m >= min_repeats_30m:
            intervals = g["occurred_at_dt"].diff().dropna().dt.total_seconds().div(60.0)
            chattering.append({
                "tag_name": str(tag),
                "asset_id": str(g["asset_id"].dropna().iloc[-1]) if not g["asset_id"].dropna().empty else None,
                "console_id": str(g["console_id"].dropna().iloc[-1]) if not g["console_id"].dropna().empty else None,
                "total_events": int(len(g)),
                "peak_30m_repeats": int(max_30m),
                "avg_interval_minutes": round(float(intervals.mean()), 2) if not intervals.empty else 0.0,
            })
    return sorted(chattering, key=lambda x: x["peak_30m_repeats"], reverse=True)


def get_overview_metrics(site_id: str = "sagd-demo-01", hours: int = 24) -> dict[str, Any]:
    df = _load_events_df(site_id, hours=hours)
    with get_conn() as conn:
        open_incidents = conn.execute(
            "SELECT COUNT(*) FROM incidents WHERE site_id = ? AND status != 'CLOSED'", (site_id,)
        ).fetchone()[0]
        site_row = conn.execute("SELECT environment FROM sites WHERE site_id = ?", (site_id,)).fetchone()
        env = site_row["environment"] if site_row else "SIMULATION"

    if df.empty:
        return {
            "site_id": site_id,
            "environment": env,
            "last_updated": datetime.now(timezone.utc).isoformat(),
            "kpis": {"active_alarms": 0, "flood_windows": 0, "chattering_tags": 0, "open_incidents": int(open_incidents)},
            "priority_distribution": {},
            "timeline": [],
            "console_workload": [],
            "plant_risk_score": 0,
            "plant_risk_level": "Nominal",
        }

    # Latest state per tag determines currently active alarms
    latest_by_tag = df.groupby("tag_name").tail(1)
    active_df = latest_by_tag[latest_by_tag["state"] == "ACTIVE"]
    active_count = int(len(active_df))

    floods = compute_flood_windows(df, threshold_per_10m=5 if len(df) < 80 else 10)
    chattering = compute_chattering_tags(df, min_repeats_30m=3)

    prio_counts = Counter(df["priority"].fillna("MEDIUM").str.upper())
    total_ev = max(len(df), 1)
    prio_dist = {
        k: {"count": int(v), "pct": round((v / total_ev) * 100.0, 1)}
        for k, v in prio_counts.items()
    }

    # Hourly timeline
    df["hour_bucket"] = df["occurred_at_dt"].dt.strftime("%H:00")
    timeline = []
    for hour, grp in df.groupby("hour_bucket", sort=True):
        p_grp = grp["priority"].fillna("MEDIUM").str.upper().value_counts().to_dict()
        timeline.append({
            "time": hour,
            "total": int(len(grp)),
            "high": int(p_grp.get("HIGH", 0) + p_grp.get("CRITICAL", 0)),
            "medium": int(p_grp.get("MEDIUM", 0)),
            "low": int(p_grp.get("LOW", 0)),
        })

    # Console workload
    console_workload = []
    for console, grp in df.groupby(df["console_id"].fillna("UNASSIGNED")):
        rate_hr = round(len(grp) / max(hours, 1), 2)
        console_workload.append({
            "console_id": str(console),
            "total_alarms": int(len(grp)),
            "alarms_per_hour": rate_hr,
            "isa18_status": "OVERLOADED" if rate_hr > 12 else ("ELEVATED" if rate_hr > 6 else "MANAGEABLE"),
        })

    high_active = int((active_df["priority"].fillna("").str.upper().isin(["HIGH", "CRITICAL"])).sum())
    risk_score = min(100, active_count * 6 + high_active * 10 + len(chattering) * 8 + len(floods) * 14)
    risk_level = "Elevated" if risk_score >= 60 else ("Moderate" if risk_score >= 30 else "Nominal")

    return {
        "site_id": site_id,
        "environment": env,
        "last_updated": datetime.now(timezone.utc).isoformat(),
        "kpis": {
            "active_alarms": active_count,
            "flood_windows": int(len(floods)),
            "chattering_tags": int(len(chattering)),
            "open_incidents": int(open_incidents),
        },
        "priority_distribution": prio_dist,
        "timeline": timeline,
        "console_workload": console_workload,
        "plant_risk_score": int(risk_score),
        "plant_risk_level": risk_level,
        "is_simulation": env == "SIMULATION",
    }


def get_bad_actors(site_id: str = "sagd-demo-01", hours: int = 24) -> list[dict[str, Any]]:
    df = _load_events_df(site_id, hours=hours)
    if df.empty:
        return []
    total = len(df)
    floods = compute_flood_windows(df, threshold_per_10m=5 if total < 80 else 10)
    flood_assets = {a for f in floods for a in f["affected_assets"]}

    actors = []
    for tag, grp in df.groupby("tag_name"):
        g = grp.sort_values("occurred_at_dt")
        intervals = g["occurred_at_dt"].diff().dropna().dt.total_seconds().div(60.0)
        asset_id = str(g["asset_id"].dropna().iloc[-1]) if not g["asset_id"].dropna().empty else None
        count = int(len(g))
        actors.append({
            "tag_name": str(tag),
            "asset_id": asset_id,
            "console_id": str(g["console_id"].dropna().iloc[-1]) if not g["console_id"].dropna().empty else None,
            "alarm_type": str(g["alarm_type"].iloc[-1]),
            "occurrences": count,
            "volume_pct": round((count / total) * 100.0, 1),
            "recurrence_rate_per_hour": round(count / max(hours, 1), 2),
            "avg_recurrence_interval_min": round(float(intervals.mean()), 2) if not intervals.empty else 0.0,
            "flood_contributor": asset_id in flood_assets if asset_id else False,
            "high_priority_count": int(g["priority"].fillna("").str.upper().isin(["HIGH", "CRITICAL"]).sum()),
        })
    actors.sort(key=lambda x: x["occurrences"], reverse=True)
    cum = 0.0
    for a in actors:
        cum = round(min(100.0, cum + a["volume_pct"]), 1)
        a["cumulative_pct"] = cum
    return actors


def simulate_what_if(
    site_id: str,
    suppress_chattering_window_minutes: int,
    min_on_delay_seconds: int,
    exclude_tags: list[str],
    hours: int,
) -> dict[str, Any]:
    df = _load_events_df(site_id, hours=hours)
    if df.empty:
        return {
            "is_simulation": True,
            "disclaimer": "SIMULATION ONLY — Not an actual operational outcome.",
            "baseline_events": 0,
            "simulated_events": 0,
            "reduction_pct": 0.0,
        }

    baseline_count = int(len(df))
    sim_df = df[~df["tag_name"].isin(exclude_tags)].copy()

    # Simulate debounce / chattering suppression window per tag
    if suppress_chattering_window_minutes > 0:
        kept_indices = []
        last_seen: dict[str, pd.Timestamp] = {}
        window = timedelta(minutes=suppress_chattering_window_minutes, seconds=min_on_delay_seconds)
        for idx, row in sim_df.iterrows():
            tag = str(row["tag_name"])
            ts = row["occurred_at_dt"]
            if tag not in last_seen or (ts - last_seen[tag]) >= window:
                kept_indices.append(idx)
                last_seen[tag] = ts
        sim_df = sim_df.loc[kept_indices]

    sim_count = int(len(sim_df))
    reduction = round(((baseline_count - sim_count) / max(baseline_count, 1)) * 100.0, 1)
    return {
        "is_simulation": True,
        "disclaimer": "SIMULATION ONLY — Estimated impact under proposed alarm-rationalization rules; not an actual plant outcome.",
        "baseline_events": baseline_count,
        "simulated_events": sim_count,
        "events_suppressed": baseline_count - sim_count,
        "reduction_pct": reduction,
        "baseline_floods": len(compute_flood_windows(df, threshold_per_10m=5 if baseline_count < 80 else 10)),
        "simulated_floods": len(compute_flood_windows(sim_df, threshold_per_10m=5 if baseline_count < 80 else 10)),
    }


def build_shift_report(site_id: str = "sagd-demo-01", shift_name: str = "Day Shift (06:00-14:00)", hours: int = 8) -> dict[str, Any]:
    overview = get_overview_metrics(site_id=site_id, hours=hours)
    df = _load_events_df(site_id, hours=hours)
    bad_actors = get_bad_actors(site_id=site_id, hours=hours)[:5]
    floods = compute_flood_windows(df, threshold_per_10m=5 if len(df) < 80 else 10)

    with get_conn() as conn:
        incidents = [
            dict(r)
            for r in conn.execute(
                "SELECT incident_id, title, severity, status, asset_id, assigned_to, created_at FROM incidents WHERE site_id = ? ORDER BY created_at DESC LIMIT 10",
                (site_id,),
            ).fetchall()
        ]
        investigations = [
            dict(r)
            for r in conn.execute(
                "SELECT investigation_id, question, answer, confidence, created_at FROM investigations WHERE site_id = ? ORDER BY created_at DESC LIMIT 5",
                (site_id,),
            ).fetchall()
        ]

    unresolved = []
    major_events = []
    if not df.empty:
        latest = df.groupby("tag_name").tail(1)
        unresolved = latest[latest["state"] == "ACTIVE"][
            ["tag_name", "asset_id", "priority", "message", "occurred_at"]
        ].to_dict(orient="records")
        major_events = df[df["priority"].fillna("").str.upper().isin(["HIGH", "CRITICAL"])][
            ["tag_name", "asset_id", "state", "priority", "message", "occurred_at"]
        ].tail(15).to_dict(orient="records")

    now = datetime.now(timezone.utc)
    return {
        "site_id": site_id,
        "shift_name": shift_name,
        "period_start": (now - timedelta(hours=hours)).isoformat(),
        "period_end": now.isoformat(),
        "environment": overview["environment"],
        "kpis": overview["kpis"],
        "major_alarm_events": major_events,
        "unresolved_alarms": unresolved,
        "repeated_tags": bad_actors,
        "flood_periods": floods,
        "incidents_requiring_followup": incidents,
        "ai_investigation_summaries": investigations,
    }
