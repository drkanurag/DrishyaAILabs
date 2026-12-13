"""Query the imported SAGD historical log.

All numbers come from ``sagd_historical_alarm_records``. Aggregates run in SQL;
only the flood scan reads timestamps, because a rolling window needs row order.

The log has no clear events and no console ids. Chattering here is a
repetition proxy, and floods are plant-wide.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from backend.core.database import Database

SHIFT_BOUNDS = ((6, 14, "Shift 1"), (14, 22, "Shift 2"), (22, 6, "Shift 3"))


def _as_datetime(value: Any) -> datetime:
    """Read a timestamp that SQLite may return as text."""
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace(" ", "T", 1))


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
    ) -> None:
        self.site_id = site_id
        self.parts = ["site_id=:p0"]
        self.params: list[Any] = [site_id]
        for column, value in (
            ("occurred_at >=", start),
            ("occurred_at <=", end),
            ("tag_name=", tag),
            ("alarm_group=", alarm_group),
            ("alarm_type=", alarm_type),
        ):
            if value not in (None, ""):
                self.params.append(value)
                self.parts.append(f"{column}:p{len(self.params) - 1}")
        if severity is not None:
            self.params.append(int(severity))
            self.parts.append(f"severity=:p{len(self.params) - 1}")

    @property
    def where(self) -> str:
        return " AND ".join(self.parts)


def _postgres(bind) -> bool:
    return bind.conn.dialect.name == "postgresql"


def _bucket(expr: str, bucket: str, pg: bool) -> str:
    if bucket == "month":
        return f"to_char({expr}, 'YYYY-MM')" if pg else f"strftime('%Y-%m', {expr})"
    if bucket == "week":
        return (
            f"to_char({expr}, 'IYYY-\"W\"IW')" if pg else f"strftime('%Y-%W', {expr})"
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
            FROM sagd_historical_alarm_records WHERE {f.where}""",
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
            FROM sagd_historical_alarm_records WHERE {f.where}""",
        tuple(f.params),
    ).fetchone()
    severities = db.execute(
        f"""SELECT severity, COUNT(*) AS n FROM sagd_historical_alarm_records
            WHERE {f.where} GROUP BY severity ORDER BY severity""",
        tuple(f.params),
    ).fetchall()
    types = db.execute(
        f"""SELECT alarm_type, COUNT(*) AS n FROM sagd_historical_alarm_records
            WHERE {f.where} GROUP BY alarm_type ORDER BY n DESC""",
        tuple(f.params),
    ).fetchall()
    areas = db.execute(
        f"""SELECT plant_area, COUNT(*) AS n FROM sagd_historical_alarm_records
            WHERE {f.where} GROUP BY plant_area""",
        tuple(f.params),
    ).fetchall()
    series = db.execute(
        f"""SELECT COUNT(*) AS n FROM sagd_historical_alarm_records
            WHERE {f.where} AND is_3k_series""",
        tuple(f.params),
    ).fetchone()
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
                FROM sagd_historical_alarm_records WHERE {f.where}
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
                FROM sagd_historical_alarm_records WHERE {f.where}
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
            FROM sagd_historical_alarm_records WHERE {f.where}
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
            FROM sagd_historical_alarm_records WHERE {f.where} GROUP BY 1""",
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
            FROM sagd_historical_alarm_records WHERE {f.where}
            GROUP BY tag_name, alarm_group, alarm_type
            ORDER BY n {direction}, tag_name LIMIT :{limit_param}""",
        tuple(f.params) + (limit,),
    ).fetchall()
    distinct = db.execute(
        f"""SELECT COUNT(DISTINCT tag_name) AS n FROM sagd_historical_alarm_records
            WHERE {f.where}""",
        tuple(f.params),
    ).fetchone()
    return {
        "order": order,
        "tags": [
            {
                "tag_name": r["tag_name"],
                "alarm_group": r["alarm_group"],
                "alarm_type": r["alarm_type"],
                "count": int(r["n"]),
                "first_at": str(r["first_at"]),
                "last_at": str(r["last_at"]),
            }
            for r in rows
        ],
        "groups": [
            {"alarm_group": r["alarm_group"], "count": int(r["n"])}
            for r in db.execute(
                f"""SELECT alarm_group, COUNT(*) AS n FROM sagd_historical_alarm_records
                    WHERE {f.where} GROUP BY alarm_group ORDER BY n DESC""",
                tuple(f.params),
            ).fetchall()
        ],
        "count": len(rows),
        "tag_count": int(distinct["n"]),
    }


def floods(
    db: Database,
    f: Filter,
    window_minutes: int = 10,
    threshold: int = 10,
    limit: int = 50,
) -> dict[str, Any]:
    """More than ``threshold`` alarms in a rolling window is a flood."""
    rows = db.execute(
        f"""SELECT occurred_at FROM sagd_historical_alarm_records
            WHERE {f.where} ORDER BY occurred_at""",
        tuple(f.params),
    ).fetchall()
    times = [_as_datetime(r["occurred_at"]) for r in rows]
    window = timedelta(minutes=window_minutes)
    episodes: list[dict[str, Any]] = []
    i = 0
    while i < len(times):
        j = i
        while j < len(times) and times[j] - times[i] <= window:
            j += 1
        if j - i > threshold:
            start, end = times[i], times[j - 1]
            count = j - i
            k = j
            # Extend the episode while the rolling window stays above threshold.
            while k < len(times) and times[k] - times[k - threshold] <= window:
                k += 1
            end = times[k - 1]
            count = k - i
            minutes = max((end - start).total_seconds() / 60, 1)
            episodes.append(
                {
                    "started_at": str(start),
                    "ended_at": str(end),
                    "alarms": count,
                    "peak_per_10_min": round(count / minutes * 10, 1),
                    "minutes": round(minutes, 1),
                }
            )
            i = k
        else:
            i += 1
    in_flood = sum(
        (
            datetime.fromisoformat(e["ended_at"])
            - datetime.fromisoformat(e["started_at"])
        ).total_seconds()
        for e in episodes
    )
    span = (times[-1] - times[0]).total_seconds() if len(times) > 1 else 0
    monthly: dict[str, int] = {}
    for episode in episodes:
        key = episode["started_at"][:7]
        monthly[key] = monthly.get(key, 0) + 1
    return {
        "rule": {
            "window_minutes": window_minutes,
            "threshold": threshold,
            "definition": f"more than {threshold} alarms in {window_minutes} minutes",
            "scope": "plant-wide; the workbook has no console ids",
        },
        "episodes": episodes[:limit],
        "episode_count": len(episodes),
        "monthly": [{"month": k, "floods": v} for k, v in sorted(monthly.items())],
        "time_in_flood_percent": round(100 * in_flood / span, 2) if span else 0.0,
        "records": len(times),
        "range": _range_metadata(db, f),
        "note": "The case recommends keeping flood time under 1% of total time.",
    }


def chattering(
    db: Database,
    f: Filter,
    window_minutes: int = 1,
    min_repeats: int = 3,
    limit: int = 30,
) -> dict[str, Any]:
    """Count repeated occurrences per minute as a repetition proxy."""
    pg = _postgres(db)
    minute = (
        "to_char(date_trunc('minute', occurred_at), 'YYYY-MM-DD HH24:MI')"
        if pg
        else "strftime('%Y-%m-%d %H:%M', occurred_at)"
    )
    repeat_param = f"p{len(f.params)}"
    rows = db.execute(
        f"""SELECT tag_name, {minute} AS minute_key, COUNT(*) AS n
            FROM sagd_historical_alarm_records WHERE {f.where}
            GROUP BY tag_name, minute_key HAVING COUNT(*) >= :{repeat_param}
            ORDER BY n DESC LIMIT 500""",
        tuple(f.params) + (min_repeats,),
    ).fetchall()
    per_tag: dict[str, dict[str, Any]] = {}
    for row in rows:
        entry = per_tag.setdefault(
            row["tag_name"],
            {
                "tag_name": row["tag_name"],
                "repeated_minutes": 0,
                "occurrences": 0,
                "peak_per_minute": 0,
            },
        )
        entry["repeated_minutes"] += 1
        entry["occurrences"] += int(row["n"])
        entry["peak_per_minute"] = max(entry["peak_per_minute"], int(row["n"]))
    ranked = sorted(per_tag.values(), key=lambda e: e["occurrences"], reverse=True)[
        :limit
    ]
    return {
        "rule": {
            "window_minutes": window_minutes,
            "min_repeats": min_repeats,
            "definition": "occurrence timestamps only; a repetition proxy, not verified state transitions",
        },
        "tags": ranked,
        "tag_count": len(per_tag),
        "range": _range_metadata(db, f),
        "note": (
            "The workbook has no clear events, so this cannot prove chattering. "
            "The labelled CHB column in the training and test sheets is the case-study "
            "chattering classification."
        ),
    }


def markov(db: Database, site_id: str) -> dict[str, Any]:
    latest = db.execute(
        """SELECT import_id, dataset_version FROM sagd_imports
           WHERE site_id=:p0 AND status='COMPLETED'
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
           FROM sagd_markov_transitions WHERE import_id=:p0
           ORDER BY current_type, next_type""",
        (latest["import_id"],),
    ).fetchall()
    types = ["Others", "Level", "Flow", "Pressure", "Temperature"]
    counts = {current: {t: 0 for t in types} for current in types}
    probs = {current: {t: 0.0 for t in types} for current in types}
    for row in rows:
        counts[row["current_type"]][row["next_type"]] = int(row["alarm_count"])
        probs[row["current_type"]][row["next_type"]] = round(
            float(row["probability"]), 4
        )
    best = {current: max(types, key=lambda t: probs[current][t]) for current in types}
    return {
        "available": True,
        "dataset_version": latest["dataset_version"],
        "types": types,
        "counts": counts,
        "probabilities": probs,
        "most_likely_next": best,
        "meaning": "P(next alarm type | current alarm type). It does not predict the next tag.",
    }


CASE_STUDY = {
    "date": "2020-12-11",
    "exhibit_1": [
        {"hour": "06:00-07:00", "alarms": 1},
        {"hour": "07:00-08:00", "alarms": 3},
        {"hour": "08:00-09:00", "alarms": 6},
        {"hour": "09:00-10:00", "alarms": 1},
        {"hour": "10:00-11:00", "alarms": 1},
        {"hour": "11:00-12:00", "alarms": 56},
        {"hour": "12:00-13:00", "alarms": 190},
        {"hour": "13:00-14:00", "alarms": 110},
    ],
    "first_shift_alarms": 368,
    "first_shift_unique_tags": 15,
    "day_alarms": 772,
    "day_unique_tags": 39,
    "shifts": [
        {"shift": "Shift 1", "hours": "06:00-14:00"},
        {"shift": "Shift 2", "hours": "14:00-22:00"},
        {"shift": "Shift 3", "hours": "22:00-06:00"},
    ],
    "operators_per_shift": "approximately three to four",
    "source": "Documented IIM Bangalore case observation. It is not a new import.",
}


def case_study() -> dict[str, Any]:
    return CASE_STUDY
