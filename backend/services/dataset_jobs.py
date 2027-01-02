"""Leased, site-scoped workbook import jobs."""

from __future__ import annotations

import json
import logging
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.exc import IntegrityError

from backend.core.database import Database, get_conn, record_audit
from backend.core.security import ROLE_PERMISSIONS
from backend.services.filenames import UNAVAILABLE
from backend.services.sagd_import import import_workbook


class IdempotencyConflictError(ValueError):
    """Raised when an idempotency key is reused with different content or options."""


class _PermanentAuthorizationError(PermissionError):
    """Raised when the importing user lost active status or site authorization."""


logger = logging.getLogger(__name__)
LEASE_SECONDS = 300
MAX_ATTEMPTS = 3


def _existing_idempotent_job(
    db: Database,
    site_id: str,
    user_id: str,
    idempotency_key: str,
    request_fingerprint: str | None,
) -> dict[str, Any] | None:
    existing = db.execute(
        """SELECT job_id, status, mode, progress, created_at, request_fingerprint
           FROM dataset_import_jobs
           WHERE site_id=:p0 AND user_id=:p1 AND idempotency_key=:p2""",
        (site_id, user_id, idempotency_key),
    ).fetchone()
    if existing is None:
        return None
    if (
        request_fingerprint is not None
        and existing["request_fingerprint"] != request_fingerprint
    ):
        raise IdempotencyConflictError(
            "Idempotency-Key was already used with different workbook content or options."
        )
    return {
        "job_id": existing["job_id"],
        "status": existing["status"],
        "mode": existing["mode"],
        "progress": int(existing["progress"] or 0),
        "created_at": str(existing["created_at"]),
        "idempotent_replay": True,
    }


def enqueue(
    db: Database,
    *,
    site_id: str,
    user_id: str,
    mode: str,
    version: str,
    replace_existing: bool,
    payload: bytes,
    source_filename: str | None = None,
    idempotency_key: str | None = None,
    request_fingerprint: str | None = None,
) -> dict[str, Any]:
    if mode not in {"dry_run", "apply"}:
        raise ValueError("Unsupported import job mode.")
    if not payload:
        raise ValueError("Workbook upload is empty.")
    if idempotency_key is not None:
        replayed = _existing_idempotent_job(
            db, site_id, user_id, idempotency_key, request_fingerprint
        )
        if replayed is not None:
            return replayed
    active = db.execute(
        "SELECT active_import_id FROM dataset_active WHERE site_id=:p0",
        (site_id,),
    ).fetchone()
    now = datetime.now(timezone.utc)
    job_id = str(uuid.uuid4())
    try:
        db.execute(
            """INSERT INTO dataset_import_jobs
               (job_id, site_id, user_id, mode, version, replace_existing,
                expected_active_revision, payload, source_filename,
                idempotency_key, request_fingerprint, status, attempts, progress,
                available_at, lease_until, claim, result, last_error, error_history,
                created_at, updated_at)
               VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6,:p7,:p8,:p9,:p10,'PENDING',0,0,
                       :p11,NULL,NULL,NULL,NULL,'[]',:p12,:p12)""",
            (
                job_id,
                site_id,
                user_id,
                mode,
                version,
                replace_existing,
                active["active_import_id"] if active else None,
                payload,
                source_filename,
                idempotency_key,
                request_fingerprint,
                int(now.timestamp()),
                now.isoformat(),
            ),
        )
    except IntegrityError:
        if idempotency_key is not None:
            replayed = _existing_idempotent_job(
                db, site_id, user_id, idempotency_key, request_fingerprint
            )
            if replayed is not None:
                return replayed
        raise
    return {
        "job_id": job_id,
        "status": "PENDING",
        "mode": mode,
        "progress": 0,
        "created_at": now.isoformat(),
        "idempotent_replay": False,
    }


