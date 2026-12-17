"""Database helpers for the industrial governance tables."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from backend.core.database import record_audit
from backend.services.documents import is_approved, parse_timestamp
from backend.services.shelving import (
    build_review_entry,
    expiry_for,
    is_expired,
    needs_review,
    validate_duration,
)


def _now() -> datetime:
    return datetime.now(UTC)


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
    effective = (
        parse_timestamp(payload["effective_from"])
        if payload.get("effective_from")
        else None
    )
    expires = (
        parse_timestamp(payload["expires_at"]) if payload.get("expires_at") else None
    )
    if expires and expires <= (effective or _now()):
        raise ValueError("SOP expiry must follow its effective time")
    evidence = (payload.get("evidence_text") or "").strip()
    if not evidence:
        raise ValueError("approved storage requires SOP evidence text")
    conn.execute(
        """INSERT INTO sop_documents
        (record_id,site_id,document_id,title,doc_type,version,revision,approval_status,
         approved_by,approved_at,effective_from,expires_at,department,equipment_ids,tag_names,
         storage_ref,notes,created_by,created_at,evidence_text)
        VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,'DRAFT',NULL,NULL,:p7,:p8,:p9,:p10,:p11,:p12,:p13,:p14,:p15,:p16)""",
        (
            rid,
            site_id,
            payload["document_id"],
            payload["title"],
            payload["doc_type"],
            payload["version"],
            payload.get("revision"),
            effective.isoformat() if effective else None,
            expires.isoformat() if expires else None,
            payload.get("department"),
            json.dumps(payload.get("equipment_ids", [])),
            json.dumps(payload.get("tag_names", [])),
            None,
            payload.get("notes"),
            actor["username"],
            _now().isoformat(),
            evidence,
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
    result = conn.execute(
        """UPDATE sop_documents SET approval_status='APPROVED', approved_by=:p0, approved_at=:p1
           WHERE site_id=:p2 AND record_id=:p3 AND approval_status='DRAFT'
           AND created_by<>:p0 AND evidence_text IS NOT NULL
           AND (expires_at IS NULL OR expires_at>:p1)""",
        (actor["username"], _now().isoformat(), site_id, record_id),
    )
    if result.rowcount != 1:
        raise ValueError(
            "approval requires a current draft with evidence and an independent reviewer"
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
    rows = [dict(r) for r in conn.execute(sql, (site_id,)).fetchall()]
    return [r for r in rows if is_approved(r)] if approved_only else rows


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


def _json_value(value, default):
    return json.loads(value) if isinstance(value, str) else (value or default)


def _shelving_transition(conn, site_id, actor, shelving_id, action, reason=None):
    now = _now()
    row = conn.execute(
        "SELECT * FROM alarm_shelvings WHERE site_id=:p0 AND shelving_id=:p1",
        (site_id, shelving_id),
    ).fetchone()
    if not row:
        raise ValueError("shelving request not found")
    if is_expired(dict(row), now):
        raise ValueError("shelving request has expired")
    if action == "APPROVED":
        if row["status"] != "PENDING" or row["requested_by"] == actor["username"]:
            raise ValueError(
                "approval requires an independent reviewer and pending request"
            )
        status = "ACTIVE"
        fields = "approved_by=:p2"
    else:
        if row["status"] not in {"PENDING", "APPROVED", "ACTIVE"}:
            raise ValueError("shelving is not revocable")
        status = "REVOKED"
        fields = "revoked_by=:p2, revoked_at=:p7"
    history = _json_value(row["review_history"], [])
    history.append(build_review_entry(actor["username"], action, reason, now))
    query = (
        f"UPDATE alarm_shelvings SET status=:p3, {fields}, review_history=:p4 "
        "WHERE site_id=:p0 AND shelving_id=:p1 AND status=:p5 AND expires_at>:p6"
    )
    params = (
        site_id,
        shelving_id,
        actor["username"],
        status,
        json.dumps(history),
        row["status"],
        now.isoformat(),
    )
    if action != "APPROVED":
        params += (now.isoformat(),)
    if conn.execute(query, params).rowcount != 1:
        raise ValueError("shelving state changed or expired")
    record_audit(
        conn,
        actor["username"],
        actor["role"],
        "SHELVING_APPROVE" if action == "APPROVED" else "SHELVING_REVOKE",
        "alarm_shelving",
        shelving_id,
        {"reason": reason},
        site_id=site_id,
    )
    return {"shelving_id": shelving_id, "status": status}


def shelving_approve(conn, site_id, actor, shelving_id):
    return _shelving_transition(conn, site_id, actor, shelving_id, "APPROVED")


def shelving_revoke(conn, site_id, actor, shelving_id, reason=None):
    return _shelving_transition(conn, site_id, actor, shelving_id, "REVOKED", reason)


def expire_overdue(conn, site_id, now=None):
    now = now or _now()
    rows = conn.execute(
        """UPDATE alarm_shelvings SET status='EXPIRED', expired_at=:p0
           WHERE site_id=:p1 AND status IN ('PENDING','APPROVED','ACTIVE')
             AND expires_at<=:p0 RETURNING shelving_id""",
        (now.isoformat(), site_id),
    ).fetchall()
    return [r["shelving_id"] for r in rows]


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
    required = {
        "APPROVED": "SUBMITTED",
        "REJECTED": "SUBMITTED",
        "IMPLEMENTED": "APPROVED",
        "VERIFIED": "IMPLEMENTED",
    }
    if status not in required:
        raise ValueError("invalid status")
    row = conn.execute(
        "SELECT * FROM alarm_change_proposals WHERE site_id=:p0 AND proposal_id=:p1",
        (site_id, proposal_id),
    ).fetchone()
    if not row or row["status"] != required[status]:
        raise ValueError("proposal not found or state transition not allowed")
    note = (note or "").strip()
    if not note:
        raise ValueError("stage evidence or decision rationale is required")
    reviewers = _json_value(row["reviewers"], [])
    name = actor["username"]
    implementers = {
        r.get("actor")
        for r in reviewers
        if isinstance(r, dict) and r.get("action") == "IMPLEMENTED"
    }
    if status in {"APPROVED", "REJECTED", "VERIFIED"} and (
        name == row["submitted_by"] or name in implementers
    ):
        raise ValueError("review must be independent")
    if status == "APPROVED" and (
        not _json_value(row["evidence"], {})
        or not _json_value(row["proposed_config"], {})
        or any(
            not (row[field] or "").strip()
            for field in ("consequence_assessment", "safety_review", "process_review")
        )
    ):
        raise ValueError(
            "approval requires evidence, configuration and all assessments"
        )
    if status == "VERIFIED" and not row["implementation_record"]:
        raise ValueError("verification requires recorded implementation evidence")
    now = _now()
    reviewers.append(build_review_entry(name, status, note, now))
    result = conn.execute(
        """UPDATE alarm_change_proposals SET status=:p0, decided_at=:p1, reviewers=:p2,
           implementation_record=CASE WHEN :p0='IMPLEMENTED' THEN :p3 ELSE implementation_record END,
           verification_record=CASE WHEN :p0='VERIFIED' THEN :p3 ELSE verification_record END
           WHERE site_id=:p4 AND proposal_id=:p5 AND status=:p6""",
        (
            status,
            now.isoformat(),
            json.dumps(reviewers),
            note,
            site_id,
            proposal_id,
            row["status"],
        ),
    )
    if result.rowcount != 1:
        raise ValueError("proposal state changed")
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
    if payload.get("area") or payload.get("shift_name"):
        raise ValueError("area and shift routes require trusted recipient assignments")
    conn.execute(
        """INSERT INTO notification_routes (route_id,site_id,category,role_name,area,shift_name,active,created_by,created_at)
           VALUES (:p0,:p1,:p2,:p3,:p4,:p5,TRUE,:p6,:p7)""",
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


def notification_enqueue(
    conn,
    site_id,
    category,
    entity_id,
    recipient,
    route_id=None,
    *,
    inbox_category,
    priority,
    message,
    resource_type=None,
    resource_id=None,
    role_name=None,
    legacy_route_fallback=False,
    actor=None,
):
    from backend.services.notifications import dedupe_key

    if not message or not message.strip():
        raise ValueError("notification message is required")
    from backend.services.notifications import route as match_routes

    configured = conn.execute(
        """SELECT * FROM notification_routes WHERE site_id=:p0
           AND category=:p1 AND active=TRUE ORDER BY route_id""",
        (site_id, category),
    ).fetchall()
    configured = [dict(row) for row in configured]
    unsupported = [
        row for row in configured if row.get("area") or row.get("shift_name")
    ]
    routable = [row for row in configured if row not in unsupported]
    matches = match_routes(category, routable, role=role_name)
    if route_id:
        selected = next((row for row in matches if row["route_id"] == route_id), None)
        if not selected:
            raise ValueError("recipient does not match an active site/category route")
        if selected["area"] or selected["shift_name"]:
            raise ValueError(
                "area and shift routing require trusted recipient assignments"
            )
    elif routable:
        if not matches:
            if not (legacy_route_fallback and unsupported):
                raise ValueError(
                    "recipient does not match an active site/category route"
                )
        else:
            selected = matches[0]
            route_id = selected["route_id"]
    elif unsupported and not legacy_route_fallback:
        raise ValueError("recipient does not match an active site/category route")
    key = dedupe_key(category, entity_id, recipient)
    did = str(uuid.uuid4())
    row = conn.execute(
        """INSERT INTO notification_deliveries
           (delivery_id,site_id,category,inbox_category,priority,message,resource_type,
            resource_id,dedupe_key,recipient,route_id,status,attempts,created_at)
           VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,:p7,:p8,:p9,:p10,'PENDING',0,:p11)
           ON CONFLICT(site_id,dedupe_key) DO NOTHING RETURNING delivery_id""",
        (
            did,
            site_id,
            category,
            inbox_category,
            priority,
            message,
            resource_type,
            resource_id,
            key,
            recipient,
            route_id,
            _now().isoformat(),
        ),
    ).fetchone()
    if not row:
        return {"status": "DEDUPED", "dedupe_key": key}
    record_audit(
        conn,
        actor["username"] if actor else "system",
        actor["role"] if actor else "system",
        "NOTIFICATION_ENQUEUED",
        "notification_delivery",
        did,
        {"attempt": 0},
        site_id,
    )
    return {"delivery_id": did, "status": "PENDING"}


def connector_upsert(conn, site_id, actor, payload):
    from backend.services.connectors import connector_config

    cfg = connector_config(payload.get("config", {}))
    if payload.get("read_only", True) is not True:
        raise ValueError("Connectors must be read-only")
    cid = payload.get("connector_id") or str(uuid.uuid4())
    result = conn.execute(
        """INSERT INTO connector_configs (connector_id,site_id,kind,name,config,read_only,enabled,created_by,created_at)
           VALUES (:p0,:p1,:p2,:p3,:p4,TRUE,:p5,:p6,:p7)
           ON CONFLICT(connector_id) DO UPDATE SET name=excluded.name,config=excluded.config,
               enabled=excluded.enabled,read_only=TRUE,last_health='{}',last_checked_at=NULL
           WHERE connector_configs.site_id=excluded.site_id
               AND connector_configs.kind=excluded.kind
           RETURNING connector_id""",
        (
            cid,
            site_id,
            payload["kind"],
            payload["name"],
            json.dumps(cfg),
            bool(payload.get("enabled", False)),
            actor["username"],
            _now().isoformat(),
        ),
    ).fetchone()
    if result is None:
        raise LookupError("Connector cannot be updated in this site and kind")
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


def connector_health_update(conn, site_id, connector_id):
    # There is no approved server-side adapter registry in this deployment.
    # Never mark a client-selected connection healthy or probe a supplied URL.
    health = {
        "ok": False,
        "status": "UNVERIFIED",
        "message": "No approved server-side health adapter is configured",
    }
    row = conn.execute(
        """UPDATE connector_configs SET last_health=:p0, last_checked_at=:p1
           WHERE site_id=:p2 AND connector_id=:p3 AND read_only=TRUE
           RETURNING connector_id""",
        (json.dumps(health), _now().isoformat(), site_id, connector_id),
    ).fetchone()
    if row is None:
        raise LookupError("Read-only connector not found")
    return health


def correlation_review_create(conn, site_id, actor, payload):
    from backend.services.correlation import (
        evidence_groups,
        load_evidence,
        verified_timestamp,
    )

    start = verified_timestamp(payload["window_start"])
    end = verified_timestamp(payload["window_end"])
    if start >= end:
        raise ValueError("Invalid correlation review window")
    events, relationships = load_evidence(conn, site_id, payload.get("event_ids", []))
    if any(not (start <= event.occurred_at <= end) for event in events):
        raise ValueError("All evidence events must fall within the review window")
    hypotheses = evidence_groups(events, relationships, 10)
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
            json.dumps(hypotheses, default=str),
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
