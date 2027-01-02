"""Query the active, immutable SAGD historical dataset revision.

All numbers come from ``historical_alarm_observations``. Aggregates run in SQL;
only the flood scan reads timestamps, because a rolling window needs row order.

The log has no clear events and no console ids. Chattering here is a
repetition proxy, and floods are plant-wide.
"""

from __future__ import annotations

import json
from bisect import bisect_left
from datetime import datetime, timedelta
from typing import Any

from backend.core.database import Database
from src.sagd_windows import (
    duplicate_sensitivity,
    flood_episodes,
    peak_count,
    union_intervals,
)

SHIFT_BOUNDS = ((6, 14, "Shift 1"), (14, 22, "Shift 2"), (22, 6, "Shift 3"))


def _as_datetime(value: Any) -> datetime:
    """Read a timestamp that SQLite may return as text."""
    result = (
        value
        if isinstance(value, datetime)
        else datetime.fromisoformat(str(value).replace(" ", "T", 1))
    )
    if result.tzinfo is not None and result.utcoffset() is not None:
        raise ValueError(
            "Source timestamps are timezone-naive; confirm the source timezone before filtering with offsets."
        )
    return result


class Filter:
    def __init__(
        self,
        site_id: str,
        start: str | None = None,
        end: str | None = None,
        tag: str | None = None,
        alarm_group: str | None = None,
        alarm_type: str | None = None,
        severity: int | None = None,
        revision_id: str | None = None,
        plant_area: str | None = None,
        shift: str | None = None,
        postgres: bool = False,
    ) -> None:
        self.site_id = site_id
        self.revision_id = revision_id
        self.start = start
        self.end = end
        self.tag = tag
        self.alarm_group = alarm_group
        self.alarm_type = alarm_type
        self.severity = severity
        self.plant_area = plant_area
        self.shift = shift
        self.postgres = postgres
        self.parts = ["site_id=:p0"]
        self.params: list[Any] = [site_id]
        if revision_id is None:
            self.parts.append(
                "import_id=(SELECT active_import_id FROM dataset_active WHERE site_id=:p0)"
            )
        else:
            self.params.append(revision_id)
            self.parts.append(f"import_id=:p{len(self.params) - 1}")
        for column, value in (
            ("occurred_at >=", start),
            ("occurred_at <", end),
            ("tag_name=", tag),
            ("alarm_group=", alarm_group),
            ("alarm_type=", alarm_type),
            ("plant_area=", plant_area),
        ):
            if value not in (None, ""):
                self.params.append(value)
                self.parts.append(f"{column}:p{len(self.params) - 1}")
        if severity is not None:
            self.params.append(int(severity))
            self.parts.append(f"severity=:p{len(self.params) - 1}")
        if shift:
            if shift not in {"Shift 1", "Shift 2", "Shift 3"}:
                raise ValueError("Unknown shift.")
            if shift == "Shift 1":
                condition = "hour >= 6 AND hour < 14"
            elif shift == "Shift 2":
                condition = "hour >= 14 AND hour < 22"
            else:
                condition = "hour >= 22 OR hour < 6"
            hour = (
                "CAST(EXTRACT(HOUR FROM occurred_at) AS INTEGER)"
                if postgres
                else "CAST(strftime('%H', occurred_at) AS INTEGER)"
            )
            self.parts.append("(" + condition.replace("hour", hour) + ")")

    @property
    def where(self) -> str:
        return " AND ".join(self.parts)


def _postgres(bind) -> bool:
    return bind.conn.dialect.name == "postgresql"


def _bucket(expr: str, bucket: str, pg: bool) -> str:
    if bucket == "year":
        return f"to_char({expr}, 'YYYY')" if pg else f"strftime('%Y', {expr})"
    if bucket == "month":
        return f"to_char({expr}, 'YYYY-MM')" if pg else f"strftime('%Y-%m', {expr})"
    if bucket == "week":
        if pg:
            return f"to_char({expr}, 'IYYY-\"W\"IW')"
        # Compute ISO 8601 week-year and week number in SQLite:
        # shift date to Thursday of the same ISO week (Monday=0 .. Sunday=6),
        # then take that Thursday's year and ordinal week.
        thu = f"date({expr}, '-' || ((CAST(strftime('%w', {expr}) AS INTEGER) + 6) % 7) || ' days', '+3 days')"
        return (
            f"strftime('%Y', {thu}) || '-W' || "
            f"printf('%02d', ((CAST(strftime('%j', {thu}) AS INTEGER) - 1) / 7) + 1)"
        )
    if bucket == "day":
        return (
            f"to_char({expr}, 'YYYY-MM-DD')" if pg else f"strftime('%Y-%m-%d', {expr})"
        )
    if bucket == "hour":
        return (
            f"CAST(EXTRACT(HOUR FROM {expr}) AS INTEGER)"
            if pg
            else f"CAST(strftime('%H', {expr}) AS INTEGER)"
        )
    if bucket == "weekday":
        return (
            f"EXTRACT(ISODOW FROM {expr})::int"
            if pg
            else f"CAST(strftime('%w', {expr}) AS INTEGER)"
        )
    raise ValueError(f"Unknown bucket: {bucket}")


