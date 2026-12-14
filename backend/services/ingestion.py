import json
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from pydantic import ValidationError

from backend.core.database import current_site, get_conn, record_audit
from backend.schemas.alarm import AlarmEventInput
from backend.services.alarm_lifecycle import derive_instance
from backend.services.alarm_policy import (
    CHATTERING_MINIMUM_ACTIVATIONS,
    CHATTERING_WINDOW_MINUTES,
    FLOOD_ENTRY_ACTIVATIONS,
    FLOOD_WINDOW_MINUTES,
    crossed_threshold,
)


def notify(db, site, category, message, priority="MEDIUM"):
    db.execute(
        "INSERT INTO notifications(notification_id,site_id,category,priority,message,created_at) VALUES (:p0,:p1,:p2,:p3,:p4,:p5)",
        (
            str(uuid.uuid4()),
            site,
            category,
            priority,
            message,
            datetime.now(timezone.utc).isoformat(),
        ),
    )


def _enqueue_operational_notice(
    db, site, category, event_id, inbox_category, message, priority="MEDIUM"
):
    """Atomically add a durable delivery and its existing inbox notification."""
    from backend.services.governance import notification_enqueue

    recipients = db.execute(
        """SELECT u.username FROM memberships m JOIN users u ON u.user_id=m.user_id
           WHERE m.site_id=:p0 AND u.is_active IS TRUE ORDER BY u.username""",
        (site,),
    ).fetchall()
    for row in recipients:
        recipient = row["username"]
        queued = notification_enqueue(
            db, site, category, f"{event_id}:{inbox_category}", recipient
        )
        if queued["status"] != "PENDING":
            continue
        # Preserve the existing operator-facing category and message. The
        # delivery id makes the worker's inbox write idempotent.
        db.execute(
            """INSERT INTO notifications
               (notification_id,site_id,category,priority,message,created_at,recipient_username)
               VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6)
               ON CONFLICT(notification_id) DO NOTHING""",
            (
                queued["delivery_id"],
                site,
                inbox_category,
                priority,
                message,
                datetime.now(timezone.utc).isoformat(),
                recipient,
            ),
        )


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
            # Keep sequence ids in commit order per site without granting the
            # restricted runtime permission to update the site directory.
            db.execute(
                """SELECT pg_advisory_xact_lock(
                        hashtextextended('drishya:event-stream:' || CAST(:p0 AS text), 0)
                   )""",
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
        derive_instance(db, record)
        if event.state == "ACTIVE" and event.priority in ("HIGH", "CRITICAL"):
            _enqueue_operational_notice(
                db,
                event.site_id,
                "CRITICAL_ALARM"
                if event.priority == "CRITICAL"
                else "HIGH_PRIORITY_ALARM",
                uid,
                "ALARM",
                event.tag_name + " · " + event.priority,
                event.priority,
            )
        if event.state == "ACTIVE":
            from datetime import timedelta

            end = record["occurred_at"]
            start = (
                event.occurred_at - timedelta(minutes=CHATTERING_WINDOW_MINUTES)
            ).isoformat()
            n = db.execute(
                """SELECT COUNT(*) AS n FROM alarm_events
                   WHERE site_id=:p0 AND tag_name=:p1 AND state='ACTIVE'
                     AND occurred_at BETWEEN :p2 AND :p3
                     AND asset_id IS NOT DISTINCT FROM :p4
                     AND console_id IS NOT DISTINCT FROM :p5
                     AND alarm_type IS NOT DISTINCT FROM :p6""",
                (
                    event.site_id,
                    event.tag_name,
                    start,
                    end,
                    event.asset_id,
                    event.console_id,
                    event.alarm_type,
                ),
            ).fetchone()["n"]
            # Alert only on the transition from below to at/above the threshold,
            # so backfills and repeat calculations do not duplicate notices.
            if crossed_threshold(n - 1, n, CHATTERING_MINIMUM_ACTIVATIONS):
                _enqueue_operational_notice(
                    db,
                    event.site_id,
                    "CHATTERING",
                    uid,
                    "CHATTERING",
                    event.tag_name
                    + f" · {CHATTERING_MINIMUM_ACTIVATIONS} activations in "
                    f"{CHATTERING_WINDOW_MINUTES} minutes",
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
                _enqueue_operational_notice(
                    db,
                    event.site_id,
                    "FLOOD",
                    uid,
                    "FLOOD",
                    f"{console} · {entry} activations in {FLOOD_WINDOW_MINUTES} minutes",
                    "HIGH",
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
    with get_conn() as db:
        return [
            dict(r)
            for r in db.execute(
                """SELECT s.seq,e.event_id,e.site_id,e.source_event_id,e.tag_name,e.asset_id,e.console_id,e.alarm_type,e.priority,e.state,e.message,e.occurred_at,e.received_at,e.provenance
        FROM event_stream s JOIN alarm_events e ON e.event_id=s.event_id AND e.site_id=s.site_id
        WHERE s.site_id=:p0 AND s.seq>:p1 ORDER BY s.seq LIMIT 100""",
                (site, cursor),
            )
        ]
