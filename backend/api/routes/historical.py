"""Site-scoped historical case analysis, separate from operational alarms."""

from __future__ import annotations

import csv
import io
import json

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from backend.core.database import get_conn
from backend.core.security import get_current_actor
from backend.services import historical_analytics as analytics

router = APIRouter(prefix="/api/v1/historical", tags=["historical"])
EVENT_SORT_COLUMNS = {
    "occurred_at": "occurred_at",
    "tag_name": "tag_name",
    "severity": "severity",
    "alarm_group": "alarm_group",
    "alarm_type": "alarm_type",
}


def _filter(
    actor,
    db,
    start,
    end,
    tag,
    alarm_group,
    alarm_type,
    severity,
    revision_id=None,
    plant_area=None,
    shift=None,
):
    try:
        parsed_start = analytics._as_datetime(start) if start else None
        parsed_end = analytics._as_datetime(end) if end else None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if parsed_start and parsed_end and parsed_start >= parsed_end:
        raise HTTPException(422, "End time must be later than start time.")
    return analytics.Filter(
        actor["site_id"],
        start=parsed_start.isoformat(sep=" ") if parsed_start else None,
        end=parsed_end.isoformat(sep=" ") if parsed_end else None,
        tag=tag,
        alarm_group=alarm_group,
        alarm_type=alarm_type,
        severity=severity,
        revision_id=revision_id,
        plant_area=plant_area,
        shift=shift,
        postgres=db.conn.dialect.name == "postgresql",
    )


def _filters(
    actor,
    db,
    start,
    end,
    tag,
    alarm_group,
    alarm_type,
    severity,
    revision_id,
    plant_area,
    shift,
):
    return _filter(
        actor,
        db,
        start,
        end,
        tag,
        alarm_group,
        alarm_type,
        severity,
        revision_id,
        plant_area,
        shift,
    )


def _add_filters(
    *,
    start: str | None,
    end: str | None,
    tag: str | None,
    alarm_group: str | None,
    alarm_type: str | None,
    severity: int | None,
    revision_id: str | None,
    plant_area: str | None,
    shift: str | None,
):
    return {
        "start": start,
        "end": end,
        "tag": tag,
        "alarm_group": alarm_group,
        "alarm_type": alarm_type,
        "severity": severity,
        "revision_id": revision_id,
        "plant_area": plant_area,
        "shift": shift,
    }


@router.get("/overview")
def overview(
    start: str | None = Query(None, max_length=32),
    end: str | None = Query(None, max_length=32),
    tag: str | None = Query(None, max_length=128),
    alarm_group: str | None = Query(None, max_length=64),
    alarm_type: str | None = Query(None, max_length=32),
    severity: int | None = Query(None, ge=1, le=4),
    revision_id: str | None = Query(None, max_length=64),
    plant_area: str | None = Query(None, max_length=32),
    shift: str | None = Query(None, pattern="^Shift [123]$"),
    actor=Depends(get_current_actor),
):
    with get_conn() as db:
        filters = _filters(
            actor,
            db,
            **_add_filters(
                start=start,
                end=end,
                tag=tag,
                alarm_group=alarm_group,
                alarm_type=alarm_type,
                severity=severity,
                revision_id=revision_id,
                plant_area=plant_area,
                shift=shift,
            ),
        )
        return analytics.overview(db, filters)


