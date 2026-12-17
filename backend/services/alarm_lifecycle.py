"""Canonical alarm identity and activation-instance lifecycle.

DR-007: one canonical alarm identity (site, asset, console, tag, type) can have
many activation instances. An activation starts on ACTIVE, ends on CLEARED and
stays separate from the alarm events so history is never overwritten.

DR-008: acknowledgement applies to one uncleared activation instance only. It is
never treated as clearance and never opens a new activation.

V5.2 corrective work:
- every event is linked to the activation it belongs to (alarm_instance_events),
  so an old repeated ACTIVE event can never resolve to a newer activation;
- an ACTIVE insert is atomic and relies on a partial unique index that allows
  only one open activation per canonical alarm;
- a clearance that happened before the open activation started is rejected.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

SEPARATOR = "|"


def as_utc(value) -> datetime:
    """Parse a stored or incoming timestamp as a timezone-aware UTC datetime."""
    parsed = (
        value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    )
    if parsed.tzinfo is None:
        raise ValueError(f"Timestamp without timezone: {value!r}")
    return parsed.astimezone(timezone.utc)


def canonical_alarm_id(
    site_id: str,
    asset_id: str | None,
    console_id: str | None,
    tag_name: str,
    alarm_type: str | None,
) -> str:
    """Stable identity for an alarm on a site, including asset scope.

    A tag name reused on another asset or console is a different canonical
    alarm.
    """
    parts = (
        site_id,
        asset_id or "-",
        console_id or "-",
        tag_name,
        alarm_type or "-",
    )
    if any(SEPARATOR in str(part) for part in parts):
        raise ValueError("Canonical identity fields must not contain '|'")
    return SEPARATOR.join(str(part) for part in parts)


def _event_identity(event: Any) -> str:
    return canonical_alarm_id(
        event["site_id"],
        event["asset_id"],
        event["console_id"],
        event["tag_name"],
        event["alarm_type"],
    )


_PRIORITY_RANK = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}


def _norm_priority(value: str | None) -> str:
    upper = str(value or "MEDIUM").strip().upper()
    return upper if upper in _PRIORITY_RANK else "MEDIUM"


def _higher_priority(current: str | None, incoming: str | None) -> str:
    cur = _norm_priority(current)
    inc = _norm_priority(incoming)
    return inc if _PRIORITY_RANK[inc] > _PRIORITY_RANK[cur] else cur


def _open_instance(db, site_id: str, identity: str):
    return db.execute(
        """SELECT instance_id, canonical_alarm_id, activation_event_id,
                  activated_at, cleared_at, acknowledged_at, effective_priority
           FROM alarm_instances
           WHERE site_id=:p0 AND canonical_alarm_id=:p1 AND cleared_at IS NULL
           ORDER BY activated_at DESC, instance_id DESC LIMIT 1""",
        (site_id, identity),
    ).fetchone()


def record_membership(db, site_id: str, event_id: str, instance_id: str) -> None:
    """Link an event to its activation instance. The first link wins."""
    db.execute(
        """INSERT INTO alarm_instance_events (site_id, event_id, instance_id)
           VALUES (:p0, :p1, :p2)
           ON CONFLICT (site_id, event_id) DO NOTHING""",
        (site_id, event_id, instance_id),
    )


def _closed_instance_containing(db, site_id: str, identity: str, occurred_at: str):
    return db.execute(
        """SELECT instance_id, canonical_alarm_id, activation_event_id,
                  activated_at, cleared_at, acknowledged_at
           FROM alarm_instances
           WHERE site_id=:p0 AND canonical_alarm_id=:p1 AND cleared_at IS NOT NULL
             AND activated_at <= :p2 AND cleared_at >= :p2
           ORDER BY activated_at DESC, instance_id DESC LIMIT 1""",
        (site_id, identity, occurred_at),
    ).fetchone()


def _latest_closed_instance(db, site_id: str, identity: str):
    return db.execute(
        """SELECT instance_id, canonical_alarm_id, activation_event_id,
                  activated_at, cleared_at, acknowledged_at
           FROM alarm_instances
           WHERE site_id=:p0 AND canonical_alarm_id=:p1 AND cleared_at IS NOT NULL
           ORDER BY cleared_at DESC, instance_id DESC LIMIT 1""",
        (site_id, identity),
    ).fetchone()


def _has_raw_clearance_between(
    db, record: dict[str, Any], start_ts: Any, end_ts: Any
) -> bool:
    """Return True if any raw CLEARED event exists in (start_ts, end_ts] for the full alarm identity."""
    is_pg = db.conn.dialect.name == "postgresql"
    time_filter = (
        "occurred_at::timestamptz > :p5 AND occurred_at::timestamptz <= :p6"
        if is_pg
        else "occurred_at > :p5 AND occurred_at <= :p6"
    )
    start_val = as_utc(start_ts) if is_pg else as_utc(start_ts).isoformat()
    end_val = as_utc(end_ts) if is_pg else as_utc(end_ts).isoformat()
    row = db.execute(
        f"""SELECT 1 FROM alarm_events
           WHERE site_id = :p0
             AND tag_name = :p1
             AND COALESCE(asset_id, '') = COALESCE(:p2, '')
             AND COALESCE(console_id, '') = COALESCE(:p3, '')
             AND COALESCE(alarm_type, '') = COALESCE(:p4, '')
             AND state = 'CLEARED'
             AND {time_filter}
           LIMIT 1""",
        (
            record["site_id"],
            record["tag_name"],
            record.get("asset_id"),
            record.get("console_id"),
            record.get("alarm_type"),
            start_val,
            end_val,
        ),
    ).fetchone()
    return row is not None


def derive_instance(db, record: dict[str, Any]) -> dict[str, Any]:
    """Project one ingested alarm event onto its activation instances."""
    identity = _event_identity(record)
    site_id = record["site_id"]
    state = record["state"]

    if db.conn.dialect.name == "postgresql":
        db.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(:p0, 0))",
            (identity,),
        )

    existing_membership = instance_for_event(db, site_id, record)
    if existing_membership is not None:
        return {
            "canonical_alarm_id": identity,
            "instance_id": existing_membership["instance_id"],
            "status": "ALREADY_LINKED",
        }

    if state == "ACTIVE":
        event_time = as_utc(record["occurred_at"])

        # Check if a late ACTIVE belongs to an already-closed historical activation interval.
        hist = _closed_instance_containing(db, site_id, identity, record["occurred_at"])
        if hist is not None:
            record_membership(db, site_id, record["event_id"], hist["instance_id"])
            return {
                "canonical_alarm_id": identity,
                "instance_id": hist["instance_id"],
                "status": "HISTORICAL_ACTIVE_MATCHED",
            }

        latest_closed = _latest_closed_instance(db, site_id, identity)
        open_inst = _open_instance(db, site_id, identity)
        if open_inst is not None:
            activation_time = as_utc(open_inst["activated_at"])
            if event_time < activation_time:
                if _has_raw_clearance_between(
                    db, record, record["occurred_at"], open_inst["activated_at"]
                ):
                    return {
                        "canonical_alarm_id": identity,
                        "instance_id": None,
                        "status": "AMBIGUOUS_LATE_ACTIVE",
                    }
                if open_inst["acknowledged_at"] is None and (
                    latest_closed is None
                    or event_time >= as_utc(latest_closed["cleared_at"])
                ):
                    merged_priority = _higher_priority(
                        open_inst.get("effective_priority"), record.get("priority")
                    )
                    updated = db.execute(
                        """UPDATE alarm_instances
                           SET activated_at=:p0, activation_event_id=:p1, effective_priority=:p4
                           WHERE instance_id=:p2 AND site_id=:p3
                             AND cleared_at IS NULL AND acknowledged_at IS NULL
                             AND activated_at > :p0""",
                        (
                            record["occurred_at"],
                            record["event_id"],
                            open_inst["instance_id"],
                            site_id,
                            merged_priority,
                        ),
                    )
                    if updated.rowcount:
                        record_membership(
                            db, site_id, record["event_id"], open_inst["instance_id"]
                        )
                        return {
                            "canonical_alarm_id": identity,
                            "instance_id": open_inst["instance_id"],
                            "status": "ALREADY_ACTIVE",
                            "effective_priority": merged_priority,
                        }
                return {
                    "canonical_alarm_id": identity,
                    "instance_id": None,
                    "status": "LATE_ACTIVE_BEFORE_OPEN",
                }
            record_membership(db, site_id, record["event_id"], open_inst["instance_id"])
            cur_priority = _norm_priority(open_inst.get("effective_priority"))
            merged_priority = _higher_priority(cur_priority, record.get("priority"))
            if (
                merged_priority != cur_priority
                or open_inst.get("effective_priority") is None
            ):
                db.execute(
                    """UPDATE alarm_instances
                       SET effective_priority=:p0
                       WHERE instance_id=:p1 AND site_id=:p2 AND cleared_at IS NULL""",
                    (merged_priority, open_inst["instance_id"], site_id),
                )
            return {
                "canonical_alarm_id": identity,
                "instance_id": open_inst["instance_id"],
                "status": "ALREADY_ACTIVE",
                "effective_priority": merged_priority,
            }

        if latest_closed is not None and event_time < as_utc(
            latest_closed["cleared_at"]
        ):
            # Do not open a live uncleared activation for an out-of-order historical ACTIVE.
            return {
                "canonical_alarm_id": identity,
                "instance_id": None,
                "status": "LATE_ACTIVE_AFTER_CLOSED",
            }

        instance_id = str(uuid.uuid4())
        initial_priority = _norm_priority(record.get("priority"))
        inserted = db.execute(
            """INSERT INTO alarm_instances
               (instance_id, canonical_alarm_id, site_id, asset_id, console_id,
                tag_name, alarm_type, activation_event_id, clearance_event_id,
                activated_at, cleared_at, acknowledged_at, acknowledged_by, effective_priority)
               VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,:p7,NULL,:p8,NULL,NULL,NULL,:p9)
               ON CONFLICT (site_id, canonical_alarm_id)
               WHERE cleared_at IS NULL DO NOTHING
               RETURNING instance_id""",
            (
                instance_id,
                identity,
                site_id,
                record["asset_id"],
                record["console_id"],
                record["tag_name"],
                record["alarm_type"],
                record["event_id"],
                record["occurred_at"],
                initial_priority,
            ),
        ).fetchone()
        if inserted:
            record_membership(db, site_id, record["event_id"], instance_id)
            return {
                "canonical_alarm_id": identity,
                "instance_id": instance_id,
                "status": "ACTIVATED",
                "effective_priority": initial_priority,
            }
        # A repeated ACTIVE of an uncleared condition joins the open activation.
        current = _open_instance(db, site_id, identity)
        if current is None:
            return {
                "canonical_alarm_id": identity,
                "instance_id": None,
                "status": "OPEN_CONFLICT",
            }
        merged_priority = _higher_priority(
            current.get("effective_priority"), record.get("priority")
        )
        if (
            merged_priority != _norm_priority(current.get("effective_priority"))
            or current.get("effective_priority") is None
        ):
            db.execute(
                """UPDATE alarm_instances
                   SET effective_priority=:p0
                   WHERE instance_id=:p1 AND site_id=:p2 AND cleared_at IS NULL""",
                (merged_priority, current["instance_id"], site_id),
            )
        record_membership(db, site_id, record["event_id"], current["instance_id"])
        return {
            "canonical_alarm_id": identity,
            "instance_id": current["instance_id"],
            "status": "ALREADY_ACTIVE",
            "effective_priority": merged_priority,
        }

    if state == "CLEARED":
        current = _open_instance(db, site_id, identity)
        if not current:
            return {
                "canonical_alarm_id": identity,
                "instance_id": None,
                "status": "NO_OPEN_ACTIVATION",
            }
        if as_utc(record["occurred_at"]) < as_utc(current["activated_at"]):
            # A clearance that happened before the open activation started
            # belongs to an older activation and must not close this one.
            return {
                "canonical_alarm_id": identity,
                "instance_id": current["instance_id"],
                "status": "CLEARANCE_BEFORE_ACTIVATION",
            }
        changed = db.execute(
            """UPDATE alarm_instances
               SET cleared_at=:p0, clearance_event_id=:p1
               WHERE instance_id=:p2 AND site_id=:p3
                 AND cleared_at IS NULL AND activated_at<=:p0""",
            (
                record["occurred_at"],
                record["event_id"],
                current["instance_id"],
                site_id,
            ),
        )
        record_membership(db, site_id, record["event_id"], current["instance_id"])
        return {
            "canonical_alarm_id": identity,
            "instance_id": current["instance_id"],
            "status": "CLEARED" if changed.rowcount else "ALREADY_CLEARED",
        }

    # ACKNOWLEDGED source events never change the lifecycle.
    current = _open_instance(db, site_id, identity)
    if current is not None:
        record_membership(db, site_id, record["event_id"], current["instance_id"])
    return {
        "canonical_alarm_id": identity,
        "instance_id": current["instance_id"] if current else None,
        "status": "ACKNOWLEDGEMENT_IGNORED",
    }


def rebuild_site_instances(db, site_id: str, identity: str | None = None) -> int:
    """Create missing activation instances from recorded events.

    Idempotent: existing activation event ids are kept. This is for legacy data
    only; ingestion and the corrective migration keep the projection current.
    """
    events = db.execute(
        """SELECT event_id, site_id, asset_id, console_id, tag_name, alarm_type,
                  state, occurred_at, acknowledged_at, acknowledged_by
           FROM alarm_events WHERE site_id=:p0
           ORDER BY occurred_at, received_at, event_id""",
        (site_id,),
    ).fetchall()
    existing = {
        row["activation_event_id"]: row
        for row in db.execute(
            """SELECT instance_id, canonical_alarm_id, activation_event_id, cleared_at
               FROM alarm_instances WHERE site_id=:p0""",
            (site_id,),
        ).fetchall()
    }
    # Activation instances are replayed in time order, so an existing open
    # instance is only treated as open once its own activation event is reached.
    open_instances: dict[str, str] = {}
    created = 0
    for event in events:
        event_identity = _event_identity(event)
        if identity is not None and event_identity != identity:
            continue
        if event["state"] == "ACTIVE":
            known = existing.get(event["event_id"])
            if known is not None:
                if known["cleared_at"] is None:
                    open_instances[event_identity] = known["instance_id"]
                record_membership(db, site_id, event["event_id"], known["instance_id"])
                continue
            if event_identity in open_instances:
                record_membership(
                    db, site_id, event["event_id"], open_instances[event_identity]
                )
                continue
            instance_id = str(uuid.uuid4())
            db.execute(
                """INSERT INTO alarm_instances
                   (instance_id, canonical_alarm_id, site_id, asset_id, console_id,
                    tag_name, alarm_type, activation_event_id, clearance_event_id,
                    activated_at, cleared_at, acknowledged_at, acknowledged_by)
                   VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,:p7,NULL,:p8,NULL,NULL,NULL)""",
                (
                    instance_id,
                    event_identity,
                    event["site_id"],
                    event["asset_id"],
                    event["console_id"],
                    event["tag_name"],
                    event["alarm_type"],
                    event["event_id"],
                    event["occurred_at"],
                ),
            )
            open_instances[event_identity] = instance_id
            record_membership(db, site_id, event["event_id"], instance_id)
            created += 1
        elif event["state"] == "CLEARED" and event_identity in open_instances:
            instance_id = open_instances.pop(event_identity)
            db.execute(
                """UPDATE alarm_instances
                   SET cleared_at=:p0, clearance_event_id=:p1
                   WHERE instance_id=:p2 AND cleared_at IS NULL
                     AND activated_at<=:p0""",
                (event["occurred_at"], event["event_id"], instance_id),
            )
            record_membership(db, site_id, event["event_id"], instance_id)
    return created


def instance_for_event(db, site_id: str, event) -> Any | None:
    """Return the activation instance that this exact event belongs to.

    Resolution uses recorded membership only. It never falls back to whichever
    activation happens to be open now.
    """
    membership = db.execute(
        """SELECT ai.*
           FROM alarm_instance_events AS membership
           JOIN alarm_instances AS ai
             ON ai.instance_id = membership.instance_id
            AND ai.site_id = membership.site_id
           WHERE membership.site_id=:p0 AND membership.event_id=:p1""",
        (site_id, event["event_id"]),
    ).fetchone()
    return membership
