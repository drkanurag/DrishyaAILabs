"""Alarm performance KPI definitions and calculations.

Every metric carries its definition, data source, observation period, denominator,
data completeness and site target placeholder. No universal target is applied.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable


@dataclass
class MetricDefinition:
    name: str
    definition: str
    data_source: str
    denominator: str
    unit: str
    site_target: str = "Site-specific, to be set by the plant"


METRICS: list[MetricDefinition] = [
    MetricDefinition(
        "average_alarm_rate",
        "Alarm activations per hour in the period",
        "alarm_events",
        "hours in period",
        "alarms/hour",
    ),
    MetricDefinition(
        "peak_alarm_rate",
        "Maximum activations in any rolling 10-minute window",
        "alarm_events",
        "10-minute windows",
        "alarms/10min",
    ),
    MetricDefinition(
        "flood_count", "Number of flood windows", "alarm_events", "period", "count"
    ),
    MetricDefinition(
        "flood_duration_minutes",
        "Total minutes spent in flood",
        "alarm_events",
        "period",
        "minutes",
    ),
    MetricDefinition(
        "chattering_tag_count",
        "Tags with repeated activations",
        "alarm_events",
        "distinct tags",
        "count",
    ),
    MetricDefinition(
        "standing_alarm_count",
        "Alarms active at period end",
        "alarm_instances",
        "period end",
        "count",
    ),
    MetricDefinition(
        "acknowledgement_time_seconds",
        "Mean seconds from activation to acknowledgement",
        "alarm_instances",
        "acknowledged activations",
        "seconds",
    ),
    MetricDefinition(
        "incident_count",
        "Incidents created in the period",
        "incidents",
        "period",
        "count",
    ),
    MetricDefinition(
        "resolution_time_hours",
        "Mean hours from incident creation to closure",
        "incidents",
        "closed incidents",
        "hours",
    ),
    MetricDefinition(
        "shelved_alarm_count",
        "Shelvings active in the period",
        "alarm_shelvings",
        "period",
        "count",
    ),
]


def data_completeness(records: Iterable[Any], required_fields: list[str]) -> float:
    rows = list(records)
    if not rows:
        return 0.0
    complete = 0
    for row in rows:
        item = row if isinstance(row, dict) else getattr(row, "__dict__", {})
        if all(item.get(field) not in (None, "") for field in required_fields):
            complete += 1
    return round(complete / len(rows), 4)


def average_alarm_rate(event_count: int, hours: float) -> float:
    if hours <= 0:
        raise ValueError("hours must be positive")
    return round(event_count / hours, 4)


def peak_alarm_rate(window_counts: list[int]) -> int:
    return max(window_counts) if window_counts else 0


def rolling_alarm_peak(timestamps: Iterable[datetime | str]) -> int:
    times = []
    for timestamp in timestamps:
        dt = (
            datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            if isinstance(timestamp, str)
            else timestamp
        )
        times.append(dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt)
    times.sort()
    start = peak = 0
    window = timedelta(minutes=10)
    for end, timestamp in enumerate(times):
        while timestamp - times[start] >= window:
            start += 1
        peak = max(peak, end - start + 1)
    return peak


def acknowledgement_time_seconds(
    pairs: list[tuple[datetime, datetime]],
) -> float | None:
    if not pairs:
        return None
    deltas = [(b - a).total_seconds() for a, b in pairs if b >= a]
    if not deltas:
        return None
    return round(sum(deltas) / len(deltas), 2)


def metric_catalogue() -> list[dict[str, Any]]:
    return [
        {
            "name": m.name,
            "definition": m.definition,
            "data_source": m.data_source,
            "denominator": m.denominator,
            "unit": m.unit,
            "site_target": m.site_target,
        }
        for m in METRICS
    ]
