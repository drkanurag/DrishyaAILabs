import json
import uuid
import time
from backend.core.database import current_site
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.app.config import settings
from backend.core.database import get_conn, record_audit
from backend.core.security import get_current_actor, permission
from backend.services.analytics import build_shift_report, policies
from backend.services.ingestion import notify

router = APIRouter(prefix="/api/v1", tags=["workspace"])


def audit(db, a, action, key):
    record_audit(db, a["username"], a["role"], action, "workspace", key)


@router.get("/notifications")
def notifications(
    actor=Depends(get_current_actor),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    with get_conn() as db:
        muted = json.loads(
            db.execute(
                "SELECT muted FROM users WHERE user_id=:p0", (actor["user_id"],)
            ).fetchone()["muted"]
        )
        placeholders = ",".join(f":p{i + 5}" for i in range(len(muted)))
        filter_muted = (
            f" AND (n.priority='CRITICAL' OR n.category NOT IN ({placeholders}))"
            if muted
            else ""
        )
        rows = db.execute(
            f"""SELECT n.*,r.user_id AS seen FROM notifications n LEFT JOIN notification_reads r ON n.notification_id=r.notification_id AND r.user_id=:p0
        WHERE n.site_id=:p1 AND (n.recipient_username IS NULL OR n.recipient_username=:p4) {filter_muted} ORDER BY n.created_at DESC,n.notification_id LIMIT :p2 OFFSET :p3""",
            (
                actor["user_id"],
                actor["site_id"],
                limit,
                offset,
                actor["username"],
                *muted,
            ),
        )
        return {
            "muted": muted,
            "items": [dict(r) for r in rows],
        }


@router.post("/preferences")
def preferences(muted: list[str], actor=Depends(get_current_actor)):
    if not set(muted) <= {
        "INCIDENT",
        "HANDOVER",
        "APPROVAL",
        "ALARM",
        "FLOOD",
        "CHATTERING",
    }:
        raise HTTPException(422, "Unknown category")
    with get_conn() as db:
        db.execute(
            "UPDATE users SET muted=:p0 WHERE user_id=:p1",
            (json.dumps(muted), actor["user_id"]),
        )
    return {"muted": muted}


@router.post("/notifications/{uid}/read")
def mark(uid: str, actor=Depends(get_current_actor)):
    with get_conn() as db:
        db.execute(
            """INSERT INTO notification_reads(notification_id,user_id) SELECT notification_id,:p0 FROM notifications WHERE site_id=:p1 AND notification_id=:p2 AND (recipient_username IS NULL OR recipient_username=:p3) ON CONFLICT DO NOTHING""",
            (actor["user_id"], actor["site_id"], uid, actor["username"]),
        )
    return {"status": "read"}


class Policy(BaseModel):
    console_id: str = Field(min_length=1, max_length=64)
    entry: int = Field(ge=2, le=10000)
    exit_count: int = Field(ge=1)


@router.get("/policies")
def get_policy(actor=Depends(permission("audit"))):
    return {"*": (10, 5), **policies(actor["site_id"])}


@router.post("/policies")
def update_policy(req: Policy, actor=Depends(permission("write:all"))):
    if req.exit_count >= req.entry:
        raise HTTPException(422, "Exit must be lower than entry")
    with get_conn() as db:
        db.execute(
            """INSERT INTO policies(site_id,console_id,entry,exit_count) VALUES(:p0,:p1,:p2,:p3)
        ON CONFLICT(site_id,console_id) DO UPDATE SET entry=excluded.entry,exit_count=excluded.exit_count""",
            (actor["site_id"], req.console_id, req.entry, req.exit_count),
        )
        audit(db, actor, "FLOOD_POLICY", req.console_id)
    return req


class Document(BaseModel):
    title: str = Field(min_length=3, max_length=150)
    content: str = Field(min_length=5, max_length=100000)
    asset_id: str | None = None


@router.post("/documents")
def add_document(req: Document, actor=Depends(permission("write:all"))):
    uid = str(uuid.uuid4())
    with get_conn() as db:
        if (
            req.asset_id
            and not db.execute(
                "SELECT 1 FROM assets WHERE site_id=:p0 AND asset_id=:p1",
                (actor["site_id"], req.asset_id),
            ).fetchone()
        ):
            raise HTTPException(404, "Asset unavailable")
        db.execute(
            "INSERT INTO document_sources VALUES (:p0,:p1,:p2,:p3,:p4,:p5)",
            (
                uid,
                actor["site_id"],
                req.title,
                req.asset_id,
                actor["username"],
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        db.executemany(
            "INSERT INTO document_chunks VALUES (:p0,:p1,:p2)",
            [
                (uid + "-" + str(i), uid, req.content[i : i + 600])
                for i in range(0, len(req.content), 550)
            ],
        )
        audit(db, actor, "APPROVED_DOCUMENT", uid)
    return {"document_id": uid}


class Site(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    code: str = Field(pattern="^[A-Za-z0-9_-]{2,60}$")


@router.post("/sites")
def add_site(req: Site, actor=Depends(permission("write:all"))):
    with get_conn(site_id=req.code) as db:
        inserted = db.execute(
            "INSERT INTO sites(site_id,name,environment,created_at) VALUES (:p0,:p1,:p2,:p3) ON CONFLICT DO NOTHING RETURNING site_id",
            (
                req.code,
                req.name,
                settings.ENVIRONMENT,
                datetime.now(timezone.utc).isoformat(),
            ),
        ).fetchone()
        if not inserted:
            raise HTTPException(409, "Site code already used")
        db.execute(
            "INSERT INTO memberships VALUES (:p0,:p1,'admin')",
            (actor["user_id"], req.code),
        )
        record_audit(
            db,
            actor["username"],
            actor["role"],
            "CREATE_SITE",
            "workspace",
            req.code,
            site_id=req.code,
        )
    return {"site_id": req.code}


@router.get("/handovers")
def list_reports(
    actor=Depends(get_current_actor),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    with get_conn() as db:
        return {
            "items": [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM shift_reports WHERE site_id=:p0 ORDER BY created_at DESC LIMIT :p1 OFFSET :p2",
                    (actor["site_id"], limit, offset),
                )
            ]
        }


@router.post("/handovers")
def save_report(hours: int = Query(8, ge=1, le=72), actor=Depends(get_current_actor)):
    return persist_report(actor, hours, str(uuid.uuid4()))


@router.post("/handovers/jobs", status_code=202)
def queue_report(
    tasks: BackgroundTasks,
    hours: int = Query(8, ge=1, le=72),
    actor=Depends(get_current_actor),
):
    uid = str(uuid.uuid4())
    with get_conn() as db:
        db.execute(
            "INSERT INTO refresh_jobs(job_id,site_id,status,created_at,user_id,hours) VALUES(:p0,:p1,'QUEUED',:p2,:p3,:p4)",
            (
                uid,
                actor["site_id"],
                datetime.now(timezone.utc).isoformat(),
                actor["user_id"],
                hours,
            ),
        )
        audit(db, actor, "QUEUE_HANDOVER", uid)
    if not settings.EXTERNAL_WORKER:
        tasks.add_task(run_report, uid, actor["site_id"])
    return {"job_id": uid}


@router.get("/handovers/jobs/{uid}")
def job_status(uid: str, actor=Depends(get_current_actor)):
    with get_conn() as db:
        row = db.execute(
            "SELECT status,created_at,attempts FROM refresh_jobs WHERE site_id=:p0 AND job_id=:p1",
            (actor["site_id"], uid),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Unknown report job")
        return dict(row)


def recover_reports():
    """Each ASGI worker can recover jobs abandoned by other workers."""
    with get_conn(site_directory=True) as db:
        sites = db.execute("SELECT site_id FROM sites").fetchall()
    now = int(time.time())
    for row in sites:
        site = row["site_id"]
        token = current_site.set(site)
        try:
            with get_conn() as db:
                jobs = db.execute(
                    """SELECT job_id FROM refresh_jobs WHERE site_id=:p0 AND
                       ((status='QUEUED' AND COALESCE(lease_until,0)<=:p1) OR
                        (status='RUNNING' AND lease_until<=:p1))
                       ORDER BY created_at LIMIT 5""",
                    (site, now),
                ).fetchall()
            for job in jobs:
                run_report(job["job_id"], site)
        finally:
            current_site.reset(token)


def run_report(uid, site):
    token = current_site.set(site)
    try:
        _run_report(uid, site)
    finally:
        current_site.reset(token)


def _run_report(uid, site):
    claim = str(uuid.uuid4())
    now = int(time.time())
    with get_conn() as db:
        job = db.execute(
            """UPDATE refresh_jobs SET status='RUNNING',lease_until=:p0,claim=:p1,attempts=attempts+1
            WHERE job_id=:p2 AND site_id=:p3 AND
                  ((status='QUEUED' AND COALESCE(lease_until,0)<=:p4) OR
                   (status='RUNNING' AND lease_until<=:p4))
            RETURNING user_id,site_id,hours,attempts""",
            (now + 300, claim, uid, site, now),
        ).fetchone()
        if not job:
            return
        user = db.execute(
            """SELECT u.username,m.role_name AS role FROM users u JOIN memberships m ON u.user_id=m.user_id
            WHERE u.user_id=:p0 AND m.site_id=:p1 AND u.is_active=1""",
            (job["user_id"], site),
        ).fetchone()
    actor = dict(user or {"username": "system", "role": "system"}, site_id=site)
    try:
        if not user or job["attempts"] > 3:
            raise RuntimeError("Expired job or membership")
        persist_report(actor, job["hours"], uid, claim)
    except Exception as exc:
        import logging

        logging.getLogger(__name__).error("Report generation failed for job %s", uid)
        with get_conn() as db:
            terminal = isinstance(exc, ValueError) or not user or job["attempts"] >= 3
            failed = db.execute(
                """UPDATE refresh_jobs SET status=:p0,claim=NULL,lease_until=:p1
                   WHERE job_id=:p2 AND site_id=:p3 AND claim=:p4 AND status='RUNNING'""",
                (
                    "FAILED" if terminal else "QUEUED",
                    int(time.time()) + 10 * job["attempts"],
                    uid,
                    site,
                    claim,
                ),
            )
            if failed.rowcount:
                audit(
                    db, actor, "HANDOVER_FAILED" if terminal else "HANDOVER_RETRY", uid
                )


def persist_report(actor, hours, uid, claim=None):
    site = actor["site_id"]
    report = build_shift_report(site, f"Last {hours} hours", hours)
    with get_conn() as db:
        if claim:
            updated = db.execute(
                """UPDATE refresh_jobs SET status='COMPLETED' WHERE job_id=:p0 AND site_id=:p1 AND claim=:p2 AND status='RUNNING'""",
                (uid, site, claim),
            )
            if not updated.rowcount:
                return
        report["pending_approvals"] = [
            dict(r)
            for r in db.execute(
                "SELECT tag_name,justification FROM rationalization_requests WHERE site_id=:p0 AND status='PENDING_REVIEW' LIMIT 50",
                (site,),
            )
        ]
        db.execute(
            "INSERT INTO shift_reports(report_id,site_id,shift_name,period_start,period_end,summary,generated_by,created_at) VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,:p7)",
            (
                uid,
                site,
                report["shift_name"],
                report["period_start"],
                report["period_end"],
                json.dumps(report),
                actor["username"],
                report["period_end"],
            ),
        )
        notify(db, site, "HANDOVER", "Handover awaiting review · " + actor["username"])
        audit(db, actor, "SAVE_HANDOVER", uid)
    return {"report_id": uid}


@router.post("/handovers/{uid}/approve")
def approve(uid: str, actor=Depends(permission("review"))):
    with get_conn() as db:
        changed = db.execute(
            "UPDATE shift_reports SET approved_by=:p0,approved_at=:p1 WHERE site_id=:p2 AND report_id=:p3 AND approved_by IS NULL AND generated_by<>:p0",
            (
                actor["username"],
                datetime.now(timezone.utc).isoformat(),
                actor["site_id"],
                uid,
            ),
        )
        if not changed.rowcount:
            raise HTTPException(
                409, "An independent reviewer and pending handover are required"
            )
        audit(db, actor, "APPROVE_HANDOVER", uid)
    return {"status": "approved"}


@router.get("/search")
def search(
    q: str = Query(min_length=2, max_length=80), actor=Depends(get_current_actor)
):
    term = q.strip().lower().replace("!", "!!").replace("%", "!%").replace("_", "!_")
    if len(term) < 2:
        return {"items": []}
    with get_conn() as db:
        rows = db.execute(
            """SELECT * FROM (
            SELECT 'equipment' AS kind, asset_id AS key_value, name AS label FROM assets
            WHERE site_id=:p0 AND lower(asset_id || ' ' || name) LIKE :p1 ESCAPE '!'
            UNION ALL
            SELECT 'incident',incident_id,title FROM incidents WHERE site_id=:p0 AND lower(title) LIKE :p1 ESCAPE '!'
            UNION ALL
            SELECT DISTINCT 'tag',tag_name,tag_name FROM alarm_events WHERE site_id=:p0 AND lower(tag_name) LIKE :p1 ESCAPE '!'
            ) results ORDER BY label LIMIT 12""",
            (actor["site_id"], "%" + term + "%"),
        )
        return {"items": [dict(r) for r in rows]}