def _shift(hour: int) -> str:
    for start, end, name in SHIFT_BOUNDS:
        if start < end and start <= hour < end:
            return name
        if start > end and (hour >= start or hour < end):
            return name
    return "Shift 3"


def _range_metadata(db: Database, f: Filter) -> dict[str, Any]:
    row = db.execute(
        f"""SELECT MIN(occurred_at) AS first_at, MAX(occurred_at) AS last_at
            FROM historical_alarm_observations WHERE {f.where}""",
        tuple(f.params),
    ).fetchone()
    return {
        "first_at": str(row["first_at"]) if row["first_at"] else None,
        "last_at": str(row["last_at"]) if row["last_at"] else None,
        "source": "HISTORICAL CASE DATA",
        "timezone": "source timestamps have no timezone; shown as recorded",
    }


def overview(db: Database, f: Filter) -> dict[str, Any]:
    totals = db.execute(
        f"""SELECT COUNT(*) AS records, COUNT(DISTINCT tag_name) AS tags,
                   COUNT(DISTINCT alarm_group) AS groups_
            FROM historical_alarm_observations WHERE {f.where}""",
        tuple(f.params),
    ).fetchone()
    severities = db.execute(
        f"""SELECT severity, COUNT(*) AS n FROM historical_alarm_observations
            WHERE {f.where} GROUP BY severity ORDER BY severity""",
        tuple(f.params),
    ).fetchall()
    types = db.execute(
        f"""SELECT alarm_type, COUNT(*) AS n FROM historical_alarm_observations
            WHERE {f.where} GROUP BY alarm_type ORDER BY n DESC""",
        tuple(f.params),
    ).fetchall()
    areas = db.execute(
        f"""SELECT plant_area, COUNT(*) AS n FROM historical_alarm_observations
            WHERE {f.where} GROUP BY plant_area""",
        tuple(f.params),
    ).fetchall()
    series = db.execute(
        f"""SELECT COUNT(*) AS n FROM historical_alarm_observations
            WHERE {f.where} AND is_3k_series""",
        tuple(f.params),
    ).fetchone()
    groups = db.execute(
        f"""SELECT alarm_group, COUNT(*) AS n FROM historical_alarm_observations
            WHERE {f.where} GROUP BY alarm_group ORDER BY n DESC""",
        tuple(f.params),
    ).fetchall()
    return {
        "range": _range_metadata(db, f),
        "totals": {
            "records": int(totals["records"]),
            "unique_tags": int(totals["tags"]),
            "alarm_groups": int(totals["groups_"]),
            "three_k_series": int(series["n"]),
            "evaporator_records": int(
                next((r["n"] for r in areas if r["plant_area"] == "Evaporator"), 0)
            ),
            "miscellaneous_records": int(
                next((r["n"] for r in areas if r["plant_area"] == "Miscellaneous"), 0)
            ),
        },
        "severity": [
            {"severity": int(r["severity"]), "count": int(r["n"])} for r in severities
        ],
        "alarm_types": [
            {"alarm_type": r["alarm_type"], "count": int(r["n"])} for r in types
        ],
        "plant_area": [
            {"plant_area": r["plant_area"], "count": int(r["n"])} for r in areas
        ],
        "grouping_counts": [
            {"alarm_group": r["alarm_group"], "count": int(r["n"])} for r in groups
        ],
        "note": "Timestamp-only log: no ACTIVE/CLEARED state and no console ids.",
    }


