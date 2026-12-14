"""Database helpers for the industrial governance tables."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from backend.core.database import record_audit
from backend.services.shelving import (
    build_review_entry,
    expiry_for,
    is_expired,
    needs_review,
    validate_duration,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def master_alarm_create(
    conn, site_id, actor, payload: dict[str, Any]
) -> dict[str, Any]:
    mid = str(uuid.uuid4())
    now = _now()
    conn.execute(
        """INSERT INTO master_alarms
        (master_alarm_id,site_id,tag_name,description,asset_id,plant_area,process_unit,
         source_system,cause,consequence,operator_response,approved_priority,alarm_class,
         sop_document_id,response_time_minutes,department,owner,review_date,approval_status,
         approved_by,approved_at,version,created_by,created_at,updated_at)
        VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,:p7,:p8,:p9,:p10,:p11,:p12,:p13,:p14,
                :p15,:p16,:p17,'DRAFT',NULL,NULL,1,:p18,:p19,:p19)""",
        (
            mid,
            site_id,
            payload["tag_name"],
            payload.get("description"),
            payload.get("asset_id"),
            payload.get("plant_area"),
            payload.get("process_unit"),
            payload.get("source_system"),
            payload.get("cause"),
            payload.get("consequence"),
            payload.get("operator_response"),
            payload.get("approved_priority", "MEDIUM"),
            payload.get("alarm_class"),
            payload.get("sop_document_id"),
            payload.get("response_time_minutes"),
            payload.get("department"),
            payload.get("owner"),
            payload.get("review_date"),
            actor["username"],
            now.isoformat(),
        ),
    )
    record_audit(
        conn,
        actor["username"],
        actor["role"],
        "MASTER_ALARM_CREATE",
        "master_alarm",
        mid,
        {"tag_name": payload["tag_name"]},
        site_id=site_id,
    )
    return {
        "master_alarm_id": mid,
        "tag_name": payload["tag_name"],
        "approval_status": "DRAFT",
        "version": 1,
    }


def master_alarm_list(conn, site_id, limit=100, offset=0):
    rows = conn.execute(
        "SELECT * FROM master_alarms WHERE site_id=:p0 ORDER BY tag_name LIMIT :p1 OFFSET :p2",
        (site_id, limit, offset),
    ).fetchall()
    return [dict(r) for r in rows]


def master_alarm_approve(conn, site_id, actor, master_alarm_id, change_note=None):
    row = conn.execute(
        "SELECT * FROM master_alarms WHERE site_id=:p0 AND master_alarm_id=:p1",
        (site_id, master_alarm_id),
    ).fetchone()
    if not row:
        raise ValueError("not found")
    row = dict(row)
    version = row["version"] + 1
    vid = str(uuid.uuid4())
    snapshot = {
        k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in row.items()
    }
    conn.execute(
        """INSERT INTO master_alarm_versions (version_id,master_alarm_id,site_id,version,snapshot,change_note,actor,created_at)
           VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,:p7)""",
        (
            vid,
            master_alarm_id,
            site_id,
            row["version"],
            json.dumps(snapshot),
            change_note,
            actor["username"],
            _now().isoformat(),
        ),
    )
    conn.execute(
        """UPDATE master_alarms SET approval_status='APPROVED', approved_by=:p0, approved_at=:p1,
           version=:p2, updated_at=:p1 WHERE site_id=:p3 AND master_alarm_id=:p4""",
        (actor["username"], _now().isoformat(), version, site_id, master_alarm_id),
    )
    record_audit(
        conn,
        actor["username"],
        actor["role"],
        "MASTER_ALARM_APPROVE",
        "master_alarm",
        master_alarm_id,
        {"version": version},
        site_id=site_id,
    )
    return {
        "master_alarm_id": master_alarm_id,
        "version": version,
        "approval_status": "APPROVED",
    }


def philosophy_create(conn, site_id, actor, config, change_note=None):
    row = conn.execute(
        "SELECT COALESCE(MAX(version),0) AS v FROM alarm_philosophy_versions WHERE site_id=:p0",
        (site_id,),
    ).fetchone()
    version = (row["v"] or 0) + 1
    pid = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO alarm_philosophy_versions (philosophy_id,site_id,version,status,config,change_note,created_by,created_at)
           VALUES (:p0,:p1,:p2,'DRAFT',:p3,:p4,:p5,:p6)""",
        (
            pid,
            site_id,
            version,
            json.dumps(config),
            change_note,
            actor["username"],
            _now().isoformat(),
        ),
    )
    record_audit(
        conn,
        actor["username"],
        actor["role"],
        "PHILOSOPHY_DRAFT",
        "alarm_philosophy",
        pid,
        {"version": version},
        site_id=site_id,
    )
    return {"philosophy_id": pid, "version": version, "status": "DRAFT"}


