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
    return ordered(group)[0]


def asset_links_for(
    group: list[AlarmEvent], relationships: dict[str, set[str]]
) -> list[dict[str, Any]]:
    """Return asset relationships that connect two alarms in the group."""
    links = []
    tags_by_asset = {e.asset_id: e.tag_name for e in group if e.asset_id}
    assets = [a for a in tags_by_asset if a]
    for i, left in enumerate(assets):
        for right in assets[i + 1 :]:
            if right in relationships.get(left, set()):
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
    result = [
        {
            "hypothesis": "The first observed alarm may be related to the later alarms.",
            "supporting_evidence": [
                f"First observed: {first.tag_name} at {first.occurred_at.isoformat()}",
                f"{len(group) - 1} alarm(s) followed within the selected window",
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
    for index, event in enumerate(ordered_events):
        lag = (event.occurred_at - first_time).total_seconds() if first_time else 0
        rows.append(
            {
                "position": index + 1,
                "event_id": event.event_id,
                "tag_name": event.tag_name,
                "asset_id": event.asset_id,
                "process_unit": event.process_unit,
                "occurred_at": event.occurred_at.isoformat(),
                "lag_seconds": lag,
                "is_first_observed": index == 0,
                "priority": event.priority,
                "message": event.message,
            }
        )
    return rows