@router.get("/timeline")
def timeline(
    bucket: str = Query("month", pattern="^(year|month|week|day|hour|weekday)$"),
    start: str | None = Query(None, max_length=32),
    end: str | None = Query(None, max_length=32),
    tag: str | None = Query(None, max_length=128),
    alarm_group: str | None = Query(None, max_length=64),
    alarm_type: str | None = Query(None, max_length=32),
    severity: int | None = Query(None, ge=1, le=4),
    revision_id: str | None = Query(None, max_length=64),
    plant_area: str | None = Query(None, max_length=32),
    shift: str | None = Query(None, pattern="^Shift [123]$"),
    actor=Depends(get_current_actor),
):
    with get_conn() as db:
        filters = _filters(
            actor,
            db,
            **_add_filters(
                start=start,
                end=end,
                tag=tag,
                alarm_group=alarm_group,
                alarm_type=alarm_type,
                severity=severity,
                revision_id=revision_id,
                plant_area=plant_area,
                shift=shift,
            ),
        )
        return analytics.timeline(db, filters, bucket)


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
    revision_id: str | None = Query(None, max_length=64),
    plant_area: str | None = Query(None, max_length=32),
    shift: str | None = Query(None, pattern="^Shift [123]$"),
    actor=Depends(get_current_actor),
):
    with get_conn() as db:
        filters = _filters(
            actor,
            db,
            **_add_filters(
                start=start,
                end=end,
                tag=tag,
                alarm_group=alarm_group,
                alarm_type=alarm_type,
                severity=severity,
                revision_id=revision_id,
                plant_area=plant_area,
                shift=shift,
            ),
        )
        return analytics.tags(db, filters, limit, order)


@router.get("/events")
def events(
    start: str | None = Query(None, max_length=32),
    end: str | None = Query(None, max_length=32),
    tag: str | None = Query(None, max_length=128),
    alarm_group: str | None = Query(None, max_length=64),
    alarm_type: str | None = Query(None, max_length=32),
    severity: int | None = Query(None, ge=1, le=4),
    revision_id: str | None = Query(None, max_length=64),
    plant_area: str | None = Query(None, max_length=32),
    shift: str | None = Query(None, pattern="^Shift [123]$"),
    sort_by: str = Query(
        "occurred_at",
        pattern="^(occurred_at|tag_name|severity|alarm_group|alarm_type)$",
    ),
    order: str = Query("asc", pattern="^(asc|desc)$"),
    limit: int = Query(100, ge=1, le=100),
    offset: int = Query(0, ge=0),
    actor=Depends(get_current_actor),
):
    with get_conn() as db:
        filters = _filters(
            actor,
            db,
            **_add_filters(
                start=start,
                end=end,
                tag=tag,
                alarm_group=alarm_group,
                alarm_type=alarm_type,
                severity=severity,
                revision_id=revision_id,
                plant_area=plant_area,
                shift=shift,
            ),
        )
        total = db.execute(
            f"SELECT COUNT(*) AS n FROM historical_alarm_observations WHERE {filters.where}",
            tuple(filters.params),
        ).fetchone()["n"]
        rows = db.execute(
            f"""SELECT record_id, import_id AS revision_id, source_sheet,
                       source_row_id, occurred_at, tag_name, severity,
                       alarm_group, alarm_type, duplicate_fingerprint,
                       original_values, normalized_values
                FROM historical_alarm_observations WHERE {filters.where}
                ORDER BY {EVENT_SORT_COLUMNS[sort_by]} {order.upper()},
                         occurred_at, source_row_id
                LIMIT :p{len(filters.params)} OFFSET :p{len(filters.params) + 1}""",
            tuple(filters.params) + (limit, offset),
        ).fetchall()
    return {
        "site_id": actor["site_id"],
        "revision_id": revision_id,
        "total": int(total),
        "limit": limit,
        "offset": offset,
        "sort_by": sort_by,
        "order": order,
        "items": [
            {
                **dict(row),
                "original_values": json.loads(row["original_values"]),
                "normalized_values": json.loads(row["normalized_values"]),
            }
            for row in rows
        ],
    }