def philosophy_approve(conn, site_id, actor, philosophy_id):
    row = conn.execute(
        "SELECT * FROM alarm_philosophy_versions WHERE site_id=:p0 AND philosophy_id=:p1",
        (site_id, philosophy_id),
    ).fetchone()
    if not row:
        raise ValueError("not found")
    # supersede previous approved
    conn.execute(
        "UPDATE alarm_philosophy_versions SET status='SUPERSEDED' WHERE site_id=:p0 AND status='APPROVED' AND philosophy_id<>:p1",
        (site_id, philosophy_id),
    )
    conn.execute(
        """UPDATE alarm_philosophy_versions SET status='APPROVED', approved_by=:p0, approved_at=:p1, effective_from=:p1
           WHERE site_id=:p2 AND philosophy_id=:p3""",
        (actor["username"], _now().isoformat(), site_id, philosophy_id),
    )
    record_audit(
        conn,
        actor["username"],
        actor["role"],
        "PHILOSOPHY_APPROVE",
        "alarm_philosophy",
        philosophy_id,
        site_id=site_id,
    )
    return {"philosophy_id": philosophy_id, "status": "APPROVED"}


def philosophy_active(conn, site_id):
    row = conn.execute(
        "SELECT * FROM alarm_philosophy_versions WHERE site_id=:p0 AND status='APPROVED' ORDER BY version DESC LIMIT 1",
        (site_id,),
    ).fetchone()
    return dict(row) if row else None


