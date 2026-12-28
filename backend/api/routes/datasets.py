"""Dataset status and the administrator workbook import."""

from __future__ import annotations

import hashlib
import json
import re
import zipfile
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.app.config import settings
from backend.core.database import get_conn, record_audit
from backend.core.security import get_current_actor, permission
from backend.services.dataset_jobs import (
    IdempotencyConflictError,
    enqueue,
    job_history,
    job_status,
)
from backend.services.filenames import safe_source_name
from backend.services.sagd_import import (
    activate_revision,
    dataset_status,
    import_history,
)

router = APIRouter(prefix="/api/v1/datasets", tags=["datasets"])
_IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
MAX_ARCHIVE_MEMBERS = 1000


class ActivateRevisionRequest(BaseModel):
    expected_active_revision: str | None = None
    reason: str = Field(min_length=10, max_length=500)


REQUIRED_ARCHIVE_FILES = {
    "[Content_Types].xml",
    "xl/workbook.xml",
}
MAX_UNCOMPRESSED = 400 * 1024 * 1024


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
        return {
            "items": import_history(db, actor["site_id"], limit),
            "jobs": job_history(db, actor["site_id"], limit),
        }


@router.get("/imports/{job_id}")
def import_job(job_id: str, actor=Depends(get_current_actor)):
    with get_conn() as db:
        job = job_status(db, actor["site_id"], job_id)
    if job is None:
        raise HTTPException(404, "Import job not found")
    return job


def _check_archive(path: str) -> None:
    """Reject a file that is not a small, valid XLSX archive."""
    if not zipfile.is_zipfile(path):
        raise HTTPException(422, "The file is not a valid XLSX workbook")
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ARCHIVE_MEMBERS:
                raise HTTPException(422, "The workbook archive has too many entries")
            names_list = [info.filename for info in infos]
            names = set(names_list)
            if len(names) != len(names_list):
                raise HTTPException(
                    422, "The workbook archive contains duplicate entries"
                )
            if not REQUIRED_ARCHIVE_FILES <= names or not any(
                name.startswith("xl/worksheets/") and name.endswith(".xml")
                for name in names
            ):
                raise HTTPException(422, "The workbook is missing required XLSX parts")
            if sum(info.file_size for info in infos) > MAX_UNCOMPRESSED:
                raise HTTPException(413, "The workbook expands beyond the limit")
            if archive.testzip() is not None:
                raise HTTPException(422, "The workbook archive is corrupted")
    except zipfile.BadZipFile as exc:
        raise HTTPException(422, "The file is not a valid XLSX workbook") from exc


def queue_import(
    actor: dict,
    mode: str,
    version: str,
    replace: bool,
    payload: bytes,
    filename: str | None,
    idempotency_key: str | None = None,
) -> dict:
    """Persist the queued import job and its audit row in one site-scoped transaction."""
    file_sha256 = hashlib.sha256(payload).hexdigest()
    fingerprint = hashlib.sha256(
        json.dumps(
            [mode, version, bool(replace), file_sha256], separators=(",", ":")
        ).encode("utf-8")
    ).hexdigest()
    with get_conn(site_id=actor["site_id"]) as db:
        try:
            job = enqueue(
                db,
                site_id=actor["site_id"],
                user_id=actor["user_id"],
                mode=mode,
                version=version,
                replace_existing=replace,
                payload=payload,
                source_filename=safe_source_name(filename),
                idempotency_key=idempotency_key,
                request_fingerprint=fingerprint,
            )
        except IdempotencyConflictError as exc:
            raise HTTPException(409, str(exc)) from exc
        if not job.get("idempotent_replay"):
            record_audit(
                db,
                actor["username"],
                actor["role"],
                "QUEUE_SAGD_DATASET_IMPORT",
                "dataset",
                job["job_id"],
                {"mode": mode, "version": version},
            )
    return job


@router.post("/revisions/{revision_id}/activate")
def activate_dataset_revision(
    revision_id: str,
    body: ActivateRevisionRequest,
    actor=Depends(permission("write:all")),
):
    """Explicit administrator compare-and-swap switch/rollback to a sealed revision."""
    with get_conn(site_id=actor["site_id"]) as db:
        try:
            activate_revision(
                db,
                actor["site_id"],
                revision_id,
                expected_active_revision=body.expected_active_revision,
            )
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        record_audit(
            db,
            actor["username"],
            actor["role"],
            "ACTIVATE_SAGD_DATASET_REVISION",
            "dataset",
            revision_id,
            {
                "previous_active_revision": body.expected_active_revision,
                "new_active_revision": revision_id,
                "reason": body.reason,
            },
        )
    return {
        "site_id": actor["site_id"],
        "active_revision_id": revision_id,
        "previous_active_revision": body.expected_active_revision,
    }


@router.post("/imports", status_code=202)
async def upload(
    request: Request,
    mode: str = Query("dry_run", pattern="^(dry_run|apply)$"),
    version: str = Query("v1", max_length=64),
    replace: bool = Query(False),
    filename: str | None = Query(None, max_length=255),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor=Depends(permission("write:all")),
):
    cleaned_key = idempotency_key.strip() if idempotency_key is not None else None
    if cleaned_key is not None and not _IDEMPOTENCY_RE.fullmatch(cleaned_key):
        raise HTTPException(422, "Invalid Idempotency-Key header")
    path = getattr(request.state, "upload_path", None)
    if not path or not Path(path).is_file():
        raise HTTPException(400, "Upload an XLSX workbook as the request body")
    try:
        if Path(path).stat().st_size > settings.MAX_UPLOAD_BYTES:
            raise HTTPException(413, "Payload too large")
        await run_in_threadpool(_check_archive, path)
        payload = await run_in_threadpool(Path(path).read_bytes)
        job = await run_in_threadpool(
            queue_import,
            actor,
            mode,
            version,
            replace,
            payload,
            filename,
            cleaned_key,
        )
    finally:
        Path(path).unlink(missing_ok=True)
    if job.get("idempotent_replay"):
        return JSONResponse(status_code=200, content=job)
    return job