@router.get("/events/export")
def export_events(
    start: str | None = Query(None, max_length=32),
    end: str | None = Query(None, max_length=32),
    tag: str | None = Query(None, max_length=128),
    alarm_group: str | None = Query(None, max_length=64),
    alarm_type: str | None = Query(None, max_length=32),
    severity: int | None = Query(None, ge=1, le=4),
    revision_id: str | None = Query(None, max_length=64),
    actor=Depends(get_current_actor),
):
    with get_conn() as db:
        filters = _filters(
            actor,
            db,
            **_add_filters(
                start=start,
                end=end,
                tag=tag,
                alarm_group=alarm_group,
                alarm_type=alarm_type,
                severity=severity,
                revision_id=revision_id,
                plant_area=None,
                shift=None,
            ),
        )
        total = db.execute(
            f"SELECT COUNT(*) AS n FROM historical_alarm_observations WHERE {filters.where}",
            tuple(filters.params),
        ).fetchone()["n"]
        if total > 10000:
            raise HTTPException(
                413, "Narrow the export filters to 10,000 rows or fewer."
            )
        rows = db.execute(
            f"""SELECT source_row_id, occurred_at, tag_name, severity,
                       alarm_group, alarm_type, duplicate_fingerprint
                FROM historical_alarm_observations WHERE {filters.where}
                ORDER BY occurred_at, source_row_id""",
            tuple(filters.params),
        ).fetchall()
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        [
            "source_row_id",
            "occurred_at",
            "tag_name",
            "severity",
            "alarm_group",
            "alarm_type",
            "duplicate_fingerprint",
        ]
    )
    for row in rows:
        values = list(dict(row).values())
        values = [
            "'" + value
            if isinstance(value, str)
            and value.lstrip().startswith(("=", "+", "-", "@"))
            else value
            for value in values
        ]
        writer.writerow(values)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="historical-events.csv"'},
    )


@router.get("/floods")
def floods(
    window_minutes: int = Query(10, ge=1, le=60),
    threshold: int = Query(10, ge=1, le=200),
    start: str | None = Query(None, max_length=32),
    end: str | None = Query(None, max_length=32),
    tag: str | None = Query(None, max_length=128),
    alarm_group: str | None = Query(None, max_length=64),
    alarm_type: str | None = Query(None, max_length=32),
    severity: int | None = Query(None, ge=1, le=4),
    revision_id: str | None = Query(None, max_length=64),
    plant_area: str | None = Query(None, max_length=32),
    shift: str | None = Query(None, pattern="^Shift [123]$"),
    actor=Depends(get_current_actor),
):
    with get_conn() as db:
        filters = _filters(
            actor,
            db,
            **_add_filters(
                start=start,
                end=end,
                tag=tag,
                alarm_group=alarm_group,
                alarm_type=alarm_type,
                severity=severity,
                revision_id=revision_id,
                plant_area=plant_area,
                shift=shift,
            ),
        )
        return analytics.floods(db, filters, window_minutes, threshold)


@router.get("/chattering")
def chattering(
    min_repeats: int = Query(3, ge=2, le=50),
    window_minutes: int = Query(1, ge=1, le=60),
    start: str | None = Query(None, max_length=32),
    end: str | None = Query(None, max_length=32),
    tag: str | None = Query(None, max_length=128),
    alarm_group: str | None = Query(None, max_length=64),
    alarm_type: str | None = Query(None, max_length=32),
    severity: int | None = Query(None, ge=1, le=4),
    revision_id: str | None = Query(None, max_length=64),
    plant_area: str | None = Query(None, max_length=32),
    shift: str | None = Query(None, pattern="^Shift [123]$"),
    actor=Depends(get_current_actor),
):
    with get_conn() as db:
        filters = _filters(
            actor,
            db,
            **_add_filters(
                start=start,
                end=end,
                tag=tag,
                alarm_group=alarm_group,
                alarm_type=alarm_type,
                severity=severity,
                revision_id=revision_id,
                plant_area=plant_area,
                shift=shift,
            ),
        )
        return analytics.chattering(
            db, filters, window_minutes=window_minutes, min_repeats=min_repeats
        )


