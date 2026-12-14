"""Analysis routes: first-out correlation, data quality, alarm performance."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from backend.core.database import current_site, get_conn
from backend.core.security import get_current_actor, permission
from backend.services.correlation import (
    AlarmEvent,
    first_out,
    group_by_window,
    hypotheses_for,
    repeated_patterns,
    sequence_view,
)
from backend.services.data_quality import (
    detect_duplicates,
    detect_missing_sequences,
    detect_out_of_order,
    quality_status,
)
from backend.services.performance import (
    average_alarm_rate,
    data_completeness,
    metric_catalogue,
    peak_alarm_rate,
)

router = APIRouter(prefix="/api/v1", tags=["analysis"])


class CorrelateIn(BaseModel):
    events: list[dict[str, Any]]
    window_minutes: int = 10
    relationships: dict[str, list[str]] = Field(default_factory=dict)


@router.post("/analysis/correlate")
def correlate(body: CorrelateIn, actor=Depends(get_current_actor)):
    parsed = []
    for e in body.events:
        ts = e.get("occurred_at")
        if isinstance(ts, str):
            ts = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        parsed.append(
            AlarmEvent(
                event_id=str(e.get("event_id", "")),
                tag_name=str(e.get("tag_name", "")),
                asset_id=e.get("asset_id"),
                process_unit=e.get("process_unit"),
                occurred_at=ts or datetime.now(timezone.utc),
                priority=e.get("priority"),
                message=e.get("message"),
            )
        )
    rels = {k: set(v) for k, v in body.relationships.items()}
    groups = group_by_window(parsed, body.window_minutes)
    out_groups = []
    for group in groups:
        out_groups.append(
            {
                "first_out": None if not group else first_out(group).__dict__,
                "sequence": sequence_view(group),
                "hypotheses": hypotheses_for(group, rels),
                "asset_links": [],
                "fingerprint": __import__(
                    "backend.services.correlation", fromlist=["fingerprint"]
                ).fingerprint(group),
            }
        )
    return {
        "window_minutes": body.window_minutes,
        "group_count": len(groups),
        "groups": out_groups,
        "repeated_patterns": repeated_patterns(groups),
    }


@router.post("/analysis/correlate/review")
def save_correlation_review(body: dict[str, Any], actor=Depends(permission("audit"))):
    from backend.services.governance import correlation_review_create

    site = current_site.get()
    with get_conn() as conn:
        return correlation_review_create(conn, site, actor, body)


class DataQualityIn(BaseModel):
    events: list[dict[str, Any]]


@router.post("/analysis/data-quality")
def data_quality(body: DataQualityIn, actor=Depends(get_current_actor)):
    events = body.events
    return {
        "out_of_order": detect_out_of_order(events),
        "duplicates": detect_duplicates(events),
        "missing_sequences": detect_missing_sequences(
            [e.get("sequence") for e in events if isinstance(e.get("sequence"), int)]
        ),
        "quality": [quality_status(e) for e in events],
        "completeness": data_completeness(
            events, ["occurred_at", "source_event_id", "tag_name"]
        ),
    }


@router.get("/analysis/performance/metrics")
def performance_metrics(actor=Depends(get_current_actor)):
    return {"metrics": metric_catalogue()}


@router.get("/analysis/performance/summary")
def performance_summary(
    actor=Depends(get_current_actor),
    hours: int = Query(default=24, ge=1, le=720),
):
    site = actor["site_id"]
    with get_conn() as conn:
        end = datetime.now(timezone.utc)
        start = (end - timedelta(hours=hours)).isoformat()
        events = conn.execute(
            "SELECT occurred_at FROM alarm_events WHERE site_id=:p0 AND occurred_at>=:p1 AND occurred_at<:p2",
            (site, start, end.isoformat()),
        ).fetchall()
        count = len(events)
        avg = average_alarm_rate(count, float(hours))
        # peak per 10-min window
        from collections import Counter

        buckets: Counter = Counter()
        for r in events:
            dt = r["occurred_at"]
            if isinstance(dt, str):
                dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
            buckets[
                dt.replace(minute=(dt.minute // 10) * 10, second=0, microsecond=0)
            ] += 1
        peak = peak_alarm_rate(list(buckets.values()))
        shelvings = conn.execute(
            "SELECT COUNT(*) AS n FROM alarm_shelvings WHERE site_id=:p0", (site,)
        ).fetchone()["n"]
        incidents = conn.execute(
            "SELECT COUNT(*) AS n FROM incidents WHERE site_id=:p0", (site,)
        ).fetchone()["n"]
    return {
        "site_id": site,
        "hours": hours,
        "event_count": count,
        "average_alarm_rate": avg,
        "peak_alarm_rate_10m": peak,
        "shelved_alarm_count": shelvings,
        "incident_count": incidents,
        "data_completeness": data_completeness(
            [
                {
                    "occurred_at": r["occurred_at"],
                    "source_event_id": "x",
                    "tag_name": "x",
                }
                for r in events
            ],
            ["occurred_at", "source_event_id", "tag_name"],
        ),
    }