def job_status(db: Database, site_id: str, job_id: str) -> dict[str, Any] | None:
    row = db.execute(
        """SELECT job_id, status, mode, version, replace_existing, attempts,
                  progress, result, last_error, created_at, updated_at
           FROM dataset_import_jobs WHERE site_id=:p0 AND job_id=:p1""",
        (site_id, job_id),
    ).fetchone()
    if row is None:
        return None
    result = dict(row)
    if result["result"]:
        result["result"] = json.loads(result["result"])
    return result


def job_history(db: Database, site_id: str, limit: int = 20) -> list[dict[str, Any]]:
    rows = db.execute(
        """SELECT job_id, status, mode, version, attempts, progress, result,
                  last_error, created_at, updated_at
           FROM dataset_import_jobs WHERE site_id=:p0
           ORDER BY created_at DESC LIMIT :p1""",
        (site_id, limit),
    ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        if item["result"]:
            item["result"] = json.loads(item["result"])
        items.append(item)
    return items


def sweep_expired_final_attempts(db: Database, site_id: str) -> int:
    """Atomically fail expired RUNNING jobs that have exhausted MAX_ATTEMPTS.

    Safe under concurrent sweeps: each transition is guarded by status='RUNNING',
    the prior claim token, and lease_until <= now, and records exactly one error
    row only when the conditional UPDATE wins.
    """
    now = datetime.now(timezone.utc)
    now_ts = int(now.timestamp())
    pg = db.conn.dialect.name == "postgresql"
    lock_clause = " FOR UPDATE SKIP LOCKED" if pg else ""
    safe_message = (
        "Import job lease expired on its final attempt. Review the source and retry, "
        "or contact the site administrator."
    )
    rows = db.execute(
        f"""SELECT job_id, attempts, claim, error_history
            FROM dataset_import_jobs
            WHERE site_id=:p0 AND status='RUNNING' AND attempts >= :p1
              AND lease_until IS NOT NULL AND lease_until <= :p2
            ORDER BY lease_until, job_id{lock_clause}""",
        (site_id, MAX_ATTEMPTS, now_ts),
    ).fetchall()
    swept = 0
    for row in rows:
        history = json.loads(row["error_history"] or "[]")
        history.append({"attempt": int(row["attempts"]), "error_type": "LeaseExpired"})
        updated = db.execute(
            """UPDATE dataset_import_jobs
               SET status='FAILED', progress=0, payload=NULL, claim=NULL,
                   lease_until=NULL, last_error=:p0, error_history=:p1, updated_at=:p2
               WHERE site_id=:p3 AND job_id=:p4 AND status='RUNNING'
                 AND attempts >= :p5 AND claim=:p6 AND lease_until <= :p7""",
            (
                safe_message,
                json.dumps(history),
                now.isoformat(),
                site_id,
                row["job_id"],
                MAX_ATTEMPTS,
                row["claim"],
                now_ts,
            ),
        )
        if updated.rowcount != 1:
            continue
        db.execute(
            """INSERT INTO dataset_import_errors
               (error_id, site_id, import_id, job_id, source_sheet,
                source_row_id, error_code, safe_message, created_at)
               VALUES (:p0,:p1,NULL,:p2,NULL,NULL,:p3,:p4,:p5)""",
            (
                str(uuid.uuid4()),
                site_id,
                row["job_id"],
                "WORKBOOK_IMPORT_LEASE_EXPIRED",
                safe_message,
                now.isoformat(),
            ),
        )
        swept += 1
    return swept


def _claim(db: Database, site_id: str, worker_id: str) -> dict[str, Any] | None:
    sweep_expired_final_attempts(db, site_id)
    now = int(datetime.now(timezone.utc).timestamp())
    claim = f"{worker_id}:{uuid.uuid4()}"
    pg = db.conn.dialect.name == "postgresql"
    lock_clause = " FOR UPDATE SKIP LOCKED" if pg else ""
    row = db.execute(
        f"""SELECT job_id, user_id, mode, version, replace_existing,
                   expected_active_revision, payload, source_filename, attempts
            FROM dataset_import_jobs
            WHERE site_id=:p0 AND attempts < :p1 AND
                  ((status='PENDING' AND available_at <= :p2)
                   OR (status='RUNNING' AND lease_until <= :p2))
            ORDER BY available_at, created_at, job_id
            LIMIT 1{lock_clause}""",
        (site_id, MAX_ATTEMPTS, now),
    ).fetchone()
    if row is None:
        return None
    updated = db.execute(
        """UPDATE dataset_import_jobs
           SET status='RUNNING', attempts=attempts+1, progress=5,
               claim=:p0, lease_until=:p1, updated_at=:p2
           WHERE site_id=:p3 AND job_id=:p4 AND attempts=:p5
             AND ((status='PENDING' AND available_at <= :p6)
                  OR (status='RUNNING' AND lease_until <= :p6))""",
        (
            claim,
            now + LEASE_SECONDS,
            datetime.now(timezone.utc).isoformat(),
            site_id,
            row["job_id"],
            row["attempts"],
            now,
        ),
    )
    if updated.rowcount != 1:
        return None
    result = dict(row)
    result.update({"claim": claim, "attempts": int(row["attempts"]) + 1})
    return result


def _authorize_importing_user(
    db: Database, site_id: str, user_id: str
) -> dict[str, Any]:
    row = db.execute(
        """SELECT u.user_id, u.username, u.is_active, m.role_name
           FROM users AS u
           JOIN memberships AS m ON m.user_id = u.user_id
           WHERE u.user_id = :p0 AND m.site_id = :p1""",
        (user_id, site_id),
    ).fetchone()
    if row is None or not bool(row["is_active"]):
        raise _PermanentAuthorizationError(
            "Importing user is no longer active or authorized for this site."
        )
    perms = ROLE_PERMISSIONS.get(row["role_name"], set())
    if "write:all" not in perms:
        raise _PermanentAuthorizationError(
            "Importing user no longer holds administrator permission for this site."
        )
    return dict(row)


def process_next(site_id: str, worker_id: str) -> bool:
    with get_conn(site_id=site_id) as db:
        job = _claim(db, site_id, worker_id)
    if job is None:
        return False

    fd, path = tempfile.mkstemp(prefix="drishya-sagd-", suffix=".xlsx")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(job["payload"])
        with get_conn(site_id=site_id) as db:
            user = _authorize_importing_user(db, site_id, job["user_id"])

            def update_progress(percent: int, *, separate: bool = False) -> None:
                updated_at = datetime.now(timezone.utc)
                params = (
                    percent,
                    int(updated_at.timestamp()) + LEASE_SECONDS,
                    updated_at.isoformat(),
                    site_id,
                    job["job_id"],
                    job["claim"],
                )
                if separate or db.conn.dialect.name == "postgresql":
                    with get_conn(site_id=site_id) as progress_db:
                        result = progress_db.execute(
                            """UPDATE dataset_import_jobs
                               SET progress=:p0, lease_until=:p1, updated_at=:p2
                               WHERE site_id=:p3 AND job_id=:p4 AND claim=:p5
                                 AND status='RUNNING'""",
                            params,
                        )
                else:
                    result = db.execute(
                        """UPDATE dataset_import_jobs
                           SET progress=:p0, lease_until=:p1, updated_at=:p2
                           WHERE site_id=:p3 AND job_id=:p4 AND claim=:p5
                             AND status='RUNNING'""",
                        params,
                    )
                if result.rowcount != 1:
                    raise RuntimeError("Import job lease was lost during processing.")

            summary = import_workbook(
                db,
                path,
                site_id,
                user["username"],
                version=job["version"],
                replace=bool(job["replace_existing"]),
                dry_run=job["mode"] == "dry_run",
                expected_active_revision=job["expected_active_revision"],
                check_active_revision=job["mode"] == "apply",
                progress_callback=update_progress,
                parse_progress_callback=lambda percent: update_progress(
                    percent, separate=True
                ),
                source_filename=job.get("source_filename") or UNAVAILABLE,
            )
            # Re-check authorization right before committing revision publication.
            _authorize_importing_user(db, site_id, job["user_id"])
            # Commit revision publication and job completion atomically behind
            # the active claim fence so a crash between them cannot leave an
            # orphaned published revision with a retryable job.
            result = db.execute(
                """UPDATE dataset_import_jobs
                   SET status='COMPLETED', progress=100, payload=NULL, claim=NULL,
                       lease_until=NULL, result=:p0, last_error=NULL, updated_at=:p1
                   WHERE site_id=:p2 AND job_id=:p3 AND claim=:p4 AND status='RUNNING'""",
                (
                    json.dumps(
                        summary, ensure_ascii=False, allow_nan=False, default=str
                    ),
                    datetime.now(timezone.utc).isoformat(),
                    site_id,
                    job["job_id"],
                    job["claim"],
                ),
            )
            if result.rowcount != 1:
                raise RuntimeError("Import job lease was lost before completion.")
    except _PermanentAuthorizationError as exc:
        logger.warning(
            "dataset_import_job_unauthorized",
            extra={
                "job_id": job["job_id"],
                "site_id": site_id,
                "error_type": type(exc).__name__,
            },
        )
        _fail_job(
            site_id,
            job,
            type(exc).__name__,
            permanent=True,
            error_code="WORKBOOK_IMPORT_UNAUTHORIZED",
            safe_message=(
                "Import job rejected because the requester is no longer active "
                "or authorized for this site."
            ),
            audit_action="REJECT_SAGD_DATASET_IMPORT_UNAUTHORIZED",
        )
    except Exception as exc:
        logger.error(
            "dataset_import_job_failed",
            extra={
                "job_id": job["job_id"],
                "site_id": site_id,
                "error_type": type(exc).__name__,
            },
        )
        _fail_job(site_id, job, type(exc).__name__)
    finally:
        Path(path).unlink(missing_ok=True)
    return True


def _fail_job(
    site_id: str,
    job: dict[str, Any],
    error_type: str,
    *,
    permanent: bool = False,
    error_code: str = "WORKBOOK_IMPORT_FAILED",
    safe_message: str = (
        "Workbook validation or import failed. Review the source and retry, "
        "or contact the site administrator."
    ),
    audit_action: str | None = None,
) -> None:
    now = datetime.now(timezone.utc)
    status = "FAILED" if (permanent or job["attempts"] >= MAX_ATTEMPTS) else "PENDING"
    with get_conn(site_id=site_id) as db:
        current = db.execute(
            """SELECT error_history FROM dataset_import_jobs
               WHERE site_id=:p0 AND job_id=:p1 AND claim=:p2""",
            (site_id, job["job_id"], job["claim"]),
        ).fetchone()
        if current is None:
            return
        history = json.loads(current["error_history"] or "[]")
        history.append({"attempt": job["attempts"], "error_type": error_type})
        updated = db.execute(
            """UPDATE dataset_import_jobs
               SET status=:p0, progress=0, payload=CASE WHEN :p0='FAILED' THEN NULL ELSE payload END,
                   claim=NULL, lease_until=NULL, available_at=:p1,
                   last_error=:p2, error_history=:p3, updated_at=:p4
               WHERE site_id=:p5 AND job_id=:p6 AND claim=:p7""",
            (
                status,
                int(now.timestamp()) + min(60 * job["attempts"], 300),
                safe_message,
                json.dumps(history),
                now.isoformat(),
                site_id,
                job["job_id"],
                job["claim"],
            ),
        )
        if updated.rowcount != 1:
            return
        if status == "FAILED":
            db.execute(
                """INSERT INTO dataset_import_errors
                   (error_id, site_id, import_id, job_id, source_sheet,
                    source_row_id, error_code, safe_message, created_at)
                   VALUES (:p0,:p1,NULL,:p2,NULL,NULL,:p3,:p4,:p5)""",
                (
                    str(uuid.uuid4()),
                    site_id,
                    job["job_id"],
                    error_code,
                    safe_message,
                    now.isoformat(),
                ),
            )
            if audit_action:
                record_audit(
                    db,
                    "system-worker",
                    "system",
                    audit_action,
                    "dataset",
                    job["job_id"],
                    {"site_id": site_id, "error_code": error_code},
                )
