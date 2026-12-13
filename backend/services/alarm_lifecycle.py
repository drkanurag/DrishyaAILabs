"""Canonical alarm identity and activation-instance lifecycle.

DR-007: one canonical alarm identity (site, asset, console, tag, type) can have
many activation instances. An activation starts on ACTIVE, ends on CLEARED and
stays separate from the alarm events so history is never overwritten.

DR-008: acknowledgement applies to one uncleared activation instance only. It is
never treated as clearance and never opens a new activation.
"""

from __future__ import annotations

import uuid
from typing import Any

SEPARATOR = "|"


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


def _open_instance(db, site_id: str, identity: str):
    return db.execute(
        """SELECT instance_id, canonical_alarm_id, activation_event_id,
                  cleared_at, acknowledged_at
           FROM alarm_instances
           WHERE site_id=:p0 AND canonical_alarm_id=:p1 AND cleared_at IS NULL
           ORDER BY activated_at DESC, instance_id DESC LIMIT 1""",
        (site_id, identity),
    ).fetchone()


def derive_instance(db, record: dict[str, Any]) -> dict[str, Any]:
    """Project one ingested alarm event onto its activation instances."""
    identity = _event_identity(record)
    state = record["state"]

    if state == "ACTIVE":
        current = _open_instance(db, record["site_id"], identity)
        if current:
            # A repeated ACTIVE of an uncleared condition is not a new activation.
            return {
                "canonical_alarm_id": identity,
                "instance_id": current["instance_id"],
                "status": "ALREADY_ACTIVE",
            }
        instance_id = str(uuid.uuid4())
        db.execute(
            """INSERT INTO alarm_instances
               (instance_id, canonical_alarm_id, site_id, asset_id, console_id,
                tag_name, alarm_type, activation_event_id, clearance_event_id,
                activated_at, cleared_at, acknowledged_at, acknowledged_by)
               VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,:p7,NULL,:p8,NULL,NULL,NULL)""",
            (
                instance_id,
                identity,
                record["site_id"],
                record["asset_id"],
                record["console_id"],
                record["tag_name"],
                record["alarm_type"],
                record["event_id"],
                record["occurred_at"],
            ),
        )
        return {
            "canonical_alarm_id": identity,
            "instance_id": instance_id,
            "status": "ACTIVATED",
        }

    if state == "CLEARED":
        current = _open_instance(db, record["site_id"], identity)
        if not current:
            return {
                "canonical_alarm_id": identity,
                "instance_id": None,
                "status": "NO_OPEN_ACTIVATION",
            }
        db.execute(
            """UPDATE alarm_instances
               SET cleared_at=:p0, clearance_event_id=:p1
               WHERE instance_id=:p2 AND site_id=:p3 AND cleared_at IS NULL""",
            (
                record["occurred_at"],
                record["event_id"],
                current["instance_id"],
                record["site_id"],
            ),
        )
        return {
            "canonical_alarm_id": identity,
            "instance_id": current["instance_id"],
            "status": "CLEARED",
        }

    # ACKNOWLEDGED source events never change the lifecycle.
    current = _open_instance(db, record["site_id"], identity)
    return {
        "canonical_alarm_id": identity,
        "instance_id": current["instance_id"] if current else None,
        "status": "ACKNOWLEDGEMENT_IGNORED",
    }


def rebuild_site_instances(db, site_id: str, identity: str | None = None) -> int:
    """Rebuild missing activation instances from recorded events.

    Idempotent: existing instances are kept and only missing ones are added.
    Use for legacy data or a site imported before lifecycle tracking.
    """
    events = db.execute(
        """SELECT event_id, site_id, asset_id, console_id, tag_name, alarm_type,
                  state, occurred_at
           FROM alarm_events WHERE site_id=:p0
           ORDER BY occurred_at, event_id""",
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
                continue
            if event_identity in open_instances:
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
            created += 1
        elif event["state"] == "CLEARED" and event_identity in open_instances:
            instance_id = open_instances.pop(event_identity)
            db.execute(
                """UPDATE alarm_instances
                   SET cleared_at=:p0, clearance_event_id=:p1
                   WHERE instance_id=:p2 AND cleared_at IS NULL""",
                (event["occurred_at"], event["event_id"], instance_id),
            )
    return created


def instance_for_event(db, site_id: str, event) -> Any | None:
    """Return the activation instance opened by this alarm event, if any."""

    def fetch():
        return db.execute(
            """SELECT * FROM alarm_instances
               WHERE site_id=:p0 AND activation_event_id=:p1""",
            (site_id, event["event_id"]),
        ).fetchone()

    found = fetch()
    if found is not None:
        return found
    if event["state"] != "ACTIVE":
        return None
    identity = _event_identity(event)
    rebuild_site_instances(db, site_id, identity)
    found = fetch()
    if found is not None:
        return found
    # A repeated ACTIVE of the same condition acknowledges the current activation.
    return _open_instance(db, site_id, identity)