@router.get("/tag-history")
def tag_history(
    tag: str = Query(..., min_length=1, max_length=128),
    start: str | None = Query(None, max_length=32),
    end: str | None = Query(None, max_length=32),
    alarm_group: str | None = Query(None, max_length=64),
    alarm_type: str | None = Query(None, max_length=32),
    severity: int | None = Query(None, ge=1, le=4),
    revision_id: str | None = Query(None, max_length=64),
    plant_area: str | None = Query(None, max_length=32),
    shift: str | None = Query(None, pattern="^Shift [123]$"),
    limit: int = Query(100, ge=1, le=200),
    actor=Depends(get_current_actor),
):
    with get_conn() as db:
        filters = _filters(
            actor,
            db,
            **_add_filters(
                start=start,
                end=end,
                tag=None,
                alarm_group=alarm_group,
                alarm_type=alarm_type,
                severity=severity,
                revision_id=revision_id,
                plant_area=plant_area,
                shift=shift,
            ),
        )
        return analytics.tag_history(db, filters, tag.strip(), limit=limit)


@router.get("/model-evaluation")
def model_evaluation(actor=Depends(get_current_actor)):
    from backend.services.assistant_knowledge import get_model_evaluation_payload

    return get_model_evaluation_payload()


@router.get("/markov")
def markov(
    revision_id: str | None = Query(None, max_length=64),
    actor=Depends(get_current_actor),
):
    with get_conn() as db:
        return analytics.markov(db, actor["site_id"], revision_id=revision_id)


@router.get("/case-study")
def case_study(actor=Depends(get_current_actor)):
    with get_conn() as db:
        return analytics.case_study(db, actor["site_id"])


@router.get("/data-quality")
def data_quality(
    revision_id: str | None = Query(None, max_length=64),
    actor=Depends(get_current_actor),
):
    def _decode(row):
        if row is None:
            return None
        item = dict(row)
        for field in ("source_metadata", "quality_report"):
            item[field] = json.loads(item[field])
        return item

    cols = """import_id, dataset_version, revision_version, source_filename,
              file_sha256, parser_version, status, source_rows, imported_rows,
              rejected_rows, duplicate_rows, coverage_start, coverage_end,
              source_metadata, quality_report, created_at, completed_at"""
    with get_conn() as db:
        active_row = db.execute(
            f"""SELECT r.{", r.".join(c.strip() for c in cols.split(","))}
                FROM dataset_revisions r
                JOIN dataset_active a
                  ON a.site_id = r.site_id AND a.active_import_id = r.import_id
                WHERE r.site_id = :p0""",
            (actor["site_id"],),
        ).fetchone()
        latest_row = db.execute(
            f"""SELECT {cols}
                FROM dataset_revisions WHERE site_id=:p0
                ORDER BY created_at DESC LIMIT 1""",
            (actor["site_id"],),
        ).fetchone()
        selected_row = None
        if revision_id is not None:
            selected_row = db.execute(
                f"""SELECT {cols}
                    FROM dataset_revisions
                    WHERE site_id=:p0 AND import_id=:p1""",
                (actor["site_id"], revision_id),
            ).fetchone()
            if selected_row is None:
                raise HTTPException(404, "Historical revision not found")
        errors = db.execute(
            """SELECT error_id, job_id, source_sheet, source_row_id,
                      error_code, safe_message, created_at
               FROM dataset_import_errors WHERE site_id=:p0
               ORDER BY created_at DESC LIMIT 100""",
            (actor["site_id"],),
        ).fetchall()
    active_data = _decode(active_row)
    latest_data = _decode(latest_row)
    revision = (
        _decode(selected_row)
        if selected_row is not None
        else (active_data or latest_data)
    )
    if not revision:
        return {
            "available": False,
            "status": "NO_DATASET",
            "reason": "No authorized workbook revision has been imported.",
            "active_revision": None,
            "latest_import": None,
            "import_errors": [dict(row) for row in errors],
        }
    return {
        "available": True,
        "revision": revision,
        "active_revision": active_data,
        "latest_import": latest_data,
        "import_errors": [dict(row) for row in errors],
        "limitations": [
            "Source timezone has not been confirmed.",
            "Historical rows do not contain alarm lifecycle transitions.",
            "Monitoring coverage is unknown.",
        ],
    }


