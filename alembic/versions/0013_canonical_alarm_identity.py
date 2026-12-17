"""Rekey alarm identities and repair memberships without deleting history."""

import hashlib
import json
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa

from alembic import op

revision = "0013_canonical_alarm_identity"
down_revision = "0012_drishya_fix_merge"
branch_labels = None
depends_on = None
_FIELDS = ("site_id", "asset_id", "console_id", "tag_name", "alarm_type")


def _identity(event):
    payload = json.dumps(
        [event[k] for k in _FIELDS], ensure_ascii=False, separators=(",", ":")
    )
    return "v2:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _time(value):
    result = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    return result.replace(tzinfo=UTC) if result.tzinfo is None else result


def _replay_order(events):
    """Keep stream order and interleave history only at an unambiguous receipt cut."""
    streamed = sorted(
        (e for e in events if e.get("seq") is not None), key=lambda e: e["seq"]
    )
    historic = [e for e in events if e.get("seq") is None]
    transitions_at = defaultdict(set)
    for event in historic:
        if event["state"] in ("ACTIVE", "CLEARED"):
            occurred = _time(event["occurred_at"])
            received = _time(event["received_at"])
            transitions = transitions_at[(received, occurred)]
            transitions.add(event["state"])
            if len(transitions) > 1:
                raise RuntimeError(
                    "Ambiguous historical alarm transitions: ACTIVE and CLEARED "
                    "share receipt and occurrence timestamps. No changes will be committed. "
                    "Review original events on a restored backup."
                )
    if not streamed:
        # The SELECT provides the historical occurrence/receipt order.
        return historic
    if not historic:
        return streamed

    stamps = [_time(e["received_at"]) for e in streamed]
    prefix_max = []
    for stamp in stamps:
        prefix_max.append(max(stamp, prefix_max[-1]) if prefix_max else stamp)
    suffix_min = []
    for stamp in reversed(stamps):
        suffix_min.append(min(stamp, suffix_min[-1]) if suffix_min else stamp)
    suffix_min.reverse()

    gaps = defaultdict(list)
    for event in sorted(
        historic,
        key=lambda e: (_time(e["received_at"]), _time(e["occurred_at"]), e["event_id"]),
    ):
        stamp = _time(event["received_at"])
        # Every preceding stream receipt must be strictly earlier and every
        # following receipt strictly later. A tie, or a timestamp between
        # inverted stream receipts, cannot establish that cut.
        strictly_before = bisect_left(prefix_max, stamp)
        strictly_after = bisect_right(suffix_min, stamp)
        if strictly_before != strictly_after:
            raise RuntimeError(
                "Ambiguous mixed alarm event ordering: historical receipt time "
                "cannot be placed in stream order. No changes will be committed. "
                "Rehearse on a restored backup and review the original event receipts."
            )
        gaps[strictly_before].append(event)
    ordered = []
    for position, event in enumerate(streamed):
        ordered.extend(gaps[position])
        ordered.append(event)
    ordered.extend(gaps[len(streamed)])
    return ordered


