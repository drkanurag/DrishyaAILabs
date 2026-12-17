"""First-out alarm correlation helpers.

Pure functions that take events in and return grouped evidence. They never
claim causation from timestamps alone: every group carries the first observed
event, the events that followed, the time span, asset links and the available
process-unit relationships. Hypotheses are offered with confidence limits and
alternative explanations.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Iterable


@dataclass
class AlarmEvent:
    event_id: str
    tag_name: str
    asset_id: str | None
    process_unit: str | None
    occurred_at: datetime
    priority: str | None = None
    message: str | None = None
    provenance: str = "SIMULATION"


def ordered(events: Iterable[AlarmEvent]) -> list[AlarmEvent]:
    """Sort by event time, then by event id for a stable tie-break."""
    return sorted(events, key=lambda e: (e.occurred_at, e.event_id))


def group_by_window(
    events: Iterable[AlarmEvent], window_minutes: int = 10
) -> list[list[AlarmEvent]]:
    """Group events that are within ``window_minutes`` of the first event in the group."""
    ordered_events = ordered(events)
    groups: list[list[AlarmEvent]] = []
    current: list[AlarmEvent] = []
    anchor: datetime | None = None
    for event in ordered_events:
        if anchor is None or event.occurred_at - anchor > timedelta(
            minutes=window_minutes
        ):
            if current:
                groups.append(current)
            current = [event]
            anchor = event.occurred_at
        else:
            current.append(event)
    if current:
        groups.append(current)
    return groups


def first_out(group: list[AlarmEvent]) -> AlarmEvent | None:
    if not group:
        return None
    events = ordered(group)
    if len(events) > 1 and events[0].occurred_at == events[1].occurred_at:
        return None
    return events[0]


def asset_links_for(
    group: list[AlarmEvent], relationships: dict[str, set[str]]
) -> list[dict[str, Any]]:
    """Return asset relationships that connect two alarms in the group."""
    links = []
    tags_by_asset = {e.asset_id: e.tag_name for e in group if e.asset_id}
    assets = [a for a in tags_by_asset if a]
    for i, left in enumerate(assets):
        for right in assets[i + 1 :]:
            if right in relationships.get(left, set()) or left in relationships.get(
                right, set()
            ):
                links.append(
                    {
                        "source_asset": left,
                        "target_asset": right,
                        "source_tag": tags_by_asset[left],
                        "target_tag": tags_by_asset[right],
                    }
                )
    return links


def fingerprint(group: list[AlarmEvent]) -> str:
    """A stable key for a repeated pattern: sorted tag names plus time span."""
    tags = sorted({e.tag_name for e in group})
    if not group:
        return ""
    span = (
        ordered(group)[-1].occurred_at - ordered(group)[0].occurred_at
    ).total_seconds()
    return "|".join(tags) + f"|{int(span)}"


def repeated_patterns(
    groups: list[list[AlarmEvent]], min_occurrences: int = 2
) -> list[dict[str, Any]]:
    counts: dict[str, int] = defaultdict(int)
    for group in groups:
        counts[fingerprint(group)] += 1
    return [
        {"fingerprint": key, "occurrences": count}
        for key, count in counts.items()
        if count >= min_occurrences
    ]


def hypotheses_for(
    group: list[AlarmEvent], relationships: dict[str, set[str]]
) -> list[dict[str, Any]]:
    """Offer evidence-based hypotheses with limits and alternatives. No causation is claimed."""
    if not group:
        return []
    first = first_out(group)
    links = asset_links_for(group, relationships)
    earliest = min(e.occurred_at for e in group)
    result = [
        {
            "hypothesis": "The first observed alarm may be related to the later alarms.",
            "supporting_evidence": [
                (
                    f"First observed: {first.tag_name} at {first.occurred_at.isoformat()}"
                    if first
                    else "Multiple alarms share the earliest source timestamp"
                ),
                f"{sum(e.occurred_at > earliest for e in group)} alarm(s) followed within the selected window",
            ],
            "confidence": "LOW",
            "confidence_limits": "Timing alone does not prove causation.",
            "alternatives": [
                "A common upstream disturbance caused several independent alarms.",
                "The alarms are unrelated and occurred close together by chance.",
            ],
        }
    ]
    if links:
        result.append(
            {
                "hypothesis": "Equipment relationships connect some of the alarms.",
                "supporting_evidence": [
                    f"{link['source_asset']} -> {link['target_asset']} ({link['source_tag']} / {link['target_tag']})"
                    for link in links
                ],
                "confidence": "MEDIUM",
                "confidence_limits": "Relationships are based on configured asset metadata, not on measured process data.",
                "alternatives": [
                    "The relationship exists but was not active during this event.",
                ],
            }
        )
    if len(group) >= 5:
        result.append(
            {
                "hypothesis": "The number of alarms suggests a flood condition.",
                "supporting_evidence": [f"{len(group)} alarms in one window"],
                "confidence": "LOW",
                "confidence_limits": "Flood thresholds are site-specific and not applied here.",
                "alternatives": ["Normal multi-alarm response to a single upset."],
            }
        )
    return result


def sequence_view(group: list[AlarmEvent]) -> list[dict[str, Any]]:
    ordered_events = ordered(group)
    first_time = ordered_events[0].occurred_at if ordered_events else None
    rows = []
    position = 0
    previous = None
    for event in ordered_events:
        if event.occurred_at != previous:
            position += 1
            previous = event.occurred_at
        lag = (event.occurred_at - first_time).total_seconds() if first_time else 0
        rows.append(
            {
                "position": position,
                "event_id": event.event_id,
                "tag_name": event.tag_name,
                "asset_id": event.asset_id,
                "process_unit": event.process_unit,
                "occurred_at": event.occurred_at.isoformat(),
                "lag_seconds": lag,
                "is_first_observed": lag == 0,
                "priority": event.priority,
                "message": event.message,
            }
        )
    return rows


def verified_timestamp(value):
    """Reject missing or ambiguous source timestamps, rather than using receipt time."""
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Evidence requires a timezone-aware source timestamp")
    return value


def load_evidence(conn, site_id, event_ids):
    if (
        not site_id
        or not event_ids
        or len(event_ids) > 250
        or len(set(event_ids)) != len(event_ids)
    ):
        raise ValueError("Provide 1–250 distinct event IDs")
    params = ", ".join(f":p{i}" for i in range(1, len(event_ids) + 1))
    rows = conn.execute(
        f"""SELECT e.event_id, e.tag_name, a.asset_id, u.name AS process_unit,
                   e.occurred_at, e.priority, e.message, e.provenance
            FROM alarm_events e
            LEFT JOIN assets a ON a.asset_id=e.asset_id AND a.site_id=e.site_id
            LEFT JOIN process_units u ON u.unit_id=a.unit_id AND u.site_id=e.site_id
            WHERE e.site_id=:p0 AND e.event_id IN ({params})""",
        (site_id, *event_ids),
    ).fetchall()
    if len(rows) != len(event_ids):
        raise LookupError("One or more events were not found for this site")
    events = []
    for row in rows:
        events.append(
            AlarmEvent(
                event_id=row["event_id"],
                tag_name=row["tag_name"],
                asset_id=row["asset_id"],
                process_unit=row["process_unit"],
                occurred_at=verified_timestamp(row["occurred_at"]),
                priority=row["priority"],
                message=row["message"],
                provenance=row["provenance"],
            )
        )
    assets = sorted({event.asset_id for event in events if event.asset_id})
    links = []
    if assets:
        slots = ", ".join(f":p{i}" for i in range(1, len(assets) + 1))
        links = conn.execute(
            f"""SELECT relationship_id, source_asset_id, target_asset_id,
                       relationship_type, direction, provenance
                FROM asset_relationships
                WHERE site_id=:p0 AND source_asset_id IN ({slots})
                    AND target_asset_id IN ({slots})
                ORDER BY relationship_id""",
            (site_id, *assets),
        ).fetchall()
    return events, [dict(link) for link in links]


def evidence_groups(events, relationships, window_minutes):
    partitions = defaultdict(list)
    for event in events:
        partitions[event.provenance].append(event)
    groups = [
        group
        for partition in partitions.values()
        for group in group_by_window(partition, window_minutes)
    ]
    groups.sort(key=lambda group: (group[0].occurred_at, group[0].event_id))
    out = []
    for group in groups:
        first = first_out(group)
        assets = {event.asset_id for event in group if event.asset_id}
        links = [
            r
            for r in relationships
            if r["source_asset_id"] in assets
            and r["target_asset_id"] in assets
            and (
                r["provenance"] == "AUTHORIZED_REGISTRY"
                or r["provenance"] == group[0].provenance
                or (
                    r["provenance"] == "DEMO_FIXTURE"
                    and group[0].provenance == "SIMULATION"
                )
            )
        ]
        adjacency = defaultdict(set)
        for link in links:
            adjacency[link["source_asset_id"]].add(link["target_asset_id"])
        out.append(
            {
                "first_out": vars(first) if first else None,
                "sequence": sequence_view(group),
                "hypotheses": hypotheses_for(group, adjacency),
                "asset_links": links,
                "fingerprint": fingerprint(group),
                "provenance": group[0].provenance,
            }
        )
    return {
        "window_minutes": window_minutes,
        "group_count": len(out),
        "groups": out,
        "repeated_patterns": [
            {**pattern, "provenance": source}
            for source in partitions
            for pattern in repeated_patterns(
                [g for g in groups if g[0].provenance == source]
            )
        ],
    }
