"""Dataset status and the administrator workbook import."""

from __future__ import annotations

import os
import zipfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from backend.app.config import settings
from backend.core.database import get_conn, record_audit
from backend.core.security import get_current_actor, permission
from backend.services.sagd_import import (
    dataset_status,
    import_history,
    import_workbook,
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


@router.post("/imports")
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
    try:
        if os.path.getsize(path) > settings.MAX_UPLOAD_BYTES:
            raise HTTPException(413, "Payload too large")
        _check_archive(path)
        result = await run_in_threadpool(
            _run_import, path, actor, mode, version, replace
        )
    finally:
        Path(path).unlink(missing_ok=True)
    return result


def _run_import(path: str, actor, mode: str, version: str, replace: bool):
    with get_conn() as db:
        result = import_workbook(
            db,
            path,
            actor["site_id"],
            actor["username"],
            version=version,
            replace=replace,
            dry_run=mode == "dry_run",
        )
        # Import must leave history intact; a failed import must not delete an
        # earlier successful version. import_workbook now preserves previous rows
        # and only updates the current version on success.
        _audit(
            db,
            actor,
            "IMPORT_SAGD_DATASET" if mode == "apply" else "VALIDATE_SAGD_DATASET",
            result.get("file_sha256", ""),
            {
                "mode": mode,
                "status": result.get("status"),
                "rows": result.get("imported_rows"),
                "version": version,
            },
        )
    return result
