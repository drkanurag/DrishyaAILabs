"""Multi-plant site registry and site-specific alarm threshold configuration routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.database import get_db, record_audit
from backend.core.models import Site, UserSiteAccess
from backend.core.security import get_current_actor, require_permission, require_roles, require_site_access
from backend.schemas.alarm import SiteConfigUpdateRequest

router = APIRouter(prefix="/api/v1/sites", tags=["sites"])


@router.get("")
def list_sites(
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_permission(actor, "read:all")
    if actor.get("role") == "admin":
        sites = db.execute(select(Site).order_by(Site.site_id.asc())).scalars().all()
    else:
        allowed_ids = list(
            db.execute(select(UserSiteAccess.site_id).where(UserSiteAccess.user_id == actor["user_id"])).scalars().all()
        )
        sites = (
            db.execute(select(Site).where(Site.site_id.in_(allowed_ids)).order_by(Site.site_id.asc())).scalars().all()
            if allowed_ids
            else []
        )
    return {
        "items": [
            {
                "site_id": s.site_id,
                "name": s.name,
                "region": s.region,
                "timezone": s.timezone,
                "environment": s.environment,
                "flood_entry_threshold": s.flood_entry_threshold,
                "flood_exit_threshold": s.flood_exit_threshold,
                "chattering_min_repeats_30m": s.chattering_min_repeats_30m,
            }
            for s in sites
        ]
    }


@router.patch("/{site_id}")
def update_site_config(
    site_id: str,
    req: SiteConfigUpdateRequest,
    actor: dict[str, Any] = Depends(require_roles("engineer", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_site_access(db, actor, site_id)
    site = db.get(Site, site_id)
    if site is None:
        raise HTTPException(status_code=404, detail="Site not found")
    if req.name is not None:
        site.name = req.name
    if req.flood_entry_threshold is not None:
        site.flood_entry_threshold = req.flood_entry_threshold
    if req.flood_exit_threshold is not None:
        site.flood_exit_threshold = req.flood_exit_threshold
    if req.chattering_min_repeats_30m is not None:
        site.chattering_min_repeats_30m = req.chattering_min_repeats_30m
    record_audit(
        db,
        actor=actor["username"],
        role_name=actor["role"],
        action="UPDATE_SITE_CONFIG",
        resource_type="site",
        resource_id=site_id,
        details=req.model_dump(exclude_none=True),
        site_id=site_id,
    )
    db.commit()
    return {
        "site_id": site.site_id,
        "name": site.name,
        "flood_entry_threshold": site.flood_entry_threshold,
        "flood_exit_threshold": site.flood_exit_threshold,
        "chattering_min_repeats_30m": site.chattering_min_repeats_30m,
    }