def timeline(
    db: Database, f: Filter, bucket: str = "month", limit: int = 400
) -> dict[str, Any]:
    pg = _postgres(db)
    key = _bucket("occurred_at", bucket, pg)
    if bucket == "hour":
        rows = db.execute(
            f"""SELECT {key} AS bucket, COUNT(*) AS n
                FROM historical_alarm_observations WHERE {f.where}
                GROUP BY 1 ORDER BY 1""",
            tuple(f.params),
        ).fetchall()
        return {
            "bucket": "hour",
            "points": [
                {"bucket": int(r["bucket"]), "count": int(r["n"])} for r in rows
            ],
            "shift_totals": _shift_totals(db, f),
            "range": _range_metadata(db, f),
        }
    if bucket == "weekday":
        rows = db.execute(
            f"""SELECT {key} AS bucket, COUNT(*) AS n
                FROM historical_alarm_observations WHERE {f.where}
                GROUP BY 1 ORDER BY 1""",
            tuple(f.params),
        ).fetchall()
        names = [
            "Sunday",
            "Monday",
            "Tuesday",
            "Wednesday",
            "Thursday",
            "Friday",
            "Saturday",
        ]
        if pg:
            names = [
                "Monday",
                "Tuesday",
                "Wednesday",
                "Thursday",
                "Friday",
                "Saturday",
                "Sunday",
            ]
        return {
            "bucket": "weekday",
            "points": [
                {
                    "bucket": names[int(r["bucket"]) - 1]
                    if pg
                    else names[int(r["bucket"])],
                    "count": int(r["n"]),
                }
                for r in rows
            ],
            "range": _range_metadata(db, f),
        }
    limit_param = f"p{len(f.params)}"
    rows = db.execute(
        f"""SELECT {key} AS bucket, COUNT(*) AS n
            FROM historical_alarm_observations WHERE {f.where}
            GROUP BY 1 ORDER BY 1 DESC LIMIT :{limit_param}""",
        tuple(f.params) + (limit,),
    ).fetchall()
    points = [{"bucket": str(r["bucket"]), "count": int(r["n"])} for r in rows]
    points.reverse()
    return {"bucket": bucket, "points": points, "range": _range_metadata(db, f)}


def _shift_totals(db: Database, f: Filter) -> list[dict[str, Any]]:
    pg = _postgres(db)
    key = _bucket("occurred_at", "hour", pg)
    rows = db.execute(
        f"""SELECT {key} AS hour, COUNT(*) AS n
            FROM historical_alarm_observations WHERE {f.where} GROUP BY 1""",
        tuple(f.params),
    ).fetchall()
    totals = {"Shift 1": 0, "Shift 2": 0, "Shift 3": 0}
    for row in rows:
        totals[_shift(int(row["hour"]))] += int(row["n"])
    return [{"shift": name, "count": count} for name, count in totals.items()]


def tags(
    db: Database, f: Filter, limit: int = 20, order: str = "desc"
) -> dict[str, Any]:
    direction = "DESC" if order != "asc" else "ASC"
    limit_param = f"p{len(f.params)}"
    rows = db.execute(
        f"""SELECT tag_name, alarm_group, alarm_type, COUNT(*) AS n,
                   MIN(occurred_at) AS first_at, MAX(occurred_at) AS last_at
            FROM historical_alarm_observations WHERE {f.where}
            GROUP BY tag_name, alarm_group, alarm_type
            ORDER BY n {direction}, tag_name LIMIT :{limit_param}""",
        tuple(f.params) + (limit,),
    ).fetchall()
    totals = db.execute(
        f"""SELECT COUNT(*) AS records, COUNT(DISTINCT tag_name) AS n
            FROM historical_alarm_observations WHERE {f.where}""",
        tuple(f.params),
    ).fetchone()
    total_records = int(totals["records"] or 0)
    distinct_tags = int(totals["n"] or 0)

    # Compute Pareto concentration stats from descending per-tag totals.
    pareto_rows = db.execute(
        f"""SELECT tag_name, COUNT(*) AS n FROM historical_alarm_observations
            WHERE {f.where} GROUP BY tag_name ORDER BY n DESC, tag_name""",
        tuple(f.params),
    ).fetchall()
    cum = 0
    tags_for_50 = 0
    tags_for_80 = 0
    top_10_sum = 0
    for idx, pr in enumerate(pareto_rows, start=1):
        cnt = int(pr["n"])
        cum += cnt
        if idx <= 10:
            top_10_sum += cnt
        if total_records > 0:
            if not tags_for_50 and cum / total_records >= 0.50:
                tags_for_50 = idx
            if not tags_for_80 and cum / total_records >= 0.80:
                tags_for_80 = idx

    running_share = 0.0
    out_tags = []
    for r in rows:
        cnt = int(r["n"])
        share = round(100.0 * cnt / total_records, 2) if total_records > 0 else 0.0
        running_share = round(running_share + share, 2)
        avg_gap_min: float | None = None
        if cnt > 1:
            span_s = (
                _as_datetime(r["last_at"]) - _as_datetime(r["first_at"])
            ).total_seconds()
            avg_gap_min = round((span_s / (cnt - 1)) / 60.0, 2)
        out_tags.append(
            {
                "tag_name": r["tag_name"],
                "alarm_group": r["alarm_group"],
                "alarm_type": r["alarm_type"],
                "count": cnt,
                "share_pct": share,
                "cum_pct": min(running_share, 100.0),
                "avg_repeat_interval_min": avg_gap_min,
                "first_at": str(r["first_at"]),
                "last_at": str(r["last_at"]),
            }
        )
    return {
        "order": order,
        "tags": out_tags,
        "groups": [
            {"alarm_group": r["alarm_group"], "count": int(r["n"])}
            for r in db.execute(
                f"""SELECT alarm_group, COUNT(*) AS n FROM historical_alarm_observations
                    WHERE {f.where} GROUP BY alarm_group ORDER BY n DESC""",
                tuple(f.params),
            ).fetchall()
        ],
        "pareto": {
            "total_records": total_records,
            "total_tags": distinct_tags,
            "tags_for_50pct": tags_for_50,
            "tags_for_80pct": tags_for_80,
            "top_10_share_pct": round(100.0 * top_10_sum / total_records, 2)
            if total_records > 0
            else 0.0,
        },
        "count": len(out_tags),
        "tag_count": distinct_tags,
    }