def sop_create(conn, site_id, actor, payload):
    rid = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO sop_documents
        (record_id,site_id,document_id,title,doc_type,version,revision,approval_status,
         approved_by,approved_at,effective_from,expires_at,department,equipment_ids,tag_names,
         storage_ref,notes,created_by,created_at)
        VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,'DRAFT',NULL,NULL,:p7,:p8,:p9,:p10,:p11,:p12,:p13,:p14,:p15)""",
        (
            rid,
            site_id,
            payload["document_id"],
            payload["title"],
            payload["doc_type"],
            payload["version"],
            payload.get("revision"),
            payload.get("effective_from"),
            payload.get("expires_at"),
            payload.get("department"),
            json.dumps(payload.get("equipment_ids", [])),
            json.dumps(payload.get("tag_names", [])),
            payload.get("storage_ref"),
            payload.get("notes"),
            actor["username"],
            _now().isoformat(),
        ),
    )
    record_audit(
        conn,
        actor["username"],
        actor["role"],
        "SOP_CREATE",
        "sop_document",
        rid,
        {"document_id": payload["document_id"]},
        site_id=site_id,
    )
    return {
        "record_id": rid,
        "document_id": payload["document_id"],
        "approval_status": "DRAFT",
    }


def sop_approve(conn, site_id, actor, record_id):
    conn.execute(
        """UPDATE sop_documents SET approval_status='APPROVED', approved_by=:p0, approved_at=:p1
           WHERE site_id=:p2 AND record_id=:p3""",
        (actor["username"], _now().isoformat(), site_id, record_id),
    )
    record_audit(
        conn,
        actor["username"],
        actor["role"],
        "SOP_APPROVE",
        "sop_document",
        record_id,
        site_id=site_id,
    )
    return {"record_id": record_id, "approval_status": "APPROVED"}


def sop_list(conn, site_id, approved_only=False):
    sql = "SELECT * FROM sop_documents WHERE site_id=:p0"
    if approved_only:
        sql += " AND approval_status='APPROVED'"
    sql += " ORDER BY document_id, version"
    return [dict(r) for r in conn.execute(sql, (site_id,)).fetchall()]


def shelving_request(conn, site_id, actor, payload, max_duration_minutes):
    sid = str(uuid.uuid4())
    now = _now()
    duration = validate_duration(payload["duration_minutes"], max_duration_minutes)
    starts = now
    expires = expiry_for(starts, duration)
    # repeated shelving detection
    history_rows = conn.execute(
        "SELECT tag_name FROM alarm_shelvings WHERE site_id=:p0", (site_id,)
    ).fetchall()
    history = [{"tag_name": r["tag_name"]} for r in history_rows]
    review_note = None
    if needs_review(history, payload["tag_name"]):
        review_note = "Repeated shelving detected; supervisor review required."
    conn.execute(
        """INSERT INTO alarm_shelvings
        (shelving_id,site_id,tag_name,reason,requested_by,status,starts_at,expires_at,
         max_duration_minutes,maintenance_ref,incident_id,review_history,created_at)
        VALUES (:p0,:p1,:p2,:p3,:p4,'PENDING',:p5,:p6,:p7,:p8,:p9,:p10,:p11)""",
        (
            sid,
            site_id,
            payload["tag_name"],
            payload["reason"],
            actor["username"],
            starts.isoformat(),
            expires.isoformat(),
            duration,
            payload.get("maintenance_ref"),
            payload.get("incident_id"),
            json.dumps(
                [build_review_entry(actor["username"], "REQUESTED", review_note, now)]
            ),
            now.isoformat(),
        ),
    )
    record_audit(
        conn,
        actor["username"],
        actor["role"],
        "SHELVING_REQUEST",
        "alarm_shelving",
        sid,
        {"tag_name": payload["tag_name"], "duration": duration},
        site_id=site_id,
    )
    return {
        "shelving_id": sid,
        "status": "PENDING",
        "expires_at": expires.isoformat(),
        "repeated": needs_review(history, payload["tag_name"]),
    }


def shelving_approve(conn, site_id, actor, shelving_id):
    conn.execute(
        """UPDATE alarm_shelvings SET status='ACTIVE', approved_by=:p0 WHERE site_id=:p1 AND shelving_id=:p2 AND status='PENDING'""",
        (actor["username"], site_id, shelving_id),
    )
    row = conn.execute(
        "SELECT * FROM alarm_shelvings WHERE site_id=:p0 AND shelving_id=:p1",
        (site_id, shelving_id),
    ).fetchone()
    if row:
        hist = list(row["review_history"] or [])
        hist.append(build_review_entry(actor["username"], "APPROVED", None, _now()))
        conn.execute(
            "UPDATE alarm_shelvings SET review_history=:p0 WHERE site_id=:p1 AND shelving_id=:p2",
            (json.dumps(hist), site_id, shelving_id),
        )
    record_audit(
        conn,
        actor["username"],
        actor["role"],
        "SHELVING_APPROVE",
        "alarm_shelving",
        shelving_id,
        site_id=site_id,
    )
    return {"shelving_id": shelving_id, "status": "ACTIVE"}


def shelving_revoke(conn, site_id, actor, shelving_id, reason=None):
    now = _now()
    conn.execute(
        """UPDATE alarm_shelvings SET status='REVOKED', revoked_by=:p0, revoked_at=:p1 WHERE site_id=:p2 AND shelving_id=:p3""",
        (actor["username"], now.isoformat(), site_id, shelving_id),
    )
    row = conn.execute(
        "SELECT review_history FROM alarm_shelvings WHERE site_id=:p0 AND shelving_id=:p1",
        (site_id, shelving_id),
    ).fetchone()
    if row:
        hist = list(row["review_history"] or [])
        hist.append(build_review_entry(actor["username"], "REVOKED", reason, now))
        conn.execute(
            "UPDATE alarm_shelvings SET review_history=:p0 WHERE site_id=:p1 AND shelving_id=:p2",
            (json.dumps(hist), site_id, shelving_id),
        )
    record_audit(
        conn,
        actor["username"],
        actor["role"],
        "SHELVING_REVOKE",
        "alarm_shelving",
        shelving_id,
        {"reason": reason},
        site_id=site_id,
    )
    return {"shelving_id": shelving_id, "status": "REVOKED"}


def expire_overdue(conn, site_id, now=None):
    now = now or _now()
    rows = conn.execute(
        "SELECT shelving_id, expires_at FROM alarm_shelvings WHERE site_id=:p0 AND status IN ('PENDING','APPROVED','ACTIVE')",
        (site_id,),
    ).fetchall()
    expired = []
    for r in rows:
        if is_expired({"status": "ACTIVE", "expires_at": r["expires_at"]}, now):
            conn.execute(
                "UPDATE alarm_shelvings SET status='EXPIRED', expired_at=:p0 WHERE site_id=:p1 AND shelving_id=:p2",
                (now.isoformat(), site_id, r["shelving_id"]),
            )
            expired.append(r["shelving_id"])
    return expired


def shelving_list(conn, site_id, status=None):
    sql = "SELECT * FROM alarm_shelvings WHERE site_id=:p0"
    params = [site_id]
    if status:
        sql += " AND status=:p1"
        params.append(status)
    sql += " ORDER BY created_at DESC"
    return [dict(r) for r in conn.execute(sql, tuple(params)).fetchall()]


def change_proposal_create(conn, site_id, actor, payload):
    pid = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO alarm_change_proposals
        (proposal_id,site_id,tag_name,title,technical_reason,current_config,proposed_config,evidence,
         consequence_assessment,safety_review,process_review,status,submitted_by,reviewers,created_at)
        VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,:p7,:p8,:p9,:p10,'SUBMITTED',:p11,'[]',:p12)""",
        (
            pid,
            site_id,
            payload["tag_name"],
            payload["title"],
            payload["technical_reason"],
            json.dumps(payload.get("current_config", {})),
            json.dumps(payload.get("proposed_config", {})),
            json.dumps(payload.get("evidence", {})),
            payload.get("consequence_assessment"),
            payload.get("safety_review"),
            payload.get("process_review"),
            actor["username"],
            _now().isoformat(),
        ),
    )
    record_audit(
        conn,
        actor["username"],
        actor["role"],
        "CHANGE_PROPOSAL_CREATE",
        "alarm_change_proposal",
        pid,
        {"tag_name": payload["tag_name"]},
        site_id=site_id,
    )
    return {"proposal_id": pid, "status": "SUBMITTED"}


