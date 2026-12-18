import json
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from pydantic import ValidationError

from backend.core.database import current_site, get_conn, record_audit
from backend.schemas.alarm import AlarmEventInput
from backend.services.alarm_lifecycle import canonical_alarm_id, derive_instance
from backend.services.alarm_policy import (
    CHATTERING_MINIMUM_ACTIVATIONS,
    CHATTERING_WINDOW_MINUTES,
    FLOOD_ENTRY_ACTIVATIONS,
    FLOOD_WINDOW_MINUTES,
    crossed_threshold,
)
from backend.services.notifications import (
    create_notification_idempotent,
    external_dispatch_channels,
    notification_key,
)


def notify(
    db,
    site,
    category,
    message,
    priority="MEDIUM",
    *,
    instance_id: str | None = None,
    dedup_key: str | None = None,
):
    nid = create_notification_idempotent(
        db,
        site,
        category,
        message,
        priority=priority,
        instance_id=instance_id,
        dedup_key=dedup_key,
        enqueue_outbox=False,
        channel="IN_APP",
    )
    if nid is not None:
        for ch in external_dispatch_channels():
            import json
            import uuid

            db.execute(
                """INSERT INTO notification_outbox
                   (outbox_id, notification_id, site_id, channel, payload, status, attempts, max_attempts, next_attempt_at, created_at)
                   VALUES (:p0, :p1, :p2, :p3, :p4, 'PENDING', 0, 5, :p5, :p5)""",
                (
                    str(uuid.uuid4()),
                    nid,
                    site,
                    ch,
                    json.dumps(
                        {
                            "category": category,
                            "priority": priority,
                            "message": message,
                            "instance_id": instance_id,
                        }
                    ),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
    return nid


def quarantine(site, errors, source):
    uid = str(uuid.uuid4())
    with get_conn() as db:
        db.execute(
            "INSERT INTO quarantined_events(quarantine_id,site_id,reason,raw_payload,received_at) VALUES (:p0,:p1,:p2,:p3,:p4)",
            (
                uid,
                site,
                json.dumps(errors),
                json.dumps({"source": source}),
                datetime.now(timezone.utc).isoformat(),
            ),
        )
    return {"status": "QUARANTINED", "quarantine_id": uid, "errors": errors}


def ingest_raw_payload(
    raw_payload, provenance="API", actor="system", role_name="operator"
):
    try:
        event = AlarmEventInput.model_validate(raw_payload)
    except ValidationError as exc:
        return quarantine(
            current_site.get(),
            [{"field": str(e["loc"])[:100], "type": e["type"]} for e in exc.errors()],
            provenance,
        )
    return ingest_validated_event(event, provenance, actor, role_name)


def ingest_validated_event(
    event, provenance="SIMULATION", actor="system", role_name="operator"
):
    if current_site.get() and current_site.get() != event.site_id:
        raise HTTPException(403, "Wrong site")
    uid = str(uuid.uuid4())
    record = event.model_dump(mode="json", exclude={"raw_payload"})
    record.update(
        event_id=uid,
        occurred_at=event.occurred_at.isoformat(),
        provenance=provenance,
        received_at=datetime.now(timezone.utc).isoformat(),
    )
    with get_conn() as db:
        if db.conn.dialect.name == "postgresql":
            # Allocate sequence ids in commit order within each site's stream.
            db.execute(
                "SELECT site_id FROM sites WHERE site_id=:p0 FOR UPDATE",
                (event.site_id,),
            )
        inserted = db.execute(
            """INSERT INTO alarm_events(event_id,site_id,source_event_id,asset_id,console_id,tag_name,alarm_type,state,priority,message,occurred_at,received_at,provenance,raw_payload)
        VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,:p7,:p8,:p9,:p10,:p11,:p12,:p13)
        ON CONFLICT(site_id,source_event_id) DO NOTHING RETURNING event_id""",
            (
                uid,
                event.site_id,
                event.source_event_id,
                event.asset_id,
                event.console_id,
                event.tag_name,
                event.alarm_type,
                event.state,
                event.priority,
                event.message,
                record["occurred_at"],
                record["received_at"],
                provenance,
                json.dumps(event.raw_payload),
            ),
        ).fetchone()
        if not inserted:
            existing = db.execute(
                "SELECT event_id FROM alarm_events WHERE site_id=:p0 AND source_event_id=:p1",
                (event.site_id, event.source_event_id),
            ).fetchone()
            return {
                "status": "DUPLICATE_IGNORED",
                "event_id": existing["event_id"],
                "source_event_id": event.source_event_id,
            }
        db.execute(
            "INSERT INTO event_stream(site_id,event_id) VALUES (:p0,:p1)",
            (event.site_id, uid),
        )
        lifecycle = derive_instance(db, record)
        instance_id = lifecycle.get("instance_id")
        effective_priority = lifecycle.get("effective_priority") or event.priority
        is_live_provenance = str(provenance or "").upper() not in {
            "HISTORICAL",
            "BACKFILL",
            "SEED",
        }
        is_open_lifecycle = lifecycle.get("status") in {
            "ACTIVATED",
            "ALREADY_ACTIVE",
        }
        if (
            event.state == "ACTIVE"
            and effective_priority in ("HIGH", "CRITICAL")
            and instance_id is not None
            and is_open_lifecycle
            and is_live_provenance
        ):
            notify(
                db,
                event.site_id,
                "ALARM",
                event.tag_name + " · " + effective_priority,
                effective_priority,
                instance_id=instance_id,
            )
        if event.state == "ACTIVE" and is_live_provenance and is_open_lifecycle:
            from datetime import timedelta

            end = record["occurred_at"]
            start = (
                event.occurred_at - timedelta(minutes=CHATTERING_WINDOW_MINUTES)
            ).isoformat()
            identity = canonical_alarm_id(
                event.site_id,
                event.asset_id,
                event.console_id,
                event.tag_name,
                event.alarm_type,
            )
            n = db.execute(
                """SELECT COUNT(*) AS n FROM alarm_events
                   WHERE site_id=:p0
                     AND tag_name=:p1
                     AND COALESCE(asset_id,'')=COALESCE(:p2,'')
                     AND COALESCE(console_id,'')=COALESCE(:p3,'')
                     AND COALESCE(alarm_type,'')=COALESCE(:p4,'')
                     AND state='ACTIVE'
                     AND occurred_at BETWEEN :p5 AND :p6""",
                (
                    event.site_id,
                    event.tag_name,
                    event.asset_id,
                    event.console_id,
                    event.alarm_type,
                    start,
                    end,
                ),
            ).fetchone()["n"]
            # Alert only on the transition from below to at/above the threshold,
            # scoped by full alarm identity and deduplicated atomically.
            if crossed_threshold(n - 1, n, CHATTERING_MINIMUM_ACTIVATIONS):
                bucket = event.occurred_at.strftime("%Y-%m-%dT%H:%M")
                notify(
                    db,
                    event.site_id,
                    "CHATTERING",
                    event.tag_name
                    + f" · {CHATTERING_MINIMUM_ACTIVATIONS} activations in "
                    f"{CHATTERING_WINDOW_MINUTES} minutes",
                    dedup_key=notification_key(
                        event.site_id, "CHATTERING", f"{identity}:{bucket}"
                    ),
                )
            console = event.console_id or "UNASSIGNED"
            policy = db.execute(
                "SELECT entry FROM policies WHERE site_id=:p0 AND console_id IN (:p1,'*') ORDER BY CASE WHEN console_id=:p1 THEN 0 ELSE 1 END LIMIT 1",
                (event.site_id, console),
            ).fetchone()
            entry = max(1, int(policy["entry"] if policy else FLOOD_ENTRY_ACTIVATIONS))
            start = (
                event.occurred_at - timedelta(minutes=FLOOD_WINDOW_MINUTES)
            ).isoformat()
            n = db.execute(
                "SELECT COUNT(*) AS n FROM alarm_events WHERE site_id=:p0 AND COALESCE(console_id,'UNASSIGNED')=:p1 AND state='ACTIVE' AND occurred_at BETWEEN :p2 AND :p3",
                (event.site_id, console, start, end),
            ).fetchone()["n"]
            if crossed_threshold(n - 1, n, entry):
                bucket = event.occurred_at.strftime("%Y-%m-%dT%H:%M")
                notify(
                    db,
                    event.site_id,
                    "FLOOD",
                    f"{console} · {entry} activations in {FLOOD_WINDOW_MINUTES} minutes",
                    "HIGH",
                    dedup_key=notification_key(
                        event.site_id, "FLOOD", f"{console}:{bucket}"
                    ),
                )
        record_audit(
            db,
            actor,
            role_name,
            "INGEST_EVENT",
            "alarm_event",
            uid,
            {"source": provenance},
            event.site_id,
        )
    return {"status": "INGESTED", "event": record}


def replay(site, cursor):
    with get_conn(site_id=site) as db:
        return [
            dict(r)
            for r in db.execute(
                """SELECT s.seq,e.event_id,e.site_id,e.source_event_id,e.tag_name,e.asset_id,e.console_id,e.alarm_type,e.priority,e.state,e.message,e.occurred_at,e.received_at,e.provenance
        FROM event_stream s JOIN alarm_events e ON e.event_id=s.event_id AND e.site_id=s.site_id
        WHERE s.site_id=:p0 AND s.seq>:p1 ORDER BY s.seq LIMIT 100""",
                (site, cursor),
            )
        ]
