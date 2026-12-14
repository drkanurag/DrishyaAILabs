"""Analysis routes: first-out correlation, data quality, alarm performance."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from backend.api.routes.governance import CorrelationReviewIn, create_correlation_review
from backend.core.database import get_conn
from backend.core.security import get_current_actor, permission
from backend.services.correlation import (
    evidence_groups,
    load_evidence,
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
    rolling_alarm_peak,
)

router = APIRouter(prefix="/api/v1", tags=["analysis"])


class CorrelateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_ids: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(
        min_length=1, max_length=250
    )
    window_minutes: int = Field(default=10, ge=1, le=60)


@router.post("/analysis/correlate")
def correlate(body: CorrelateIn, actor=Depends(get_current_actor)):
    try:
        with get_conn() as conn:
            events, relationships = load_evidence(
                conn, actor["site_id"], body.event_ids
            )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return evidence_groups(events, relationships, body.window_minutes)


@router.post("/analysis/correlate/review")
def save_correlation_review(
    body: CorrelationReviewIn, actor=Depends(permission("audit"))
):
    return create_correlation_review(body, actor)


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
    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=hours)
    bounds = (site, start.isoformat(), end.isoformat())
    with get_conn() as conn:
        events = [
            dict(row)
            for row in conn.execute(
                """SELECT occurred_at, source_event_id, tag_name FROM alarm_events
                   WHERE site_id=:p0 AND occurred_at>=:p1 AND occurred_at<:p2
                     AND state='ACTIVE'""",
                bounds,
            )
        ]
        shelvings = conn.execute(
            """SELECT COUNT(*) AS n FROM alarm_shelvings
               WHERE site_id=:p0 AND approved_by IS NOT NULL
                 AND starts_at<:p2 AND expires_at>:p1
                 AND (revoked_at IS NULL OR revoked_at>:p1)
                 AND (revoked_at IS NULL OR revoked_at>starts_at)""",
            bounds,
        ).fetchone()["n"]
        incidents = conn.execute(
            """SELECT COUNT(*) AS n FROM incidents
               WHERE site_id=:p0 AND created_at>=:p1 AND created_at<:p2""",
            bounds,
        ).fetchone()["n"]
        standing = conn.execute(
            """SELECT COUNT(*) AS n FROM alarm_instances
               WHERE site_id=:p0 AND activated_at<:p1
                 AND (cleared_at IS NULL OR cleared_at>=:p1)""",
            (site, end.isoformat()),
        ).fetchone()["n"]
    return {
        "site_id": site,
        "hours": hours,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "event_count": len(events),
        "average_alarm_rate": average_alarm_rate(len(events), float(hours)),
        "peak_alarm_rate_10m": rolling_alarm_peak(r["occurred_at"] for r in events),
        "standing_alarm_count": standing,
        "shelved_alarm_count": shelvings,
        "incident_count": incidents,
        "data_completeness": data_completeness(
            events, ["occurred_at", "source_event_id", "tag_name"]
        ),
    }
