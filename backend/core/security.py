"""Authentication, RBAC permissions, password hashing, and audit helpers."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any

from fastapi import Header, HTTPException, status

from backend.app.config import settings

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "operator": {"read:all", "acknowledge:alarms", "create:incidents", "submit:feedback", "ask:copilot"},
    "engineer": {
        "read:all",
        "acknowledge:alarms",
        "create:incidents",
        "submit:feedback",
        "ask:copilot",
        "propose:rationalization",
    },
    "admin": {"read:all", "write:all", "approve:rationalization", "manage:models", "acknowledge:alarms", "create:incidents", "submit:feedback", "ask:copilot", "propose:rationalization"},
}


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt_bytes = salt or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, 100_000)
    return f"{base64.b64encode(salt_bytes).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_b64, dk_b64 = stored_hash.split("$", 1)
        salt_bytes = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, 100_000)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def create_access_token(username: str, role: str) -> str:
    payload = {
        "sub": username,
        "role": role,
        "exp": int(time.time()) + settings.TOKEN_TTL_SECONDS,
    }
    raw = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("utf-8")
    sig = hmac.new(settings.JWT_SECRET.encode("utf-8"), raw.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        raw, sig = token.split(".", 1)
        expected_sig = hmac.new(
            settings.JWT_SECRET.encode("utf-8"), raw.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            raise ValueError("Invalid token signature")
        payload = json.loads(base64.urlsafe_b64decode(raw.encode("utf-8")).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("Token expired")
        return payload
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
        ) from exc


def get_current_actor(
    authorization: str | None = Header(default=None),
    x_drishya_role: str | None = Header(default=None),
) -> dict[str, Any]:
    """Resolve authenticated user from Bearer token, or demo simulation header."""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        payload = decode_access_token(token)
        role = str(payload.get("role", "operator"))
        return {"username": str(payload.get("sub", "operator")), "role": role}

    # In SIMULATION mode, allow explicit demo role header or default read-only operator session
    if settings.ENVIRONMENT == "SIMULATION":
        role = x_drishya_role if x_drishya_role in ROLE_PERMISSIONS else "operator"
        return {"username": f"demo_{role}", "role": role}

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
    )


def require_permission(actor: dict[str, Any], permission: str) -> None:
    role = actor.get("role", "operator")
    allowed = ROLE_PERMISSIONS.get(role, set())
    if permission not in allowed and "write:all" not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{role}' lacks required permission '{permission}'",
        )