def _plan(events, instances, links):
    by_event = {e["event_id"]: e for e in events}
    ids = {r["instance_id"]: r for r in instances}
    by_activation = {r["activation_event_id"]: r for r in instances}
    event_ids = {eid: _identity(e) for eid, e in by_event.items()}
    changes, fresh, repaired = [], [], {}
    groups = defaultdict(set)
    for eid, event in by_event.items():
        old = "|".join(
            event[k] if k in ("site_id", "tag_name") else event[k] or "-"
            for k in _FIELDS
        )
        groups[old].add(event_ids[eid])
    split = set().union(*(group for group in groups.values() if len(group) > 1))
    for row in instances:
        a = by_event.get(row["activation_event_id"])
        if not a or a["state"] != "ACTIVE" or a["site_id"] != row["site_id"]:
            raise RuntimeError(
                "Cannot rekey an instance without its original activation"
            )
        if row["canonical_alarm_id"] != event_ids[a["event_id"]]:
            changes.append(
                {"instance_id": row["instance_id"], "key": event_ids[a["event_id"]]}
            )
        c = row["clearance_event_id"]
        if c is not None and event_ids.get(c) != event_ids[a["event_id"]]:
            if c not in by_event:
                raise RuntimeError("Cannot repair a missing original clearance")
            split.update((event_ids[a["event_id"]], event_ids[c]))
        elif c is not None:
            repaired[c] = row["instance_id"]
    for eid, iid in links.items():
        if eid not in by_event or iid not in ids:
            raise RuntimeError("Cannot repair an orphaned alarm event membership")
        anchor = ids[iid]["activation_event_id"]
        if event_ids[eid] != event_ids[anchor]:
            split.update((event_ids[eid], event_ids[anchor]))
    open_rows = {}
    replayed = {}
    affected = defaultdict(list)
    for event in events:
        eid = event["event_id"]
        key = event_ids[eid]
        if key in split:
            affected[key].append(event)
        elif eid in by_activation:
            repaired[eid] = by_activation[eid]["instance_id"]

    for e in (event for group in affected.values() for event in _replay_order(group)):
        eid = e["event_id"]
        key = event_ids[eid]
        cur = open_rows.get(key)
        if e["state"] == "ACTIVE" and cur is None:
            old = by_activation.get(eid)
            iid = (
                old["instance_id"]
                if old
                else str(uuid5(NAMESPACE_URL, "drishya:v2:" + eid))
            )
            cur = {
                **{k: e[k] for k in _FIELDS},
                "key": key,
                "instance_id": iid,
                "activation_event_id": eid,
                "activated_at": e["occurred_at"],
                "clearance_event_id": None,
                "cleared_at": None,
                "acknowledged_at": old["acknowledged_at"] if old else None,
                "acknowledged_by": old["acknowledged_by"] if old else None,
            }
            open_rows[key] = cur
            replayed[eid] = cur
        if cur is None:
            repaired[eid] = None
            continue
        if e["state"] == "CLEARED" and _time(e["occurred_at"]) < _time(
            cur["activated_at"]
        ):
            # Keep the observed event but do not attach a pre-activation transition.
            repaired[eid] = None
            continue
        repaired[eid] = cur["instance_id"]
        if e["state"] == "CLEARED":
            cur["clearance_event_id"] = eid
            cur["cleared_at"] = e["occurred_at"]
            del open_rows[key]
        if e["acknowledged_at"] and not cur["acknowledged_at"]:
            cur["acknowledged_at"] = e["acknowledged_at"]
            cur["acknowledged_by"] = e["acknowledged_by"]
    orphan_count = sum(
        event_ids[eid] in split and eid not in replayed for eid in by_activation
    )
    if orphan_count:
        raise RuntimeError(
            f"Canonical alarm replay would orphan {orphan_count} existing instance ID(s). "
            "No changes will be committed. Rehearse on a restored backup and "
            "review the original activation, clearance and acknowledgement history "
            "before resolving the ambiguous legacy instances."
        )
    if any(
        r["acknowledged_at"]
        and (
            _time(r["acknowledged_at"]) < _time(r["activated_at"])
            or (
                r["cleared_at"] and _time(r["acknowledged_at"]) > _time(r["cleared_at"])
            )
        )
        for r in replayed.values()
    ):
        raise RuntimeError("Canonical alarm replay would invalidate an acknowledgement")
    updates = []
    for eid, row in replayed.items():
        (updates if eid in by_activation else fresh).append(row)
    return changes, updates, fresh, repaired


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # Run as the migration owner, not the restricted application login.
        # Refuse rather than silently see a partial site projection under RLS.
        bind.execute(sa.text("SET LOCAL row_security = off"))
        bind.execute(
            sa.text(
                "LOCK TABLE alarm_events, event_stream, alarm_instances, alarm_instance_events IN SHARE ROW EXCLUSIVE MODE"
            )
        )
    for (site,) in bind.execute(
        sa.text("SELECT site_id FROM sites ORDER BY site_id")
    ).all():
        args = {"site": site}
        events = (
            bind.execute(
                sa.text(
                    """SELECT e.event_id, e.site_id, e.asset_id, e.console_id, e.tag_name, e.alarm_type,
                      e.state, e.occurred_at, e.received_at, e.acknowledged_at,
                      e.acknowledged_by, s.seq
               FROM alarm_events e
               LEFT JOIN (SELECT event_id, MIN(seq) AS seq FROM event_stream
                          WHERE site_id=:site GROUP BY event_id) s ON s.event_id=e.event_id
               WHERE e.site_id=:site
               ORDER BY CASE WHEN s.seq IS NULL THEN 0 ELSE 1 END, s.seq,
                        e.occurred_at, e.received_at, e.event_id"""
                ),
                args,
            )
            .mappings()
            .all()
        )
        instances = (
            bind.execute(
                sa.text("SELECT * FROM alarm_instances WHERE site_id=:site"), args
            )
            .mappings()
            .all()
        )
        links = dict(
            bind.execute(
                sa.text(
                    "SELECT event_id, instance_id FROM alarm_instance_events WHERE site_id=:site"
                ),
                args,
            ).all()
        )
        changes, updates, fresh, repaired = _plan(events, instances, links)
        updated = {r["instance_id"] for r in updates}
        for patch in changes:
            if patch["instance_id"] not in updated:
                bind.execute(
                    sa.text(
                        """UPDATE alarm_instances SET canonical_alarm_id=:key
                       WHERE site_id=:site AND instance_id=:instance_id"""
                    ),
                    {**args, **patch},
                )
        for row in updates:
            bind.execute(
                sa.text(
                    """UPDATE alarm_instances SET canonical_alarm_id=:key,
                   clearance_event_id=:clearance_event_id, cleared_at=:cleared_at,
                   acknowledged_at=:acknowledged_at, acknowledged_by=:acknowledged_by
                   WHERE site_id=:site_id AND instance_id=:instance_id"""
                ),
                row,
            )
        for row in fresh:
            bind.execute(
                sa.text(
                    """INSERT INTO alarm_instances
                    (instance_id, canonical_alarm_id, site_id, asset_id, console_id,
                     tag_name, alarm_type, activation_event_id, activated_at,
                     clearance_event_id, cleared_at, acknowledged_at, acknowledged_by)
                    VALUES (:instance_id,:key,:site_id,:asset_id,:console_id,:tag_name,
                     :alarm_type,:activation_event_id,:activated_at,:clearance_event_id,
                     :cleared_at,:acknowledged_at,:acknowledged_by)"""
                ),
                row,
            )
        for event_id, instance_id in repaired.items():
            if instance_id == links.get(event_id):
                continue
            membership = {**args, "event": event_id, "instance": instance_id}
            if instance_id is None:
                bind.execute(
                    sa.text(
                        "DELETE FROM alarm_instance_events WHERE site_id=:site AND event_id=:event"
                    ),
                    membership,
                )
            else:
                bind.execute(
                    sa.text(
                        """INSERT INTO alarm_instance_events (site_id,event_id,instance_id)
                       VALUES (:site,:event,:instance)
                       ON CONFLICT (site_id,event_id) DO UPDATE SET instance_id=excluded.instance_id"""
                    ),
                    membership,
                )


def downgrade():
    raise RuntimeError(
        "The legacy key can collapse distinct open instances. Restore a verified pre-upgrade backup."
    )
