"""Authentication, Argon2id password hashing, JWT session management, CSRF, and RBAC."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import settings

_ARGON2 = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)

SESSION_COOKIE_NAME = "drishya_session"
CSRF_COOKIE_NAME = "drishya_csrf"
CSRF_HEADER_NAME = "X-CSRF-Token"

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "operator": {
        "read:all",
        "acknowledge:alarms",
        "create:incidents",
        "create:investigations",
        "submit:feedback",
        "ask:copilot",
        "view:models_limited",
    },
    "engineer": {
        "read:all",
        "acknowledge:alarms",
        "create:incidents",
        "create:investigations",
        "submit:feedback",
        "ask:copilot",
        "propose:rationalization",
        "approve:handover",
        "view:models",
        "view:settings_limited",
        "view:audit_limited",
    },
    "admin": {
        "read:all",
        "write:all",
        "acknowledge:alarms",
        "create:incidents",
        "create:investigations",
        "submit:feedback",
        "ask:copilot",
        "propose:rationalization",
        "approve:rationalization",
        "approve:handover",
        "view:models",
        "manage:models",
        "manage:users",
        "manage:sites",
        "manage:settings",
        "view:audit",
    },
}


def hash_password(password: str) -> str:
    """Hash passwords using Argon2id."""
    return _ARGON2.hash(password)


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify Argon2id hashes and legacy PBKDF2-HMAC-SHA256 hashes."""
    if not stored_hash:
        return False
    if stored_hash.startswith("$argon2"):
        try:
            return _ARGON2.verify(stored_hash, password)
        except VerifyMismatchError:
            return False
        except Exception:
            return False
    # Legacy PBKDF2 migration path: salt_b64$dk_b64
    try:
        salt_b64, dk_b64 = stored_hash.split("$", 1)
        salt_bytes = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, 100_000)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def password_needs_rehash(stored_hash: str) -> bool:
    """Return True for legacy PBKDF2 hashes or outdated Argon2 parameters."""
    if not stored_hash.startswith("$argon2"):
        return True
    try:
        return _ARGON2.check_needs_rehash(stored_hash)
    except Exception:
        return True


def create_access_token(
    user_id: str,
    token_version: int = 1,
    *,
    username: str | None = None,
    role: str | None = None,
    ttl_minutes: int | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    minutes = ttl_minutes if ttl_minutes is not None else settings.ACCESS_TOKEN_TTL_MINUTES
    payload: dict[str, Any] = {
        "sub": user_id,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
        "jti": secrets.token_urlsafe(24),
        "ver": int(token_version),
    }
    if username:
        payload["username"] = username
    if role:
        payload["role"] = role
    return jwt.encode(payload, settings.AUTH_SECRET, algorithm="HS256")


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        payload = jwt.decode(token, settings.AUTH_SECRET, algorithms=["HS256"])
        if "sub" not in payload or "ver" not in payload:
            raise ValueError("Token missing required claims")
        return payload
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session",
        ) from exc


def generate_csrf_token() -> str:
    raw = secrets.token_urlsafe(24)
    sig = hmac.new(settings.AUTH_SECRET.encode("utf-8"), raw.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def verify_csrf_token(cookie_token: str | None, header_token: str | None) -> bool:
    if not cookie_token or not header_token:
        return False
    if not hmac.compare_digest(cookie_token, header_token):
        return False
    try:
        raw, sig = cookie_token.split(".", 1)
    except ValueError:
        return False
    expected = hmac.new(settings.AUTH_SECRET.encode("utf-8"), raw.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected)


def _extract_token(request: Request, authorization: str | None) -> str | None:
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie_token:
        return cookie_token
    if authorization and authorization.lower().startswith("bearer "):
        return authorization.split(" ", 1)[1].strip()
    return None


def resolve_user_from_db(db: Session, subject: str):
    from backend.core.models import User

    stmt = select(User).where((User.user_id == subject) | (User.username == subject))
    return db.execute(stmt).scalar_one_or_none()


def get_current_user(
    request: Request,
    db: Session,
    authorization: str | None = None,
    x_drishya_role: str | None = None,
):
    """Validate session cookie or bearer token against live User record in DB."""
    from backend.core.models import User

    token = _extract_token(request, authorization)
    if token:
        payload = decode_access_token(token)
        user = resolve_user_from_db(db, str(payload["sub"]))
        if not user or not user.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive or unavailable user")
        if int(user.token_version) != int(payload["ver"]):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session revoked")
        return user

    if settings.ALLOW_DEMO_HEADER_BYPASS:
        role = x_drishya_role if x_drishya_role in ROLE_PERMISSIONS else "operator"
        demo_user = db.execute(select(User).where(User.role_name == role, User.is_active.is_(True))).scalars().first()
        if demo_user is not None:
            return demo_user

    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")


def actor_dict_from_user(user: Any, db: Session | None = None) -> dict[str, Any]:
    from backend.core.models import UserSiteAccess

    site_ids: list[str] = []
    if db is not None:
        rows = db.execute(select(UserSiteAccess.site_id).where(UserSiteAccess.user_id == user.user_id)).scalars().all()
        site_ids = list(rows)
    return {
        "user_id": user.user_id,
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role_name,
        "site_ids": site_ids,
    }


def require_permission(actor: dict[str, Any] | Any, permission: str) -> None:
    role = actor.role_name if hasattr(actor, "role_name") else actor.get("role", "operator")
    allowed = ROLE_PERMISSIONS.get(role, set())
    if permission not in allowed and "write:all" not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{role}' lacks required permission '{permission}'",
        )


def require_site_access(db: Session, actor: dict[str, Any] | Any, site_id: str) -> None:
    from backend.core.models import UserSiteAccess

    role = actor.role_name if hasattr(actor, "role_name") else actor.get("role", "operator")
    if role == "admin":
        return
    user_id = actor.user_id if hasattr(actor, "user_id") else actor.get("user_id")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Site access cannot be verified")
    has_access = db.execute(
        select(UserSiteAccess).where(UserSiteAccess.user_id == user_id, UserSiteAccess.site_id == site_id)
    ).scalar_one_or_none()
    if has_access is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"User does not have access to site '{site_id}'",
        )


def get_current_actor_dep():
    """FastAPI dependency factory resolving current actor dict with DB validation."""
    from backend.core.database import get_db

    def _dep(
        request: Request,
        db: Session = Depends(get_db),
        authorization: str | None = Header(default=None),
        x_drishya_role: str | None = Header(default=None),
    ) -> dict[str, Any]:
        user = get_current_user(request, db, authorization=authorization, x_drishya_role=x_drishya_role)
        return actor_dict_from_user(user, db=db)

    return _dep


get_current_actor = get_current_actor_dep()


def require_roles(*allowed_roles: str):
    def dependency(actor: dict[str, Any] = Depends(get_current_actor)) -> dict[str, Any]:
        if actor.get("role") not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return actor

    return dependency
