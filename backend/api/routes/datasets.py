"""Dataset status and the administrator workbook import."""

from __future__ import annotations

import os
import zipfile

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from backend.app.config import settings
from backend.core.database import get_conn, record_audit
from backend.core.security import get_current_actor, permission
from backend.services import dataset_jobs
from backend.services.sagd_import import (
    activate_revision,
    dataset_status,
    import_history,
)

router = APIRouter(prefix="/api/v1/datasets", tags=["datasets"])

REQUIRED_SHEETS = {
    "xl/workbook.xml",
    "xl/sharedStrings.xml",
}
MAX_UNCOMPRESSED = 400 * 1024 * 1024


def _audit(db, actor, action, resource, details=None):
    record_audit(
        db,
        actor["username"],
        actor["role"],
        action,
        "dataset",
        resource,
        details,
    )


@router.get("/status")
def status(actor=Depends(get_current_actor)):
    with get_conn() as db:
        data = dataset_status(db, actor["site_id"])
    return data


@router.get("/imports")
def imports(
    actor=Depends(get_current_actor),
    limit: int = Query(20, ge=1, le=100),
):
    with get_conn() as db:
        return {"items": import_history(db, actor["site_id"], limit)}


def _check_archive(path: str) -> None:
    """Reject a file that is not a small, valid XLSX archive."""
    if not zipfile.is_zipfile(path):
        raise HTTPException(422, "The file is not a valid XLSX workbook")
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        if not REQUIRED_SHEETS <= names:
            raise HTTPException(422, "The workbook is missing required sheets")
        if sum(info.file_size for info in archive.infolist()) > MAX_UNCOMPRESSED:
            raise HTTPException(413, "The workbook expands beyond the limit")


@router.post("/imports", status_code=202)
async def upload(
    request: Request,
    mode: str = Query("dry_run", pattern="^(dry_run|apply)$"),
    version: str = Query("v1", max_length=64),
    replace: bool = Query(False),
    actor=Depends(permission("write:all")),
):
    path = getattr(request.state, "upload_path", None)
    if not path or not os.path.isfile(path):
        raise HTTPException(400, "Upload an XLSX workbook as the request body")
    if os.path.getsize(path) > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Payload too large")
    _check_archive(path)
    return await run_in_threadpool(
        dataset_jobs.enqueue, path, actor, mode, version, replace
    )


@router.get("/imports/jobs")
def import_jobs(
    limit: int = Query(20, ge=1, le=100), actor=Depends(permission("write:all"))
):
    with get_conn() as db:
        rows = db.execute(
            """SELECT job_id, status, attempts, mode, version, last_error
               FROM sagd_import_jobs WHERE site_id=:p0
               ORDER BY available_at DESC, job_id DESC LIMIT :p1""",
            (actor["site_id"], limit),
        ).fetchall()
    return {"items": [dict(row) for row in rows]}


@router.get("/imports/jobs/{job_id}")
def import_job(job_id: str, actor=Depends(permission("write:all"))):
    with get_conn() as db:
        row = dataset_jobs.status(db, actor["site_id"], job_id)
    if not row:
        raise HTTPException(404, "Unknown import job")
    return row


@router.post("/revisions/{import_id}/activate")
def activate(import_id: str, actor=Depends(permission("write:all"))):
    with get_conn() as db:
        try:
            activate_revision(db, actor["site_id"], import_id)
        except LookupError as exc:
            raise HTTPException(404, "Unknown dataset revision") from exc
        _audit(db, actor, "ACTIVATE_DATASET_REVISION", import_id)
    return {"active_import_id": import_id}
