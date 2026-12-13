"""Smart Notification Center routes with site isolation and pagination."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from backend.core.database import get_db
from backend.core.models import Notification
from backend.core.security import get_current_actor, require_permission, require_site_access

router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])


@router.get("")
def list_notifications(
    site_id: str = "sagd-demo-01",
    unread_only: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    stmt = select(Notification).where(Notification.site_id == site_id)
    count_stmt = select(func.count()).select_from(Notification).where(Notification.site_id == site_id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
        count_stmt = count_stmt.where(Notification.is_read.is_(False))

    total = int(db.execute(count_stmt).scalar() or 0)
    unread_count = int(
        db.execute(
            select(func.count())
            .select_from(Notification)
            .where(Notification.site_id == site_id, Notification.is_read.is_(False))
        ).scalar()
        or 0
    )
    rows = (
        db.execute(stmt.order_by(Notification.created_at.desc()).offset(offset).limit(limit))
        .scalars()
        .all()
    )
    return {
        "total": total,
        "unread_count": unread_count,
        "items": [
            {
                "notification_id": r.notification_id,
                "site_id": r.site_id,
                "category": r.category,
                "priority": r.priority,
                "title": r.title,
                "message": r.message,
                "resource_type": r.resource_type,
                "resource_id": r.resource_id,
                "is_read": r.is_read,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }


@router.post("/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    notif = db.get(Notification, notification_id)
    if notif is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    require_site_access(db, actor, notif.site_id)
    notif.is_read = True
    db.commit()
    return {"notification_id": notification_id, "is_read": True}


@router.post("/read-all")
def mark_all_notifications_read(
    site_id: str = "sagd-demo-01",
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    require_site_access(db, actor, site_id)
    db.execute(update(Notification).where(Notification.site_id == site_id, Notification.is_read.is_(False)).values(is_read=True))
    db.commit()
    return {"site_id": site_id, "status": "ALL_READ"}
