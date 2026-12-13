"""Authentication, session management, CSRF protection, password reset, and user management routes."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.core.database import get_db, record_audit
from backend.core.models import Site, User, UserSiteAccess
from backend.core.security import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    actor_dict_from_user,
    create_access_token,
    generate_csrf_token,
    get_current_actor,
    hash_password,
    password_needs_rehash,
    require_roles,
    verify_password,
)
from backend.schemas.alarm import (
    LoginRequest,
    PasswordChangeRequest,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    UserCreateRequest,
    UserUpdateRequest,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _set_session_cookies(response: Response, access_token: str, csrf_token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=access_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        max_age=settings.ACCESS_TOKEN_TTL_MINUTES * 60,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        max_age=settings.ACCESS_TOKEN_TTL_MINUTES * 60,
        path="/",
    )


@router.post("/login")
def login(
    req: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    user = db.execute(select(User).where(User.username == req.username)).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")

    locked_until = _ensure_utc(user.locked_until)
    if locked_until and locked_until > now:
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Account temporarily locked due to repeated failed login attempts",
        )

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account is deactivated")

    if not verify_password(req.password, user.password_hash):
        user.failed_login_attempts = int(user.failed_login_attempts or 0) + 1
        if user.failed_login_attempts >= MAX_FAILED_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
        record_audit(
            db,
            actor=user.username,
            role_name=user.role_name,
            action="LOGIN_FAILED",
            resource_type="session",
            details={"failed_attempts": user.failed_login_attempts},
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")

    # Reset lockout and migrate legacy PBKDF2 hashes to Argon2id transparently
    user.failed_login_attempts = 0
    user.locked_until = None
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(req.password)

    token = create_access_token(
        user.user_id,
        user.token_version,
        username=user.username,
        role=user.role_name,
    )
    csrf_token = generate_csrf_token()
    _set_session_cookies(response, token, csrf_token)

    record_audit(
        db,
        actor=user.username,
        role_name=user.role_name,
        action="LOGIN",
        resource_type="session",
        details={"token_version": user.token_version},
    )
    db.commit()

    site_ids = list(
        db.execute(select(UserSiteAccess.site_id).where(UserSiteAccess.user_id == user.user_id)).scalars().all()
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "csrf_token": csrf_token,
        "user": {
            "user_id": user.user_id,
            "username": user.username,
            "full_name": user.full_name,
            "role": user.role_name,
            "site_ids": site_ids,
        },
    }


@router.post("/logout")
def logout(
    response: Response,
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    user = db.execute(select(User).where(User.username == actor["username"])).scalar_one_or_none()
    if user is not None:
        user.token_version = int(user.token_version) + 1
        record_audit(db, actor=user.username, role_name=user.role_name, action="LOGOUT", resource_type="session")
        db.commit()
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/")
    return {"status": "logged_out"}


@router.get("/csrf")
def issue_csrf_cookie(response: Response) -> dict[str, str]:
    csrf_token = generate_csrf_token()
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        max_age=settings.ACCESS_TOKEN_TTL_MINUTES * 60,
        path="/",
    )
    return {"csrf_token": csrf_token}


@router.get("/me")
def me(actor: dict[str, Any] = Depends(get_current_actor)) -> dict[str, Any]:
    return actor


@router.post("/change-password")
def change_password(
    req: PasswordChangeRequest,
    response: Response,
    actor: dict[str, Any] = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = db.execute(select(User).where(User.username == actor["username"])).scalar_one_or_none()
    if user is None or not verify_password(req.current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    user.password_hash = hash_password(req.new_password)
    user.token_version = int(user.token_version) + 1
    new_token = create_access_token(user.user_id, user.token_version, username=user.username, role=user.role_name)
    csrf_token = generate_csrf_token()
    _set_session_cookies(response, new_token, csrf_token)
    record_audit(db, actor=user.username, role_name=user.role_name, action="CHANGE_PASSWORD", resource_type="user", resource_id=user.user_id)
    db.commit()
    return {"status": "PASSWORD_UPDATED", "csrf_token": csrf_token}


@router.post("/password-reset/request")
def request_password_reset(req: PasswordResetRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    user = db.execute(select(User).where(User.username == req.username)).scalar_one_or_none()
    if user is None:
        return {"status": "RESET_REQUESTED"}
    raw_token = secrets.token_urlsafe(24)
    user.password_reset_token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    user.password_reset_expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)
    record_audit(db, actor=user.username, role_name=user.role_name, action="PASSWORD_RESET_REQUESTED", resource_type="user", resource_id=user.user_id)
    db.commit()
    payload: dict[str, Any] = {"status": "RESET_REQUESTED"}
    if not settings.IS_PRODUCTION:
        payload["simulation_reset_token"] = raw_token
    return payload


@router.post("/password-reset/confirm")
def confirm_password_reset(req: PasswordResetConfirmRequest, db: Session = Depends(get_db)) -> dict[str, str]:
    now = datetime.now(timezone.utc)
    user = db.execute(select(User).where(User.username == req.username)).scalar_one_or_none()
    if user is None or not user.password_reset_token_hash:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired reset token")
    exp = _ensure_utc(user.password_reset_expires_at)
    if exp is None or exp < now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Reset token expired")
    candidate_hash = hashlib.sha256(req.reset_token.encode("utf-8")).hexdigest()
    if not secrets.compare_digest(candidate_hash, user.password_reset_token_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid reset token")

    user.password_hash = hash_password(req.new_password)
    user.password_reset_token_hash = None
    user.password_reset_expires_at = None
    user.failed_login_attempts = 0
    user.locked_until = None
    user.token_version = int(user.token_version) + 1
    record_audit(db, actor=user.username, role_name=user.role_name, action="PASSWORD_RESET_CONFIRMED", resource_type="user", resource_id=user.user_id)
    db.commit()
    return {"status": "PASSWORD_RESET"}


@router.get("/users")
def list_users(
    actor: dict[str, Any] = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    users = db.execute(select(User).order_by(User.created_at.asc())).scalars().all()
    items = [actor_dict_from_user(u, db=db) | {"is_active": u.is_active, "token_version": u.token_version} for u in users]
    return {"items": items, "requested_by": actor["username"]}


@router.post("/users")
def create_user(
    req: UserCreateRequest,
    actor: dict[str, Any] = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if db.execute(select(User).where(User.username == req.username)).scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already exists")
    uid = f"u-{uuid.uuid4().hex[:10]}"
    user = User(
        user_id=uid,
        username=req.username,
        full_name=req.full_name,
        email=req.email,
        role_id=f"role-{req.role_name}",
        role_name=req.role_name,
        password_hash=hash_password(req.password),
        is_active=True,
        token_version=1,
    )
    db.add(user)
    db.flush()
    for sid in req.site_ids:
        if db.get(Site, sid) is not None:
            db.add(UserSiteAccess(user_id=uid, site_id=sid, access_level="READ_WRITE"))
    record_audit(db, actor=actor["username"], role_name=actor["role"], action="CREATE_USER", resource_type="user", resource_id=uid, details={"username": req.username, "role": req.role_name})
    db.commit()
    return actor_dict_from_user(user, db=db) | {"is_active": user.is_active}


@router.patch("/users/{user_id}")
def update_user(
    user_id: str,
    req: UserUpdateRequest,
    actor: dict[str, Any] = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if req.full_name is not None:
        user.full_name = req.full_name
    if req.role_name is not None:
        user.role_name = req.role_name
        user.role_id = f"role-{req.role_name}"
    if req.is_active is not None:
        user.is_active = req.is_active
        if not req.is_active:
            user.token_version = int(user.token_version) + 1
    if req.revoke_sessions:
        user.token_version = int(user.token_version) + 1
    if req.site_ids is not None:
        existing_access = db.execute(select(UserSiteAccess).where(UserSiteAccess.user_id == user_id)).scalars().all()
        for acc in existing_access:
            db.delete(acc)
        db.flush()
        for sid in req.site_ids:
            if db.get(Site, sid) is not None:
                db.add(UserSiteAccess(user_id=user_id, site_id=sid, access_level="READ_WRITE"))
    record_audit(db, actor=actor["username"], role_name=actor["role"], action="UPDATE_USER", resource_type="user", resource_id=user_id)
    db.commit()
    return actor_dict_from_user(user, db=db) | {"is_active": user.is_active, "token_version": user.token_version}