def change_proposal_decide(conn, site_id, actor, proposal_id, status, note=None):
    if status not in {"APPROVED", "REJECTED", "IMPLEMENTED", "VERIFIED"}:
        raise ValueError("invalid status")
    now = _now()
    conn.execute(
        "UPDATE alarm_change_proposals SET status=:p0, decided_at=:p1, verification_record=COALESCE(:p2, verification_record) WHERE site_id=:p3 AND proposal_id=:p4",
        (status, now.isoformat(), note, site_id, proposal_id),
    )
    record_audit(
        conn,
        actor["username"],
        actor["role"],
        "CHANGE_PROPOSAL_DECIDE",
        "alarm_change_proposal",
        proposal_id,
        {"status": status},
        site_id=site_id,
    )
    return {"proposal_id": proposal_id, "status": status}


def notification_route_create(conn, site_id, actor, payload):
    rid = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO notification_routes (route_id,site_id,category,role_name,area,shift_name,active,created_by,created_at)
           VALUES (:p0,:p1,:p2,:p3,:p4,:p5,1,:p6,:p7)""",
        (
            rid,
            site_id,
            payload["category"],
            payload.get("role_name"),
            payload.get("area"),
            payload.get("shift_name"),
            actor["username"],
            _now().isoformat(),
        ),
    )
    return {"route_id": rid}


def notification_enqueue(conn, site_id, category, entity_id, recipient, route_id=None):
    from backend.services.notifications import dedupe_key

    key = dedupe_key(category, entity_id, recipient)
    existing = conn.execute(
        "SELECT 1 FROM notification_deliveries WHERE site_id=:p0 AND dedupe_key=:p1",
        (site_id, key),
    ).fetchone()
    if existing:
        return {"status": "DEDUPED", "dedupe_key": key}
    did = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO notification_deliveries (delivery_id,site_id,category,dedupe_key,recipient,route_id,status,created_at)
           VALUES (:p0,:p1,:p2,:p3,:p4,:p5,'PENDING',:p6)""",
        (did, site_id, category, key, recipient, route_id, _now().isoformat()),
    )
    return {"delivery_id": did, "status": "PENDING"}


def connector_upsert(conn, site_id, actor, payload):
    cid = payload.get("connector_id") or str(uuid.uuid4())
    conn.execute(
        """INSERT INTO connector_configs (connector_id,site_id,kind,name,config,read_only,enabled,created_by,created_at)
           VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,:p7,:p8)
           ON CONFLICT(connector_id) DO UPDATE SET name=excluded.name,config=excluded.config,enabled=excluded.enabled""",
        (
            cid,
            site_id,
            payload["kind"],
            payload["name"],
            json.dumps(payload.get("config", {})),
            bool(payload.get("read_only", True)),
            bool(payload.get("enabled", False)),
            actor["username"],
            _now().isoformat(),
        ),
    )
    record_audit(
        conn,
        actor["username"],
        actor["role"],
        "CONNECTOR_UPSERT",
        "connector",
        cid,
        {"kind": payload["kind"]},
        site_id=site_id,
    )
    return {"connector_id": cid}


def connector_health_update(conn, site_id, connector_id, health):
    conn.execute(
        "UPDATE connector_configs SET last_health=:p0, last_checked_at=:p1 WHERE site_id=:p2 AND connector_id=:p3",
        (json.dumps(health), _now().isoformat(), site_id, connector_id),
    )


def correlation_review_create(conn, site_id, actor, payload):
    rid = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO correlation_reviews (review_id,site_id,window_start,window_end,event_ids,notes,hypotheses,reviewer,created_at)
           VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,:p7,:p8)""",
        (
            rid,
            site_id,
            payload["window_start"],
            payload["window_end"],
            json.dumps(payload.get("event_ids", [])),
            payload.get("notes"),
            json.dumps(payload.get("hypotheses", {})),
            actor["username"],
            _now().isoformat(),
        ),
    )
    record_audit(
        conn,
        actor["username"],
        actor["role"],
        "CORRELATION_REVIEW",
        "correlation_review",
        rid,
        site_id=site_id,
    )
    return {"review_id": rid}