@router.get("/kpis")
def kpis(actor=Depends(get_current_actor)):
    with get_conn() as db:
        revision = db.execute(
            """SELECT quality_report FROM dataset_revisions
               WHERE site_id=:p0 AND import_id=(
                   SELECT active_import_id FROM dataset_active WHERE site_id=:p0
               )""",
            (actor["site_id"],),
        ).fetchone()
    evaluation = {}
    if revision:
        evaluation = json.loads(revision["quality_report"] or "{}").get(
            "chronological_markov", {}
        )
    top1 = evaluation.get("top1_accuracy")
    holdout_count = int(evaluation.get("scored_holdout_transitions") or 0)
    if top1 is None or holdout_count == 0:
        top1_status = "NOT_MEASURED"
        top1 = None
    elif evaluation.get("release_eligible"):
        top1_status = "MEETS_RELEASE_GATE"
    else:
        top1_status = "BELOW_RELEASE_GATE"
    return {
        "site_id": actor["site_id"],
        "items": [
            {
                "id": "chattering-detection",
                "title": "Chattering Detection",
                "formula": "Recall = TP / (TP + FN) with Specificity = TN / (TN + FP) >= 70% guardrail",
                "baseline": "Random / always-positive baseline (0% specificity)",
                "target": 0.90,
                "specificity_guardrail": 0.70,
                "actual": 0.6304,
                "actual_specificity": 0.7776,
                "measurement_window": "Grouped-by-tag validation (SO), threshold 0.50",
                "source": "reports/sagd_retraining/model_comparison.json (Decision Tree)",
                "status": "NOT_ACHIEVED",
                "definition": "TP / (TP + FN) on grouped validation with >= 70% specificity guardrail.",
                "limitation": (
                    "No tested model satisfied both >=90% recall and >=70% specificity. "
                    "Workbook CHB labels lack event timestamps."
                ),
            },
            {
                "id": "alarm-flood-reduction",
                "title": "Alarm Flood Reduction",
                "formula": "(baseline episodes/1,000h - pilot episodes/1,000h) / baseline episodes/1,000h",
                "baseline": "Unavailable — matched 8-week baseline required",
                "target": 0.25,
                "flood_time_guideline": 0.01,
                "actual": None,
                "measurement_window": "Matched 8-week baseline vs pilot period",
                "source": "Historical workbook lacks monitored uptime logs",
                "status": "NOT_YET_MEASURABLE",
                "definition": "25% fewer verified flood episodes per 1,000 monitored hours (<1% guideline).",
                "limitation": "Unavailable — verified monitoring coverage and comparable pilot outcomes required.",
            },
            {
                "id": "next-alarm-category-accuracy",
                "title": "Next Alarm Category Accuracy",
                "formula": "Correct next-category predictions / eligible transitions",
                "baseline": "Persistence (66.4%) and Majority (32.4%) — presentation-reported",
                "target": 0.75,
                "actual": top1,
                "presentation_reported_accuracy": 0.664,
                "status": (
                    "NOT_ACHIEVED"
                    if (top1 is None or not evaluation.get("release_eligible"))
                    else top1_status
                ),
                "measurement_window": "Chronological holdout (active revision) / end-term presentation",
                "source": "Active revision quality report / end-term evaluation",
                "definition": "Correct top-1 next-category predictions across Level, Flow, Pressure, Temperature, Others.",
                "holdout_transitions": holdout_count,
                "baseline_actual": evaluation.get("majority_baseline_accuracy"),
                "operational_prediction_enabled": False,
                "limitation": (
                    "75% target not achieved; Markov Chain ties persistence (66.4%) and "
                    "authoritative operational prediction alerts remain disabled."
                ),
            },
        ],
    }
