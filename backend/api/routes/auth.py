"""Authentication & current user profile routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from backend.core.database import get_conn, record_audit
from backend.core.security import create_access_token, get_current_actor, verify_password
from backend.schemas.alarm import LoginRequest

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/login")
def login(req: LoginRequest) -> dict[str, Any]:
    with get_conn() as conn:
        user = conn.execute(
            "SELECT username, full_name, role_name, password_hash, is_active FROM users WHERE username = ?",
            (req.username,),
        ).fetchone()
        if not user or not user["is_active"] or not verify_password(req.password, user["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username or password",
            )
        token = create_access_token(user["username"], user["role_name"])
        record_audit(conn, actor=user["username"], role_name=user["role_name"], action="LOGIN", resource_type="session")
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "username": user["username"],
            "full_name": user["full_name"],
            "role": user["role_name"],
        },
    }


@router.get("/me")
def me(actor: dict[str, Any] = Depends(get_current_actor)) -> dict[str, Any]:
    return actor
