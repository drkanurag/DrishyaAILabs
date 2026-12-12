import json
import uuid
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
        rows = db.execute(
            """SELECT n.*,r.user_id AS seen FROM notifications n LEFT JOIN notification_reads r ON n.notification_id=r.notification_id AND r.user_id=:p0
        WHERE n.site_id=:p1 ORDER BY n.created_at DESC LIMIT :p2 OFFSET :p3""",
            (actor["user_id"], actor["site_id"], limit, offset),
        )
        return {
            "muted": muted,
            "items": [
                dict(r)
                for r in rows
                if r["priority"] == "CRITICAL" or r["category"] not in muted
            ],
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
            """INSERT INTO notification_reads(notification_id,user_id) SELECT notification_id,:p0 FROM notifications WHERE site_id=:p1 AND notification_id=:p2 ON CONFLICT DO NOTHING""",
            (actor["user_id"], actor["site_id"], uid),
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
    with get_conn() as db:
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
        audit(db, actor, "CREATE_SITE", req.code)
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
            "INSERT INTO refresh_jobs(job_id,site_id,status,created_at) VALUES(:p0,:p1,'QUEUED',:p2)",
            (uid, actor["site_id"], datetime.now(timezone.utc).isoformat()),
        )
        audit(db, actor, "QUEUE_HANDOVER", uid)
    tasks.add_task(run_report, actor, hours, uid)
    return {"job_id": uid}


@router.get("/handovers/jobs/{uid}")
def job_status(uid: str, actor=Depends(get_current_actor)):
    with get_conn() as db:
        row = db.execute(
            "SELECT status,created_at FROM refresh_jobs WHERE site_id=:p0 AND job_id=:p1",
            (actor["site_id"], uid),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Unknown report job")
        return dict(row)


def run_report(actor, hours, uid):
    with get_conn() as db:
        claimed = db.execute(
            "UPDATE refresh_jobs SET status='RUNNING' WHERE site_id=:p0 AND job_id=:p1 AND status='QUEUED'",
            (actor["site_id"], uid),
        )
        if not claimed.rowcount:
            return
    try:
        persist_report(actor, hours, uid, background=True)
    except Exception:
        import logging

        logging.getLogger(__name__).error("Report generation failed for job %s", uid)
        with get_conn() as db:
            db.execute(
                "UPDATE refresh_jobs SET status='FAILED' WHERE site_id=:p0 AND job_id=:p1",
                (actor["site_id"], uid),
            )
            audit(db, actor, "HANDOVER_FAILED", uid)


def persist_report(actor, hours, uid, background=False):
    site = actor["site_id"]
    report = build_shift_report(site, f"Last {hours} hours", hours)
    with get_conn() as db:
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
        if background:
            db.execute(
                "UPDATE refresh_jobs SET status='COMPLETED' WHERE job_id=:p0 AND site_id=:p1",
                (uid, site),
            )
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
