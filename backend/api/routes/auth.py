import time
import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from backend.app.config import settings
from backend.core.database import get_conn, record_audit, set_transaction_site
from backend.core.security import (
    create_access_token,
    get_current_actor,
    hash_password,
    permission,
    resolve_actor,
    set_session,
    verify_password,
)
from backend.schemas.alarm import LoginRequest

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
dummy = hash_password(str(uuid.uuid4()))


@router.get("/csrf")
def challenge(request: Request, response: Response):
    import secrets

    from backend.core.security import csrf

    response.set_cookie(
        "drishya_csrf",
        csrf(request.cookies.get("drishya_session", ""), secrets.token_urlsafe(20)),
        secure=settings.production,
        samesite="strict",
    )
    return {"environment": settings.ENVIRONMENT}


@router.post("/login")
def login(req: LoginRequest, response: Response):
    now = int(time.time())
    with get_conn() as db:
        row = db.execute(
            "SELECT * FROM users WHERE username=:p0", (req.username,)
        ).fetchone()
        valid = verify_password(req.password, row["password_hash"] if row else dummy)
        ok = (
            row
            and valid
            and row["is_active"]
            and row["locked_until"] <= now
            and not (
                settings.production
                and req.password in {"admin123", "operator123", "engineer123"}
            )
        )
        if not ok:
            if row and row["locked_until"] <= now:
                db.execute(
                    "UPDATE users SET locked_until=CASE WHEN failures>=4 THEN :p0 ELSE 0 END,failures=CASE WHEN failures>=4 THEN 0 ELSE failures+1 END WHERE user_id=:p1",
                    (now + 300, row["user_id"]),
                )
            record_audit(db, req.username[:80], "anonymous", "LOGIN_FAILED", "session")
        else:
            pwd = (
                row["password_hash"]
                if row["password_hash"].startswith("$argon2id$")
                else hash_password(req.password)
            )
            db.execute(
                "UPDATE users SET password_hash=:p0,failures=0,locked_until=0 WHERE user_id=:p1 AND token_version=:p2",
                (pwd, row["user_id"], row["token_version"]),
            )
            token = create_access_token(row["user_id"], row["token_version"])
    if not ok:
        raise HTTPException(401, "Invalid credentials or account locked")
    actor = resolve_actor(token)
    with get_conn(site_id=actor["site_id"]) as db:
        record_audit(
            db,
            actor["username"],
            actor["role"],
            "LOGIN",
            "session",
            site_id=actor["site_id"],
        )
    set_session(response, token)
    return {"user": actor}


@router.get("/me")
def me(actor=Depends(get_current_actor)):
    return actor


@router.post("/logout")
def logout(response: Response, actor=Depends(get_current_actor)):
    with get_conn() as db:
        db.execute(
            "UPDATE users SET token_version=token_version+1 WHERE user_id=:p0",
            (actor["user_id"],),
        )
        record_audit(db, actor["username"], actor["role"], "LOGOUT", "session")
    for name in ("drishya_session", "drishya_csrf"):
        response.delete_cookie(name, secure=settings.production, samesite="strict")
    return {"status": "signed out"}


class Change(BaseModel):
    password: str = Field(min_length=12, max_length=256)
    current_password: str = Field(max_length=256)


@router.post("/password")
def change_password(req: Change, response: Response, actor=Depends(get_current_actor)):
    with get_conn() as db:
        row = db.execute(
            "SELECT password_hash FROM users WHERE user_id=:p0", (actor["user_id"],)
        ).fetchone()
        if not verify_password(req.current_password, row["password_hash"]):
            raise HTTPException(403, "Invalid password")
        result = db.execute(
            "UPDATE users SET password_hash=:p0,token_version=token_version+1 WHERE user_id=:p1 AND password_hash=:p2",
            (hash_password(req.password), actor["user_id"], row["password_hash"]),
        )
        if not result.rowcount:
            raise HTTPException(409, "Account changed")
        record_audit(
            db,
            actor["username"],
            actor["role"],
            "PASSWORD_CHANGED",
            "user",
            actor["user_id"],
        )
    return logout(response, actor)


class Account(BaseModel):
    username: str = Field(pattern=r"^[A-Za-z0-9_.-]{2,64}$")
    password: str | None = Field(default=None, min_length=12, max_length=256)
    role: Literal["operator", "engineer", "admin"]
    active: bool = True


@router.get("/users")
def users(actor=Depends(permission("write:all"))):
    with get_conn() as db:
        return {
            "items": [
                dict(r)
                for r in db.execute(
                    "SELECT username,m.role_name AS role,is_active FROM users u JOIN memberships m ON u.user_id=m.user_id WHERE m.site_id=:p0 ORDER BY username",
                    (actor["site_id"],),
                )
            ]
        }


