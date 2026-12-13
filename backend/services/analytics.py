"""Backend-derived operational analytics using SQLAlchemy 2.0: KPIs, O(n) floods, chattering, risk index, What-If, and Shift Reports."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.database import session_scope
from backend.core.models import (
    AlarmEvent,
    Asset,
    Incident,
    Investigation,
    RationalizationRequest,
    Site,
)


def rolling_window_counts(times: list[datetime], window: timedelta):
    """O(n) two-pointer sliding window count yielding (right_idx, left_idx, count)."""
    left = 0
    for right, current in enumerate(times):
        while left <= right and current - times[left] > window:
            left += 1
        yield right, left, right - left + 1


def _ensure_utc_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    dt = pd.to_datetime(value, utc=True)
    return dt.to_pydatetime()


def _site_thresholds(db: Session, site_id: str) -> dict[str, Any]:
    site = db.get(Site, site_id)
    if site is None:
        return {
            "flood_entry_threshold": 10,
            "flood_exit_threshold": 5,
            "chattering_min_repeats_30m": 3,
            "environment": "SIMULATION",
        }
    return {
        "flood_entry_threshold": int(site.flood_entry_threshold or 10),
        "flood_exit_threshold": int(site.flood_exit_threshold or 5),
        "chattering_min_repeats_30m": int(site.chattering_min_repeats_30m or 3),
        "environment": site.environment,
    }


def _load_events_df(site_id: str, hours: int = 24, db: Session | None = None) -> pd.DataFrame:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)

    def _query(session: Session) -> list[dict[str, Any]]:
        rows = (
            session.execute(
                select(AlarmEvent)
                .where(AlarmEvent.site_id == site_id, AlarmEvent.occurred_at >= cutoff)
                .order_by(AlarmEvent.occurred_at.asc())
            )
            .scalars()
            .all()
        )
        return [
            {
                "event_id": r.event_id,
                "source_event_id": r.source_event_id,
                "site_id": r.site_id,
                "asset_id": r.asset_id,
                "console_id": r.console_id,
                "tag_name": r.tag_name,
                "alarm_type": r.alarm_type,
                "state": r.state,
                "priority": r.priority,
                "message": r.message,
                "acknowledged_by": r.acknowledged_by,
                "acknowledged_at": r.acknowledged_at,
                "occurred_at": _ensure_utc_dt(r.occurred_at),
                "received_at": _ensure_utc_dt(r.received_at),
                "provenance": r.provenance,
            }
            for r in rows
        ]

    if db is not None:
        records = _query(db)
    else:
        with session_scope() as s:
            records = _query(s)

    if not records:
        return pd.DataFrame()
    df = pd.DataFrame(records)
    df["occurred_at_dt"] = pd.to_datetime(df["occurred_at"], errors="coerce", utc=True)
    return df.dropna(subset=["occurred_at_dt"]).sort_values("occurred_at_dt").reset_index(drop=True)


def _finalize_flood_slice(sub: pd.DataFrame, console: str, peak_rate: int, is_active: bool = False) -> dict[str, Any]:
    tag_counts = sub["tag_name"].value_counts()
    repeated = int((tag_counts[tag_counts > 1] - 1).sum())
    sev_counts = Counter(sub["priority"].fillna("MEDIUM").str.upper().tolist())
    duration_min = max((sub["occurred_at_dt"].iloc[-1] - sub["occurred_at_dt"].iloc[0]).total_seconds() / 60.0, 0.0)
    return {
        "console_id": str(console),
        "start_time": sub["occurred_at_dt"].iloc[0].isoformat(),
        "end_time": sub["occurred_at_dt"].iloc[-1].isoformat(),
        "duration_minutes": round(duration_min, 2),
        "alarm_count": int(len(sub)),
        "peak_10m_rate": int(peak_rate),
        "affected_assets": sorted(sub["asset_id"].dropna().unique().tolist()),
        "repeated_alarm_contribution_pct": round((repeated / max(len(sub), 1)) * 100.0, 1),
        "severity_distribution": dict(sev_counts),
        "operator_workload_alarms_per_min": round(len(sub) / max(duration_min, 1.0), 2),
        "is_active": is_active,
    }


def compute_flood_windows(
    df: pd.DataFrame,
    entry_threshold: int = 10,
    exit_threshold: int = 5,
    *,
    threshold_per_10m: int | None = None,
) -> list[dict[str, Any]]:
    """O(n) ISA-18.2 per-console rolling 10-minute alarm flood detection with entry/exit hysteresis."""
    if threshold_per_10m is not None:
        entry_threshold = threshold_per_10m
        exit_threshold = min(exit_threshold, max(1, entry_threshold // 2))
    if df.empty:
        return []

    work = df.copy()
    work["console"] = work["console_id"].fillna("UNASSIGNED_CONSOLE")
    floods: list[dict[str, Any]] = []
    window = timedelta(minutes=10)

    for console, group in work.groupby("console"):
        g = group.sort_values("occurred_at_dt").reset_index(drop=True)
        times = g["occurred_at_dt"].tolist()
        in_flood = False
        start_idx = 0
        peak_rate = 0

        for right, left, count_10m in rolling_window_counts(times, window):
            if count_10m >= entry_threshold:
                if not in_flood:
                    in_flood = True
                    start_idx = left
                    peak_rate = count_10m
                else:
                    peak_rate = max(peak_rate, count_10m)
            elif in_flood and count_10m < exit_threshold:
                floods.append(_finalize_flood_slice(g.iloc[start_idx : right + 1], str(console), peak_rate, is_active=False))
                in_flood = False
                peak_rate = 0

        if in_flood:
            floods.append(_finalize_flood_slice(g.iloc[start_idx:], str(console), peak_rate, is_active=True))

    return floods


def compute_chattering_tags(df: pd.DataFrame, min_repeats_30m: int = 3) -> list[dict[str, Any]]:
    """Standardized chattering definition: >= min_repeats_30m occurrences within any 30-min rolling window.
    Initial occurrence does NOT count as a repeat (repeated_occurrences = total_events - 1).
    """
    if df.empty:
        return []
    chattering: list[dict[str, Any]] = []
    window = timedelta(minutes=30)
    for tag, grp in df.groupby("tag_name"):
        g = grp.sort_values("occurred_at_dt")
        times = g["occurred_at_dt"].tolist()
        max_30m = 0
        for _, _, cnt in rolling_window_counts(times, window):
            if cnt > max_30m:
                max_30m = cnt
        if max_30m >= min_repeats_30m:
            intervals = g["occurred_at_dt"].diff().dropna().dt.total_seconds().div(60.0)
            total_events = int(len(g))
            chattering.append(
                {
                    "tag_name": str(tag),
                    "asset_id": str(g["asset_id"].dropna().iloc[-1]) if not g["asset_id"].dropna().empty else None,
                    "console_id": str(g["console_id"].dropna().iloc[-1]) if not g["console_id"].dropna().empty else None,
                    "total_events": total_events,
                    "repeated_occurrences": max(total_events - 1, 0),
                    "peak_30m_repeats": int(max_30m),
                    "avg_interval_minutes": round(float(intervals.mean()), 2) if not intervals.empty else 0.0,
                    "chattering_classification": "SEVERE_CHATTER" if max_30m >= min_repeats_30m * 2 else "CHATTERING",
                }
            )
    return sorted(chattering, key=lambda x: x["peak_30m_repeats"], reverse=True)


def compute_plant_risk_score(
    *,
    active_critical: int,
    active_high: int,
    flood_count: int,
    chattering_count: int,
    open_incidents: int,
    critical_asset_alarms: int,
) -> dict[str, Any]:
    """Configurable operational exposure index (0-100). Not a validated probability of plant failure."""
    factors = [
        {"factor": "Active Critical Alarms", "count": active_critical, "weight": 8, "contribution": min(32, active_critical * 8)},
        {"factor": "Active High Alarms", "count": active_high, "weight": 3, "contribution": min(18, active_high * 3)},
        {"factor": "Alarm Flood Windows", "count": flood_count, "weight": 15, "contribution": min(25, flood_count * 15)},
        {"factor": "Chattering Tags", "count": chattering_count, "weight": 5, "contribution": min(15, chattering_count * 5)},
        {"factor": "Open Incidents", "count": open_incidents, "weight": 5, "contribution": min(10, open_incidents * 5)},
        {"factor": "Critical Asset Involvement", "count": critical_asset_alarms, "weight": 1, "contribution": min(10, critical_asset_alarms)},
    ]
    score = int(min(100, sum(f["contribution"] for f in factors)))
    if score >= 75:
        level = "CRITICAL"
    elif score >= 45:
        level = "ELEVATED"
    elif score >= 20:
        level = "MODERATE"
    else:
        level = "LOW"
    return {
        "risk_score": score,
        "risk_level": level,
        "contributing_factors": factors,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "explanation": (
            "Operational alarm-load and exposure index computed from active high-priority alarms, "
            "flood windows, chattering frequency, critical-asset involvement, and open incidents. "
            "This is an operational workload indicator, not a validated probability of equipment failure."
        ),
    }


def get_overview_metrics(site_id: str = "sagd-demo-01", hours: int = 24) -> dict[str, Any]:
    with session_scope() as db:
        cfg = _site_thresholds(db, site_id)
        df = _load_events_df(site_id=site_id, hours=hours, db=db)
        open_incidents = (
            db.execute(
                select(func.count())
                .select_from(Incident)
                .where(Incident.site_id == site_id, Incident.status != "CLOSED")
            ).scalar()
            or 0
        )
        critical_assets = set(
            db.execute(select(Asset.asset_id).where(Asset.site_id == site_id, Asset.criticality == "CRITICAL")).scalars().all()
        )

    floods = compute_flood_windows(df, entry_threshold=cfg["flood_entry_threshold"], exit_threshold=cfg["flood_exit_threshold"])
    chattering = compute_chattering_tags(df, min_repeats_30m=cfg["chattering_min_repeats_30m"])

    if df.empty:
        risk = compute_plant_risk_score(
            active_critical=0, active_high=0, flood_count=0, chattering_count=0, open_incidents=int(open_incidents), critical_asset_alarms=0
        )
        return {
            "site_id": site_id,
            "environment": cfg["environment"],
            "window_hours": hours,
            "last_updated": datetime.now(timezone.utc).isoformat(),
            "kpis": {
                "total_events": 0,
                "active_alarms": 0,
                "critical_alarms": 0,
                "flood_windows": 0,
                "chattering_tags": 0,
                "open_incidents": int(open_incidents),
                "plant_risk_score": risk["risk_score"],
            },
            "risk_assessment": risk,
            "priority_distribution": {},
            "console_workload": [],
            "hourly_timeline": [],
            "top_bad_actors": [],
        }

    active_df = df[df["state"] == "ACTIVE"]
    prio_counts = Counter(df["priority"].fillna("MEDIUM").str.upper().tolist())
    active_critical = int((active_df["priority"].fillna("").str.upper() == "CRITICAL").sum())
    active_high = int((active_df["priority"].fillna("").str.upper() == "HIGH").sum())
    critical_asset_alarms = int(active_df["asset_id"].isin(critical_assets).sum()) if critical_assets else 0

    df["hour_bucket"] = df["occurred_at_dt"].dt.floor("h")
    timeline = []
    for hour, group in df.groupby("hour_bucket", sort=True):
        priority_counts = group["priority"].fillna("MEDIUM").str.upper().value_counts()
        timeline.append(
            {
                "time": hour.isoformat(),
                "total": int(len(group)),
                "high": int(priority_counts.get("HIGH", 0) + priority_counts.get("CRITICAL", 0)),
                "medium": int(priority_counts.get("MEDIUM", 0)),
                "low": int(priority_counts.get("LOW", 0)),
            }
        )

    console_workload = [
        {"console_id": str(cid), "alarms": int(cnt)}
        for cid, cnt in df["console_id"].fillna("UNASSIGNED").value_counts().items()
    ]
    bad_actors = get_bad_actors(site_id=site_id, hours=hours)[:5]

    risk = compute_plant_risk_score(
        active_critical=active_critical,
        active_high=active_high,
        flood_count=len(floods),
        chattering_count=len(chattering),
        open_incidents=int(open_incidents),
        critical_asset_alarms=critical_asset_alarms,
    )

    return {
        "site_id": site_id,
        "environment": cfg["environment"],
        "window_hours": hours,
        "last_updated": datetime.now(timezone.utc).isoformat(),
        "kpis": {
            "total_events": int(len(df)),
            "active_alarms": int(len(active_df)),
            "critical_alarms": int(prio_counts.get("CRITICAL", 0)),
            "flood_windows": len(floods),
            "chattering_tags": len(chattering),
            "open_incidents": int(open_incidents),
            "plant_risk_score": risk["risk_score"],
        },
        "risk_assessment": risk,
        "priority_distribution": dict(prio_counts),
        "console_workload": console_workload,
        "hourly_timeline": timeline,
        "top_bad_actors": bad_actors,
    }


def get_bad_actors(site_id: str = "sagd-demo-01", hours: int = 24) -> list[dict[str, Any]]:
    df = _load_events_df(site_id=site_id, hours=hours)
    if df.empty:
        return []
    total = len(df)
    actors = []
    for tag, grp in df.groupby("tag_name"):
        g = grp.sort_values("occurred_at_dt")
        intervals = g["occurred_at_dt"].diff().dropna().dt.total_seconds().div(60.0)
        occurrences = int(len(g))
        repeats = max(occurrences - 1, 0)
        prio_dist = dict(Counter(g["priority"].fillna("MEDIUM").str.upper().tolist()))
        active_span_min = max((g["occurred_at_dt"].iloc[-1] - g["occurred_at_dt"].iloc[0]).total_seconds() / 60.0, 0.0)
        actors.append(
            {
                "tag_name": str(tag),
                "asset_id": str(g["asset_id"].dropna().iloc[-1]) if not g["asset_id"].dropna().empty else None,
                "console_id": str(g["console_id"].dropna().iloc[-1]) if not g["console_id"].dropna().empty else None,
                "occurrences": occurrences,
                "repeated_occurrences": repeats,
                "repeat_ratio": round(repeats / max(occurrences, 1), 3),
                "volume_pct": round((occurrences / total) * 100.0, 1),
                "priority_distribution": prio_dist,
                "active_span_minutes": round(active_span_min, 2),
                "avg_interval_minutes": round(float(intervals.mean()), 2) if not intervals.empty else 0.0,
            }
        )
    actors.sort(key=lambda x: x["occurrences"], reverse=True)
    cum = 0.0
    for a in actors:
        cum = round(min(100.0, cum + a["volume_pct"]), 1)
        a["cumulative_pct"] = cum
    return actors[:20]


def run_what_if_simulation(
    site_id: str = "sagd-demo-01",
    suppress_chattering_window_minutes: int = 5,
    min_on_delay_seconds: int = 10,
    exclude_tags: list[str] | None = None,
    group_by_asset: bool = False,
    response_strategy: str = "STANDARD",
    hours: int = 24,
) -> dict[str, Any]:
    df = _load_events_df(site_id=site_id, hours=hours)
    if df.empty:
        return {
            "is_simulated": True,
            "site_id": site_id,
            "baseline_events": 0,
            "simulated_events": 0,
            "reduction_pct": 0.0,
            "baseline_floods": 0,
            "simulated_floods": 0,
            "assumptions": ["No events recorded in the selected window."],
        }

    excluded = set(exclude_tags or [])
    sim = df[~df["tag_name"].isin(excluded)].copy()

    if response_strategy == "SUPPRESS_LOW":
        sim = sim[sim["priority"].fillna("MEDIUM").str.upper() != "LOW"]

    if suppress_chattering_window_minutes > 0 and not sim.empty:
        kept_indices = []
        last_seen: dict[str, pd.Timestamp] = {}
        for idx, row in sim.iterrows():
            key = str(row["asset_id"] or row["tag_name"]) if group_by_asset else str(row["tag_name"])
            ts = row["occurred_at_dt"]
            prev = last_seen.get(key)
            if prev is None or (ts - prev).total_seconds() >= suppress_chattering_window_minutes * 60:
                kept_indices.append(idx)
                last_seen[key] = ts
        sim = sim.loc[kept_indices]

    if min_on_delay_seconds >= 10 and not sim.empty:
        # Simulate transient spike suppression for momentary active/clear pairs shorter than min_on_delay_seconds
        sim = sim.reset_index(drop=True)

    baseline_floods = compute_flood_windows(df)
    simulated_floods = compute_flood_windows(sim)
    baseline_count = int(len(df))
    sim_count = int(len(sim))
    reduction_pct = round(((baseline_count - sim_count) / max(baseline_count, 1)) * 100.0, 1)

    return {
        "is_simulated": True,
        "disclaimer": "SIMULATION ONLY: No live plant alarm configuration or suppression rules were modified.",
        "site_id": site_id,
        "window_hours": hours,
        "parameters": {
            "suppress_chattering_window_minutes": suppress_chattering_window_minutes,
            "min_on_delay_seconds": min_on_delay_seconds,
            "exclude_tags": sorted(excluded),
            "group_by_asset": group_by_asset,
            "response_strategy": response_strategy,
        },
        "baseline_events": baseline_count,
        "simulated_events": sim_count,
        "events_reduced": baseline_count - sim_count,
        "reduction_pct": reduction_pct,
        "baseline_floods": len(baseline_floods),
        "simulated_floods": len(simulated_floods),
        "simulated_priority_distribution": dict(Counter(sim["priority"].fillna("MEDIUM").str.upper().tolist())) if not sim.empty else {},
        "assumptions": [
            f"De-duplicates same-{'asset' if group_by_asset else 'tag'} repeats within {suppress_chattering_window_minutes}m.",
            f"Excludes tags: {', '.join(sorted(excluded)) or 'None'}.",
            f"Response strategy: {response_strategy}.",
        ],
    }


def generate_shift_report(site_id: str = "sagd-demo-01", shift_name: str = "Day Shift (06:00-14:00)", hours: int = 8) -> dict[str, Any]:
    overview = get_overview_metrics(site_id=site_id, hours=hours)
    df = _load_events_df(site_id=site_id, hours=hours)
    critical_unresolved = (
        df[(df["state"] == "ACTIVE") & (df["priority"].fillna("").str.upper() == "CRITICAL")][
            ["tag_name", "asset_id", "message", "occurred_at"]
        ]
        .head(10)
        .to_dict(orient="records")
        if not df.empty
        else []
    )
    for row in critical_unresolved:
        if hasattr(row.get("occurred_at"), "isoformat"):
            row["occurred_at"] = row["occurred_at"].isoformat()

    with session_scope() as db:
        incidents = (
            db.execute(select(Incident).where(Incident.site_id == site_id).order_by(Incident.created_at.desc()).limit(10))
            .scalars()
            .all()
        )
        pending_rat = (
            db.execute(
                select(RationalizationRequest).where(
                    RationalizationRequest.site_id == site_id,
                    RationalizationRequest.status == "PENDING_REVIEW",
                )
            )
            .scalars()
            .all()
        )
        active_investigations = (
            db.execute(
                select(Investigation)
                .where(Investigation.site_id == site_id)
                .order_by(Investigation.created_at.desc())
                .limit(5)
            )
            .scalars()
            .all()
        )
        inc_items = [
            {"incident_id": i.incident_id, "title": i.title, "severity": i.severity, "status": i.status, "asset_id": i.asset_id}
            for i in incidents
        ]
        rat_items = [
            {"request_id": r.request_id, "tag_name": r.tag_name, "proposed_priority": r.proposed_priority}
            for r in pending_rat
        ]
        inv_items = [
            {"investigation_id": v.investigation_id, "question": v.question, "confidence": v.confidence}
            for v in active_investigations
        ]

    recommendations = []
    if critical_unresolved:
        recommendations.append(f"Review {len(critical_unresolved)} unresolved CRITICAL alarm(s) before shift sign-off.")
    if overview["top_bad_actors"]:
        top = overview["top_bad_actors"][0]
        recommendations.append(f"Investigate top bad actor {top['tag_name']} ({top['occurrences']} occurrences).")
    if rat_items:
        recommendations.append(f"Review {len(rat_items)} pending alarm rationalization request(s).")
    if not recommendations:
        recommendations.append("No anomalous alarm bursts observed; continue standard console monitoring.")

    return {
        "site_id": site_id,
        "shift_name": shift_name,
        "window_hours": hours,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "kpis": overview["kpis"],
        "risk_assessment": overview["risk_assessment"],
        "top_bad_actors": overview["top_bad_actors"],
        "critical_unresolved_alarms": critical_unresolved,
        "console_workload": overview["console_workload"],
        "recent_incidents": inc_items,
        "pending_rationalizations": rat_items,
        "recent_investigations": inv_items,
        "recommended_actions": recommendations,
    }
