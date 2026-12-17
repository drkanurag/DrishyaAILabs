"""Durable, site-scoped workbook queue; terminal jobs retain no workbook bytes."""

import json
import logging
import tempfile
import time
import uuid
from pathlib import Path

from backend.core.database import current_site, get_conn, record_audit
from backend.services.sagd_import import import_workbook

MAX_ATTEMPTS = 3
log = logging.getLogger(__name__)


def enqueue(path, actor, mode, version, replace):
    job_id = str(uuid.uuid4())
    with get_conn() as db:
        db.execute(
            """INSERT INTO sagd_import_jobs
               (job_id,site_id,user_id,mode,version,replace_existing,payload,status,available_at)
               VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,'QUEUED',:p7)""",
            (
                job_id,
                actor["site_id"],
                actor["user_id"],
                mode,
                version,
                replace,
                Path(path).read_bytes(),
                int(time.time()),
            ),
        )
    return {"job_id": job_id, "status": "QUEUED"}


def status(db, site, job_id):
    record = db.execute(
        """SELECT job_id, status, attempts, result, last_error, error_history
           FROM sagd_import_jobs WHERE site_id=:p0 AND job_id=:p1""",
        (site, job_id),
    ).fetchone()
    if record:
        row = dict(record)
        row["result"] = json.loads(row["result"]) if row["result"] else None
        row["error_history"] = json.loads(row["error_history"])
        return row
    return None


def sweep():
    with get_conn(site_directory=True) as db:
        sites = db.execute("SELECT site_id FROM sites").fetchall()
    for row in sites:
        site = row["site_id"]
        token = current_site.set(site)
        try:
            with get_conn() as db:
                jobs = db.execute(
                    """SELECT job_id FROM sagd_import_jobs WHERE site_id=:p0
                       AND ((status='QUEUED' AND available_at<=:p1)
                            OR (status='RUNNING' AND lease_until<=:p1))
                       ORDER BY available_at,job_id LIMIT 2""",
                    (site, int(time.time())),
                ).fetchall()
            for job in jobs:
                run(job["job_id"], site)
        finally:
            current_site.reset(token)


def run(job_id, site):
    claim, now = str(uuid.uuid4()), int(time.time())
    with get_conn() as db:
        job = db.execute(
            """UPDATE sagd_import_jobs SET status='RUNNING', claim=:p0, lease_until=:p1,
               attempts=attempts+1 WHERE site_id=:p2 AND job_id=:p3
               AND ((status='QUEUED' AND available_at<=:p4)
                    OR (status='RUNNING' AND lease_until<=:p4))
               RETURNING user_id,mode,version,replace_existing,payload,attempts,error_history""",
            (claim, now + 600, site, job_id, now),
        ).fetchone()
        if not job:
            return
    try:
        if job["attempts"] > MAX_ATTEMPTS:
            raise PermissionError("attempts exhausted")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "workbook.xlsx"
            path.write_bytes(job["payload"])
            with get_conn() as db:
                # Lock and verify the lease before any dataset write: a stale
                # worker must never publish a revision or clear another claim.
                fenced = db.execute(
                    """UPDATE sagd_import_jobs SET lease_until=:p0 WHERE site_id=:p1
                       AND job_id=:p2 AND claim=:p3 AND status='RUNNING'""",
                    (int(time.time()) + 600, site, job_id, claim),
                )
                if not fenced.rowcount:
                    return
                user = db.execute(
                    """SELECT u.username FROM users u JOIN memberships m ON m.user_id=u.user_id
                       WHERE u.user_id=:p0 AND m.site_id=:p1 AND m.role_name='admin' AND u.is_active=1""",
                    (job["user_id"], site),
                ).fetchone()
                if not user:
                    raise PermissionError("admin authorization revoked")
                result = import_workbook(
                    db,
                    path,
                    site,
                    user["username"],
                    version=job["version"],
                    replace=job["replace_existing"],
                    dry_run=job["mode"] == "dry_run",
                )
                record_audit(
                    db,
                    user["username"],
                    "admin",
                    "VALIDATE_SAGD_DATASET"
                    if job["mode"] == "dry_run"
                    else "IMPORT_SAGD_DATASET",
                    "dataset",
                    result.get("import_id", job_id),
                    {"job_id": job_id, "status": result["status"]},
                )
                db.execute(
                    """UPDATE sagd_import_jobs SET status='COMPLETED', result=:p0,
                       payload=NULL, lease_until=NULL, claim=NULL
                       WHERE site_id=:p1 AND job_id=:p2 AND claim=:p3""",
                    (json.dumps(result, default=str), site, job_id, claim),
                )
    except Exception as exc:
        # The failed import transaction rolled back. Persist only a safe,
        # bounded reason in a fresh transaction.
        invalid = isinstance(exc, (ValueError, PermissionError))
        terminal = invalid or job["attempts"] >= MAX_ATTEMPTS
        safe_error = "WORKBOOK_REJECTED" if invalid else "IMPORT_FAILED"
        history = json.loads(job["error_history"])
        history.append(
            {"attempt": job["attempts"], "at": int(time.time()), "code": safe_error}
        )
        log.warning("Workbook job %s failed (%s)", job_id, safe_error)
        with get_conn() as db:
            db.execute(
                """UPDATE sagd_import_jobs SET status=:p0, available_at=:p1,
                   last_error=:p2, error_history=:p3, lease_until=NULL, claim=NULL,
                   payload=CASE WHEN :p4 THEN NULL ELSE payload END
                   WHERE site_id=:p5 AND job_id=:p6 AND claim=:p7""",
                (
                    "FAILED" if terminal else "QUEUED",
                    int(time.time()) + 10 * job["attempts"],
                    safe_error,
                    json.dumps(history),
                    terminal,
                    site,
                    job_id,
                    claim,
                ),
            )
