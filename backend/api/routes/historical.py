"""Historical SAGD alarm analytics, keystroke-separated from live alarms."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from backend.core.database import get_conn
from backend.core.security import get_current_actor
from backend.services import historical_analytics as analytics

router = APIRouter(prefix="/api/v1/historical", tags=["historical"])


def _filter(actor, start, end, tag, alarm_group, alarm_type, severity):
    return analytics.Filter(
        actor["site_id"],
        start=start,
        end=end,
        tag=tag,
        alarm_group=alarm_group,
        alarm_type=alarm_type,
        severity=severity,
    )


@router.get("/overview")
def overview(
    start: str | None = Query(None, max_length=32),
    end: str | None = Query(None, max_length=32),
    tag: str | None = Query(None, max_length=128),
    alarm_group: str | None = Query(None, max_length=64),
    alarm_type: str | None = Query(None, max_length=32),
    severity: int | None = Query(None, ge=1, le=4),
    actor=Depends(get_current_actor),
):
    with get_conn() as db:
        return analytics.overview(
            db, _filter(actor, start, end, tag, alarm_group, alarm_type, severity)
        )


@router.get("/timeline")
def timeline(
    bucket: str = Query("month", pattern="^(day|week|month|hour|weekday)$"),
    start: str | None = Query(None, max_length=32),
    end: str | None = Query(None, max_length=32),
    tag: str | None = Query(None, max_length=128),
    alarm_group: str | None = Query(None, max_length=64),
    alarm_type: str | None = Query(None, max_length=32),
    severity: int | None = Query(None, ge=1, le=4),
    actor=Depends(get_current_actor),
):
    with get_conn() as db:
        return analytics.timeline(
            db,
            _filter(actor, start, end, tag, alarm_group, alarm_type, severity),
            bucket,
        )


@router.get("/tags")
def tags(
    limit: int = Query(20, ge=1, le=100),
    order: str = Query("desc", pattern="^(asc|desc)$"),
    start: str | None = Query(None, max_length=32),
    end: str | None = Query(None, max_length=32),
    tag: str | None = Query(None, max_length=128),
    alarm_group: str | None = Query(None, max_length=64),
    alarm_type: str | None = Query(None, max_length=32),
    severity: int | None = Query(None, ge=1, le=4),
    actor=Depends(get_current_actor),
):
    with get_conn() as db:
        return analytics.tags(
            db,
            _filter(actor, start, end, tag, alarm_group, alarm_type, severity),
            limit,
            order,
        )


@router.get("/floods")
def floods(
    window_minutes: int = Query(10, ge=1, le=60),
    threshold: int = Query(10, ge=1, le=200),
    start: str | None = Query(None, max_length=32),
    end: str | None = Query(None, max_length=32),
    actor=Depends(get_current_actor),
):
    with get_conn() as db:
        return analytics.floods(
            db,
            _filter(actor, start, end, None, None, None, None),
            window_minutes,
            threshold,
        )


@router.get("/chattering")
def chattering(
    min_repeats: int = Query(3, ge=2, le=50),
    start: str | None = Query(None, max_length=32),
    end: str | None = Query(None, max_length=32),
    actor=Depends(get_current_actor),
):
    with get_conn() as db:
        return analytics.chattering(
            db,
            _filter(actor, start, end, None, None, None, None),
            min_repeats=min_repeats,
        )


@router.get("/markov")
def markov(actor=Depends(get_current_actor)):
    with get_conn() as db:
        return analytics.markov(db, actor["site_id"])


@router.get("/case-study")
def case_study(actor=Depends(get_current_actor)):
    return analytics.case_study()