def tag_history(
    db: Database, f: Filter, tag_name: str, limit: int = 100
) -> dict[str, Any]:
    """Return bounded chronological observations and repeat metrics for one exact tag."""
    tag_filter = Filter(
        f.site_id,
        start=f.start,
        end=f.end,
        tag=tag_name,
        alarm_group=f.alarm_group,
        alarm_type=f.alarm_type,
        severity=f.severity,
        revision_id=f.revision_id,
        plant_area=f.plant_area,
        shift=f.shift,
        postgres=f.postgres,
    )
    rows = db.execute(
        f"""SELECT record_id, occurred_at, severity, alarm_group, alarm_type,
                   plant_area, source_sheet, source_row_id, duplicate_fingerprint
            FROM historical_alarm_observations WHERE {tag_filter.where}
            ORDER BY occurred_at, source_row_id""",
        tuple(tag_filter.params),
    ).fetchall()
    if not rows:
        return {
            "tag_name": tag_name,
            "total": 0,
            "peak_60_second_count": 0,
            "case_chattering_proxy": False,
            "peak_30_minute_count": 0,
            "median_gap_seconds": None,
            "severity_counts": {},
            "groups": [],
            "alarm_types": [],
            "items": [],
        }
    times = [_as_datetime(r["occurred_at"]) for r in rows]
    gaps = [
        (times[i] - times[i - 1]).total_seconds()
        for i in range(1, len(times))
        if times[i] >= times[i - 1]
    ]
    gaps_sorted = sorted(gaps)
    median_gap = (
        gaps_sorted[len(gaps_sorted) // 2] if gaps_sorted else None
    )
    sev_counts: dict[str, int] = {}
    for r in rows:
        k = str(int(r["severity"]))
        sev_counts[k] = sev_counts.get(k, 0) + 1
    peak_60 = peak_count(times, 60)
    peak_1800 = peak_count(times, 1800)
    recent_slice = rows[-limit:]
    return {
        "tag_name": tag_name,
        "total": len(rows),
        "first_at": str(rows[0]["occurred_at"]),
        "last_at": str(rows[-1]["occurred_at"]),
        "peak_60_second_count": peak_60,
        "case_chattering_proxy": peak_60 >= 3,
        "peak_30_minute_count": peak_1800,
        "median_gap_seconds": round(median_gap, 1) if median_gap is not None else None,
        "severity_counts": sev_counts,
        "groups": sorted({str(r["alarm_group"]) for r in rows}),
        "alarm_types": sorted({str(r["alarm_type"]) for r in rows}),
        "items": [
            {
                "record_id": r["record_id"],
                "occurred_at": str(r["occurred_at"]),
                "severity": int(r["severity"]),
                "alarm_group": str(r["alarm_group"]),
                "alarm_type": str(r["alarm_type"]),
                "plant_area": str(r["plant_area"]),
                "source_sheet": str(r["source_sheet"]),
                "source_row_id": int(r["source_row_id"]),
            }
            for r in recent_slice
        ],
    }


def floods(
    db: Database,
    f: Filter,
    window_minutes: int = 10,
    threshold: int = 10,
    limit: int = 50,
) -> dict[str, Any]:
    """Calculate case-rule floods without treating the data envelope as uptime."""
    if window_minutes <= 0 or threshold < 0:
        raise ValueError("Flood window and threshold must be non-negative.")
    window = timedelta(minutes=window_minutes)
    scan_start = None
    if f.start:
        scan_start = (_as_datetime(f.start) - window).isoformat(sep=" ")
    scan = Filter(
        f.site_id,
        start=scan_start,
        end=f.end,
        tag=f.tag,
        alarm_group=f.alarm_group,
        alarm_type=f.alarm_type,
        severity=f.severity,
        revision_id=f.revision_id,
        plant_area=f.plant_area,
        shift=f.shift,
        postgres=f.postgres,
    )
    scope_parts = []
    if f.plant_area:
        scope_parts.append(f"area={f.plant_area}")
    if f.alarm_group:
        scope_parts.append(f"group={f.alarm_group}")
    if f.alarm_type:
        scope_parts.append(f"type={f.alarm_type}")
    if f.severity is not None:
        scope_parts.append(f"severity={f.severity}")
    if f.tag:
        scope_parts.append(f"tag={f.tag}")
    if f.shift:
        scope_parts.append(f"shift={f.shift}")
    scope_label = (
        f"filtered scope ({', '.join(scope_parts)}); source has no console identities"
        if scope_parts
        else "plant-wide; source has no console identities"
    )
    rows = db.execute(
        f"""SELECT occurred_at, tag_name, severity, alarm_type, duplicate_fingerprint
            FROM historical_alarm_observations WHERE {scan.where}
            ORDER BY occurred_at, source_row_id""",
        tuple(scan.params),
    ).fetchall()
    times = [_as_datetime(row["occurred_at"]) for row in rows]
    if not times:
        return {
            "rule": {
                "window_minutes": window_minutes,
                "threshold": threshold,
                "definition": f"more than {threshold} alarm records in a closed {window_minutes}-minute window",
                "scope": scope_label,
            },
            "episodes": [],
            "episode_count": 0,
            "time_in_flood_seconds": 0,
            "monitored_time_seconds": None,
            "time_in_flood_percent": None,
            "status": "NOT_MEASURED_COVERAGE_UNKNOWN",
            "records": 0,
            "range": _range_metadata(db, f),
            "note": "No observations match the selected range; monitoring coverage remains unknown.",
        }

    start = _as_datetime(f.start) if f.start else min(times)
    end = _as_datetime(f.end) if f.end else max(times) + timedelta(microseconds=1)
    intervals = flood_episodes(
        times, window_seconds=window_minutes * 60, threshold=threshold
    )
    clipped = union_intervals(
        ((item["started_at"], item["ended_at"]) for item in intervals),
        start=start,
        end=end,
    )
    episodes: list[dict[str, Any]] = []
    lo = 0
    for episode_start, episode_end in clipped:
        source_episode = next(
            item
            for item in intervals
            if item["started_at"] <= episode_start < item["ended_at"]
        )
        lo = bisect_left(times, episode_start, lo=lo)
        hi = bisect_left(times, episode_end, lo=lo)
        contributing = rows[lo:hi]
        severity_counts: dict[str, int] = {}
        type_counts: dict[str, int] = {}
        for row in contributing:
            severity = str(int(row["severity"]))
            severity_counts[severity] = severity_counts.get(severity, 0) + 1
            atype = str(row["alarm_type"])
            type_counts[atype] = type_counts.get(atype, 0) + 1
        fingerprints = [row["duplicate_fingerprint"] for row in contributing]
        episodes.append(
            {
                "started_at": episode_start.isoformat(sep=" "),
                "ended_at": episode_end.isoformat(sep=" "),
                "duration_seconds": (episode_end - episode_start).total_seconds(),
                "ongoing": source_episode["ended_at"] > end,
                "alarm_records": len(contributing),
                "peak_rolling_alarm_count": int(source_episode["peak_count"]),
                "severity_distribution": severity_counts,
                "alarm_type_distribution": type_counts,
                "affected_tags": sorted({row["tag_name"] for row in contributing}),
                "repeated_record_count": len(fingerprints) - len(set(fingerprints)),
            }
        )
    in_flood = sum((right - left).total_seconds() for left, right in clipped)
    peak_rolling = max(
        (int(ep["peak_rolling_alarm_count"]) for ep in episodes), default=0
    )
    selected_pairs = [
        (timestamp, row["duplicate_fingerprint"])
        for timestamp, row in zip(times, rows)
        if start <= timestamp < end
    ]
    distinct_times, repeated_rows = duplicate_sensitivity(selected_pairs)
    monthly: dict[str, int] = {}
    for episode in episodes:
        key = episode["started_at"][:7]
        monthly[key] = monthly.get(key, 0) + 1
    selected_count = len(selected_pairs)
    return {
        "rule": {
            "window_minutes": window_minutes,
            "threshold": threshold,
            "definition": f"more than {threshold} alarm records in a closed {window_minutes}-minute window",
            "scope": scope_label,
        },
        "episodes": episodes[:limit],
        "episode_count": len(episodes),
        "peak_rolling_alarm_count": peak_rolling,
        "monthly": [{"month": k, "floods": v} for k, v in sorted(monthly.items())],
        "time_in_flood_seconds": in_flood,
        "monitored_time_seconds": None,
        "time_in_flood_percent": None,
        "status": "NOT_MEASURED_COVERAGE_UNKNOWN",
        "records": selected_count,
        "duplicate_sensitivity": {
            "repeated_rows": repeated_rows,
            "distinct_patterns": len(distinct_times),
        },
        "range": _range_metadata(db, f),
        "note": (
            "Unavailable — verified monitoring coverage required. Do not treat "
            "calendar span or nonempty fixed 10-minute bins as verified uptime."
        ),
    }


def chattering(
    db: Database,
    f: Filter,
    window_minutes: int = 1,
    min_repeats: int = 3,
    limit: int = 30,
) -> dict[str, Any]:
    """Keep the one-minute case proxy separate from 30-minute recurrence."""
    if window_minutes <= 0 or min_repeats < 2:
        raise ValueError("Chattering window and repeat threshold are invalid.")
    rows = db.execute(
        f"""SELECT tag_name, alarm_group, alarm_type, occurred_at,
                   duplicate_fingerprint, severity
            FROM historical_alarm_observations WHERE {f.where}
            ORDER BY tag_name, alarm_group, alarm_type, occurred_at, source_row_id""",
        tuple(f.params),
    ).fetchall()
    grouped: dict[tuple[str, str, str], list[Any]] = {}
    times_by_tag: dict[str, list[datetime]] = {}
    for row in rows:
        times_by_tag.setdefault(row["tag_name"], []).append(
            _as_datetime(row["occurred_at"])
        )
        grouped.setdefault(
            (row["tag_name"], row["alarm_group"], row["alarm_type"]), []
        ).append(row)

    case_tags = {
        tag_name
        for tag_name, timestamps in times_by_tag.items()
        if peak_count(timestamps, 60) >= 3
    }
    identities = []
    for (tag_name, alarm_group, alarm_type), observations in grouped.items():
        times = [_as_datetime(row["occurred_at"]) for row in observations]
        distinct_times, repeated = duplicate_sensitivity(
            (timestamp, row["duplicate_fingerprint"])
            for timestamp, row in zip(times, observations)
        )
        peak_60_id = peak_count(times, 60)
        peak_30_min = peak_count(times, 1800)
        gaps = [
            (times[i] - times[i - 1]).total_seconds()
            for i in range(1, len(times))
            if times[i] >= times[i - 1]
        ]
        avg_gap = round(sum(gaps) / len(gaps), 1) if gaps else None
        identities.append(
            {
                "tag_name": tag_name,
                "alarm_group": alarm_group,
                "alarm_type": alarm_type,
                "raw_record_count": len(observations),
                "distinct_pattern_count": len(distinct_times),
                "repeated_record_count": repeated,
                "peak_60_second_count": peak_count(times_by_tag[tag_name], 60),
                "peak_60_second_identity": peak_60_id,
                "case_chattering_proxy": tag_name in case_tags,
                "peak_30_minute_count": peak_30_min,
                "recurring_30_minute": peak_30_min >= min_repeats,
                "avg_repeat_gap_seconds": avg_gap,
            }
        )
    ranked = sorted(
        identities,
        key=lambda item: (
            -int(str(item["peak_60_second_count"])),
            -int(str(item["raw_record_count"])),
            str(item["tag_name"]),
            str(item["alarm_group"]),
            str(item["alarm_type"]),
        ),
    )
    target_import_id = f.revision_id
    if target_import_id is None:
        active = db.execute(
            "SELECT active_import_id FROM dataset_active WHERE site_id=:p0",
            (f.site_id,),
        ).fetchone()
        target_import_id = active["active_import_id"] if active else None
    chb = {"available": False, "reason": "No labeled workbook samples are active."}
    if target_import_id:
        labels = db.execute(
            """SELECT source_sheet, chb_label, COUNT(*) AS n
               FROM historical_chb_samples
               WHERE site_id=:p0 AND import_id=:p1
               GROUP BY source_sheet, chb_label ORDER BY source_sheet, chb_label""",
            (f.site_id, target_import_id),
        ).fetchall()
        if labels:
            chb = {
                "available": True,
                "counts": [
                    {
                        "sheet": row["source_sheet"],
                        "label": int(row["chb_label"]),
                        "count": int(row["n"]),
                    }
                    for row in labels
                ],
                "status": "RETROSPECTIVE_LABELS_NO_EVENT_TIMESTAMPS",
            }
    return {
        "rule": {
            "window_minutes": window_minutes,
            "min_repeats": min_repeats,
            "definition": "Historical event repetitions are observations, not lifecycle transitions.",
            "case_definition": "At least 3 records of one tag in a closed 60-second window.",
            "recurrence_definition": f"At least {min_repeats} observations of the same tag/group/type in a {window_minutes}-minute window.",
        },
        "tags": ranked[:limit],
        "identity_count": len(identities),
        "case_proxy_count": len(case_tags),
        "recurring_30_minute_count": sum(
            item["recurring_30_minute"] for item in identities
        ),
        "confirmed_lifecycle_chattering": {
            "available": False,
            "reason": "Historical observations have no ACTIVE/CLEARED transitions.",
        },
        "retrospective_chb": chb,
        "range": _range_metadata(db, f),
        "note": (
            "The workbook has no clear events, so this cannot prove chattering. "
            "CHB labels lack linked event timestamps and are reported separately."
        ),
    }


def markov(
    db: Database, site_id: str, revision_id: str | None = None
) -> dict[str, Any]:
    if revision_id is not None:
        latest = db.execute(
            """SELECT import_id, dataset_version, quality_report FROM dataset_revisions
               WHERE site_id=:p0 AND status='COMPLETED' AND import_id=:p1
               LIMIT 1""",
            (site_id, revision_id),
        ).fetchone()
    else:
        latest = db.execute(
            """SELECT import_id, dataset_version, quality_report FROM dataset_revisions
               WHERE site_id=:p0 AND status='COMPLETED'
                 AND import_id=(SELECT active_import_id FROM dataset_active WHERE site_id=:p0)
               ORDER BY created_at DESC LIMIT 1""",
            (site_id,),
        ).fetchone()
    if latest is None:
        return {
            "available": False,
            "reason": "Import the workbook to load the Markov matrix.",
        }
    rows = db.execute(
        """SELECT current_type, next_type, alarm_count, probability
           FROM historical_markov_matrices
           WHERE site_id=:p0 AND import_id=:p1 AND matrix_kind='PUBLISHED_ROW_ORDER'
           ORDER BY current_type, next_type""",
        (site_id, latest["import_id"]),
    ).fetchall()
    types = ["Others", "Level", "Flow", "Pressure", "Temperature"]
    counts = {current: {t: 0 for t in types} for current in types}
    probs = {current: {t: 0.0 for t in types} for current in types}
    for row in rows:
        counts[row["current_type"]][row["next_type"]] = int(row["alarm_count"])
        probs[row["current_type"]][row["next_type"]] = round(
            float(row["probability"]), 4
        )
    row_transition_counts: dict[str, int] = {}
    best: dict[str, str | None] = {}
    ties: dict[str, list[str]] = {}
    for current in types:
        total = sum(counts[current].values())
        row_transition_counts[current] = total
        if total == 0:
            best[current] = None
            ties[current] = []
            continue
        top_prob = max(probs[current].values())
        top_states = [t for t in types if probs[current][t] == top_prob]
        best[current] = top_states[0]
        ties[current] = top_states if len(top_states) > 1 else []
    training_rows = db.execute(
        """SELECT current_type, next_type, alarm_count, probability
           FROM historical_markov_matrices
           WHERE site_id=:p0 AND import_id=:p1
             AND matrix_kind='CHRONOLOGICAL_TRAINING'
           ORDER BY current_type, next_type""",
        (site_id, latest["import_id"]),
    ).fetchall()
    chronological_counts = {
        current: {next_type: 0 for next_type in types} for current in types
    }
    chronological_probabilities = {
        current: {next_type: 0.0 for next_type in types} for current in types
    }
    for row in training_rows:
        chronological_counts[row["current_type"]][row["next_type"]] = int(
            row["alarm_count"]
        )
        chronological_probabilities[row["current_type"]][row["next_type"]] = round(
            float(row["probability"]), 4
        )
    quality = json.loads(latest["quality_report"] or "{}")

    def _chronological_transitions(
        plant_area: str | None = None, max_gap_minutes: int = 120
    ) -> dict[str, Any]:
        params: list[Any] = [site_id, latest["import_id"]]
        area_sql = ""
        if plant_area:
            params.append(plant_area)
            area_sql = " AND plant_area = :p2"
        obs = db.execute(
            f"""SELECT occurred_at, alarm_type FROM historical_alarm_observations
                WHERE site_id=:p0 AND import_id=:p1{area_sql}
                ORDER BY occurred_at, source_row_id""",
            tuple(params),
        ).fetchall()
        c_mat = {cur: {nxt: 0 for nxt in types} for cur in types}
        excluded_ties = 0
        excluded_gaps = 0
        max_gap = timedelta(minutes=max_gap_minutes)
        prev_ts: datetime | None = None
        prev_type: str | None = None
        for ob in obs:
            cur_ts = _as_datetime(ob["occurred_at"])
            cur_type = str(ob["alarm_type"])
            if cur_type not in c_mat:
                prev_ts, prev_type = cur_ts, None
                continue
            if prev_ts is not None and prev_type is not None:
                if cur_ts == prev_ts:
                    excluded_ties += 1
                elif cur_ts - prev_ts > max_gap:
                    excluded_gaps += 1
                else:
                    c_mat[prev_type][cur_type] += 1
            prev_ts, prev_type = cur_ts, cur_type
        p_mat: dict[str, dict[str, float]] = {}
        row_tot: dict[str, int] = {}
        for cur in types:
            total_c = sum(c_mat[cur].values())
            row_tot[cur] = total_c
            p_mat[cur] = {
                nxt: round(c_mat[cur][nxt] / total_c, 4) if total_c > 0 else 0.0
                for nxt in types
            }
        return {
            "scope": plant_area or "Overall",
            "max_gap_minutes": max_gap_minutes,
            "counts": c_mat,
            "probabilities": p_mat,
            "row_transition_counts": row_tot,
            "excluded_equal_timestamps": excluded_ties,
            "excluded_large_gaps": excluded_gaps,
            "eligible_transitions": sum(row_tot.values()),
        }

    return {
        "available": True,
        "dataset_version": latest["dataset_version"],
        "types": types,
        "counts": counts,
        "probabilities": probs,
        "most_likely_next": best,
        "row_transition_counts": row_transition_counts,
        "ties": ties,
        "chronological_training_counts": chronological_counts,
        "chronological_training_probabilities": chronological_probabilities,
        "chronological_live": _chronological_transitions(None),
        "chronological_evaporator": _chronological_transitions("Evaporator"),
        "chronological_evaluation": quality.get(
            "chronological_markov",
            {"status": "NOT_EVALUATED", "operational_predictions_enabled": False},
        ),
        "operational_predictions_enabled": False,
        "meaning": (
            "The workbook-published matrix reflects sheet row order with wrap-around "
            "and is descriptive only. Chronological transitions exclude equal-timestamp "
            "ties, wrap-around pairs, and gaps >120 minutes. Neither is an approved "
            "operational forecast."
        ),
    }


def case_study(
    db: Database | None = None, site_id: str | None = None
) -> dict[str, Any]:
    """Recalculate the December 11 investigation from an active source revision."""
    result: dict[str, Any] = {
        "available": False,
        "date": "2020-12-11",
        "source": "Imported workbook observations",
        "timezone": "Unknown; source timestamps remain timezone-naive.",
        "reason": "No active historical dataset revision is available.",
    }
    if db is None or site_id is None:
        return result
    active = db.execute(
        "SELECT active_import_id FROM dataset_active WHERE site_id=:p0",
        (site_id,),
    ).fetchone()
    if active is None:
        return result

    start = "2020-12-11 00:00:00"
    end = "2020-12-12 00:00:00"
    revision_id = active["active_import_id"]
    pg = _postgres(db)
    day_filter = Filter(
        site_id, start=start, end=end, revision_id=revision_id, postgres=pg
    )
    day = db.execute(
        f"""SELECT COUNT(*) AS records, COUNT(DISTINCT tag_name) AS unique_tags
            FROM historical_alarm_observations WHERE {day_filter.where}""",
        tuple(day_filter.params),
    ).fetchone()
    shift_filter = Filter(
        site_id,
        start=start,
        end=end,
        revision_id=revision_id,
        shift="Shift 1",
        postgres=pg,
    )
    shift = db.execute(
        f"""SELECT COUNT(*) AS records, COUNT(DISTINCT tag_name) AS unique_tags
            FROM historical_alarm_observations WHERE {shift_filter.where}""",
        tuple(shift_filter.params),
    ).fetchone()
    hourly = timeline(db, day_filter, bucket="hour")
    exhibit = [
        {
            "hour": f"{hour:02d}:00-{hour + 1:02d}:00",
            "records": int(point["count"]),
        }
        for point in hourly["points"]
        if 6 <= int(point["bucket"]) < 14
        for hour in [int(point["bucket"])]
    ]
    narrative_count = 39
    actual_tags = int(day["unique_tags"])
    return {
        "available": True,
        "date": "2020-12-11",
        "revision_id": revision_id,
        "source": "Imported workbook observations",
        "timezone": "Unknown; source timestamps remain timezone-naive.",
        "day_records": int(day["records"]),
        "day_unique_tag_names": actual_tags,
        "first_shift_records": int(shift["records"]),
        "first_shift_unique_tag_names": int(shift["unique_tags"]),
        "hourly_06_to_14": exhibit,
        "narrative_reported_unique_alarms": narrative_count,
        "narrative_source": (
            "IIM Bangalore case narrative for 11 December 2020; claim is not a "
            "workbook-derived count."
        ),
        "narrative_discrepancy": {
            "status": "DIFFERS"
            if actual_tags != narrative_count
            else "NUMERICALLY_EQUAL_NOT_RECONCILED",
            "actual_workbook_tag_names": actual_tags,
            "narrative_reported_unique_alarms": narrative_count,
            "interpretation": "Different source definitions; equality does not establish reconciliation.",
        },
        "coverage_warning": "Absence of records does not establish monitored uptime.",
    }