@router.post("/users")
def manage(req: Account, actor=Depends(permission("write:all"))):
    site = actor["site_id"]
    if req.username == actor["username"]:
        raise HTTPException(409, "Cannot edit your own administrator account")
    with get_conn() as db:
        u = db.execute(
            "SELECT user_id FROM users WHERE username=:p0", (req.username,)
        ).fetchone()
        if u:
            uid = u["user_id"]
            with get_conn(auth_user_id=uid) as membership_db:
                sites = [
                    r["site_id"]
                    for r in membership_db.execute(
                        "SELECT site_id FROM memberships WHERE user_id=:p0", (uid,)
                    )
                ]
            if sites != [site]:
                raise HTTPException(
                    403, "Multi-site accounts require central administration"
                )
            db.execute(
                "UPDATE users SET is_active=:p0,token_version=token_version+1,failures=0,locked_until=0 WHERE user_id=:p1",
                (int(req.active), uid),
            )
            if req.password:
                db.execute(
                    "UPDATE users SET password_hash=:p0 WHERE user_id=:p1",
                    (hash_password(req.password), uid),
                )
            db.execute(
                "UPDATE memberships SET role_name=:p0 WHERE user_id=:p1 AND site_id=:p2",
                (req.role, uid, site),
            )
        else:
            if not req.password:
                raise HTTPException(422, "New accounts require a password")
            uid = str(uuid.uuid4())
            db.execute(
                "INSERT INTO users(user_id,username,full_name,role_name,password_hash,is_active,created_at) VALUES (:p0,:p1,:p2,:p3,:p4,:p5,:p6)",
                (
                    uid,
                    req.username,
                    req.username,
                    req.role,
                    hash_password(req.password),
                    int(req.active),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            db.execute(
                "INSERT INTO memberships(user_id,site_id,role_name) VALUES (:p0,:p1,:p2)",
                (uid, site, req.role),
            )
        record_audit(
            db,
            actor["username"],
            actor["role"],
            "ACCOUNT_UPDATED",
            "user",
            uid,
            {"reset": bool(req.password), "active": req.active, "role": req.role},
        )
    return {"status": "saved"}


class ReviewPolicy(BaseModel):
    engineer_review: bool


@router.post("/review-policy")
def set_review_policy(req: ReviewPolicy, actor=Depends(permission("write:all"))):
    with get_conn() as db:
        db.execute(
            """INSERT INTO site_controls(site_id,engineer_review) VALUES(:p0,:p1)
            ON CONFLICT(site_id) DO UPDATE SET engineer_review=excluded.engineer_review""",
            (actor["site_id"], int(req.engineer_review)),
        )
        record_audit(
            db,
            actor["username"],
            actor["role"],
            "REVIEW_POLICY",
            "site",
            actor["site_id"],
            req.model_dump(),
        )
    return req


class Access(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    target_site: str = Field(min_length=1, max_length=64)
    role: Literal["operator", "engineer", "admin", "revoke"]


@router.post("/membership")
def membership(req: Access, actor=Depends(permission("write:all"))):
    """Admins may delegate only between two sites they administer."""
    source = actor["site_id"]
    if req.target_site == source or req.username == actor["username"]:
        raise HTTPException(409, "Choose a different site and another account")
    with get_conn() as db:
        set_transaction_site(db, req.target_site)
        target = db.execute(
            "SELECT 1 FROM memberships WHERE user_id=:p0 AND site_id=:p1 AND role_name='admin'",
            (actor["user_id"], req.target_site),
        ).fetchone()
        set_transaction_site(db, source)
        user = db.execute(
            "SELECT u.user_id FROM users u JOIN memberships m ON u.user_id=m.user_id WHERE m.site_id=:p0 AND u.username=:p1",
            (source, req.username),
        ).fetchone()
        if not target or not user:
            raise HTTPException(
                403, "Both site administration and source membership required"
            )
        uid = user["user_id"]
        set_transaction_site(db, req.target_site)
        if req.role == "revoke":
            db.execute(
                "DELETE FROM memberships WHERE site_id=:p0 AND user_id=:p1",
                (req.target_site, uid),
            )
        else:
            db.execute(
                """INSERT INTO memberships(user_id,site_id,role_name) VALUES (:p0,:p1,:p2)
                ON CONFLICT(user_id,site_id) DO UPDATE SET role_name=excluded.role_name""",
                (uid, req.target_site, req.role),
            )
        db.execute(
            "UPDATE users SET token_version=token_version+1 WHERE user_id=:p0", (uid,)
        )
        for site in (source, req.target_site):
            set_transaction_site(db, site)
            record_audit(
                db,
                actor["username"],
                actor["role"],
                "MEMBERSHIP_CHANGED",
                "user",
                uid,
                {"role": req.role, "target_site": req.target_site},
                site,
            )
    return {"status": "saved"}
