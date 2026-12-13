"""Repair the alarm lifecycle projection and add event membership.

Revision ID: 0006_alarm_lifecycle_repair
Revises: 0005_feedback_boolean

Revision 0004 wrote clearance updates before it inserted the activation rows,
so historical activations stayed open. It also opened one instance per ACTIVE
event, including repeats. This migration:

- creates ``alarm_instance_events`` so each event is bound to one activation;
- replays the recorded events in deterministic order;
- keeps existing instance ids where the activation event matches;
- preserves the earliest valid acknowledgement of each activation interval;
- removes derived instances that no activation event justifies;
- links each clearance to its own activation;
- records duplicate-open and ambiguous transitions in its report;
- adds a partial unique index that allows one open activation per alarm.
"""

from __future__ import annotations

from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa
from alembic import op

revision = "0006_alarm_lifecycle_repair"
down_revision = "0005_feedback_boolean"
branch_labels = None
depends_on = None


def _identity(row) -> str:
    return "|".join(
        [
            row["site_id"],
            row["asset_id"] or "-",
            row["console_id"] or "-",
            row["tag_name"],
            row["alarm_type"] or "-",
        ]
    )


def _project(events, existing):
    """Replay events into activation instances and event membership."""
    by_activation = {row["activation_event_id"]: row for row in existing}
    instances: dict[str, dict] = {}
    open_instances: dict[tuple[str, str], str] = {}
    membership: dict[tuple[str, str], str] = {}
    unmatched = 0
    ambiguous = 0

    for event in events:
        key = (event["site_id"], _identity(event))
        state = event["state"]
        if state == "ACTIVE":
            instance_id = open_instances.get(key)
            if instance_id is None:
                known = by_activation.get(event["event_id"])
                instance_id = (
                    known["instance_id"]
                    if known
                    else str(
                        uuid5(
                            NAMESPACE_URL,
                            f"drishya:{event['site_id']}:{event['event_id']}",
                        )
                    )
                )
                instances[instance_id] = {
                    "instance_id": instance_id,
                    "canonical_alarm_id": key[1],
                    "site_id": event["site_id"],
                    "asset_id": event["asset_id"],
                    "console_id": event["console_id"],
                    "tag_name": event["tag_name"],
                    "alarm_type": event["alarm_type"],
                    "activation_event_id": event["event_id"],
                    "clearance_event_id": None,
                    "activated_at": event["occurred_at"],
                    "cleared_at": None,
                }
                open_instances[key] = instance_id
            membership[(event["site_id"], event["event_id"])] = instance_id
        elif state == "CLEARED":
            instance_id = open_instances.get(key)
            if instance_id is None:
                unmatched += 1
                continue
            instance = instances[instance_id]
            if str(event["occurred_at"]) < str(instance["activated_at"]):
                # A clearance older than the open activation belongs to an
                # earlier interval. Keep the event, do not close this instance.
                ambiguous += 1
                continue
            if instance["cleared_at"] is None:
                instance["cleared_at"] = event["occurred_at"]
                instance["clearance_event_id"] = event["event_id"]
            membership[(event["site_id"], event["event_id"])] = instance_id
            open_instances.pop(key, None)
        else:
            instance_id = open_instances.get(key)
            if instance_id is not None:
                membership[(event["site_id"], event["event_id"])] = instance_id

    return instances, membership, unmatched, ambiguous


def _harvest_acknowledgements(instances, membership, existing, events) -> dict:
    """Keep the earliest acknowledgement that falls inside the activation."""
    found: dict[str, tuple] = {}

    def consider(instance_id, at, by):
        if not instance_id or not at or not by:
            return
        instance = instances.get(instance_id)
        if instance is None:
            return
        if str(at) < str(instance["activated_at"]):
            return
        if instance["cleared_at"] and str(at) > str(instance["cleared_at"]):
            return
        current = found.get(instance_id)
        if current is None or (str(at), str(by)) < (str(current[0]), str(current[1])):
            found[instance_id] = (at, by)

    for row in existing:
        if row["acknowledged_at"] and row["acknowledged_by"]:
            consider(
                membership.get((row["site_id"], row["activation_event_id"])),
                row["acknowledged_at"],
                row["acknowledged_by"],
            )
    for event in events:
        if event["acknowledged_at"] and event["acknowledged_by"]:
            consider(
                membership.get((event["site_id"], event["event_id"])),
                event["acknowledged_at"],
                event["acknowledged_by"],
            )
    return found


def _create_membership_table() -> None:
    op.create_table(
        "alarm_instance_events",
        sa.Column("site_id", sa.Text, sa.ForeignKey("sites.site_id"), primary_key=True),
        sa.Column(
            "event_id",
            sa.Text,
            sa.ForeignKey("alarm_events.event_id"),
            primary_key=True,
        ),
        sa.Column(
            "instance_id",
            sa.Text,
            sa.ForeignKey("alarm_instances.instance_id"),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_alarm_instance_events_instance",
        "alarm_instance_events",
        ["site_id", "instance_id"],
    )


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "alarm_instances" not in tables:
        return
    if "alarm_instance_events" not in tables:
        _create_membership_table()

    events = (
        bind.execute(
            sa.text(
                """SELECT event_id, site_id, asset_id, console_id, tag_name,
                          alarm_type, state, occurred_at, received_at,
                          acknowledged_at, acknowledged_by
                   FROM alarm_events
                   ORDER BY site_id, occurred_at, received_at, event_id"""
            )
        )
        .mappings()
        .all()
    )
    existing = (
        bind.execute(
            sa.text(
                """SELECT instance_id, canonical_alarm_id, site_id,
                          activation_event_id, clearance_event_id, activated_at,
                          cleared_at, acknowledged_at, acknowledged_by
                   FROM alarm_instances"""
            )
        )
        .mappings()
        .all()
    )

    instances, membership, unmatched, ambiguous = _project(events, existing)
    acknowledgements = _harvest_acknowledgements(
        instances, membership, existing, events
    )

    existing_ids = {row["instance_id"] for row in existing}
    spurious = existing_ids - set(instances)
    if spurious:
        bind.execute(
            sa.text("DELETE FROM alarm_instances WHERE instance_id IN :ids").bindparams(
                sa.bindparam("ids", expanding=True)
            ),
            {"ids": sorted(spurious)},
        )

    insert_sql = sa.text(
        """INSERT INTO alarm_instances
           (instance_id, canonical_alarm_id, site_id, asset_id, console_id,
            tag_name, alarm_type, activation_event_id, clearance_event_id,
            activated_at, cleared_at, acknowledged_at, acknowledged_by)
           VALUES (:instance_id, :canonical_alarm_id, :site_id, :asset_id,
                   :console_id, :tag_name, :alarm_type, :activation_event_id,
                   :clearance_event_id, :activated_at, :cleared_at,
                   :acknowledged_at, :acknowledged_by)"""
    )
    update_sql = sa.text(
        """UPDATE alarm_instances SET
             canonical_alarm_id=:canonical_alarm_id,
             asset_id=:asset_id, console_id=:console_id, tag_name=:tag_name,
             alarm_type=:alarm_type, clearance_event_id=:clearance_event_id,
             activated_at=:activated_at, cleared_at=:cleared_at,
             acknowledged_at=:acknowledged_at, acknowledged_by=:acknowledged_by
           WHERE instance_id=:instance_id"""
    )
    kept_acknowledgements = 0
    for instance_id, instance in instances.items():
        acknowledged_at, acknowledged_by = acknowledgements.get(
            instance_id, (None, None)
        )
        if acknowledged_at:
            kept_acknowledgements += 1
        record = {
            **instance,
            "acknowledged_at": acknowledged_at,
            "acknowledged_by": acknowledged_by,
        }
        bind.execute(update_sql if instance_id in existing_ids else insert_sql, record)

    bind.execute(sa.text("DELETE FROM alarm_instance_events"))
    if membership:
        bind.execute(
            sa.text(
                """INSERT INTO alarm_instance_events (site_id, event_id, instance_id)
                   VALUES (:site_id, :event_id, :instance_id)"""
            ),
            [
                {
                    "site_id": site_id,
                    "event_id": event_id,
                    "instance_id": instance_id,
                }
                for (site_id, event_id), instance_id in membership.items()
            ],
        )

    duplicates = bind.execute(
        sa.text(
            """SELECT site_id, canonical_alarm_id, COUNT(*) AS count
               FROM alarm_instances
               WHERE cleared_at IS NULL
               GROUP BY site_id, canonical_alarm_id
               HAVING COUNT(*) > 1"""
        )
    ).all()
    if duplicates:
        raise RuntimeError(f"Duplicate open activations remain: {duplicates}")

    op.execute(
        """CREATE UNIQUE INDEX IF NOT EXISTS uq_alarm_instances_one_open
           ON alarm_instances (site_id, canonical_alarm_id)
           WHERE cleared_at IS NULL"""
    )

    print(
        "0006_alarm_lifecycle_repair: "
        f"events={len(events)} original_instances={len(existing)} "
        f"expected_instances={len(instances)} removed_spurious={len(spurious)} "
        f"preserved_acknowledgements={kept_acknowledgements} "
        f"unmatched_clearances={unmatched} ambiguous_transitions={ambiguous}"
    )


def downgrade() -> None:
    raise RuntimeError(
        "Use the verified database recovery procedure to roll back this migration."
    )
