"""Session identity and site roles are resolved from the database on every request."""

import base64
import hashlib
import hmac
import logging
import secrets
import time

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException, Request

from backend.app.config import settings
from backend.core.database import get_conn

logger = logging.getLogger(__name__)
LEGACY_PBKDF2_VERIFICATIONS = 0
LEGACY_PBKDF2_RETIREMENT_DATE = "2027-06-30"

hasher = PasswordHasher()
hash_password = hasher.hash
common = {
    "read:all",
    "acknowledge:alarms",
    "create:incidents",
    "submit:feedback",
    "ask:copilot",
}
ROLE_PERMISSIONS = {
    "operator": common,
    "engineer": common | {"propose:rationalization", "ingest", "review", "audit"},
    "admin": {"write:all"},
}


def verify_password(password, stored_hash):
    global LEGACY_PBKDF2_VERIFICATIONS
    try:
        if stored_hash.startswith("$argon2id$"):
            return hasher.verify(stored_hash, password)
        salt, expected = map(base64.b64decode, stored_hash.split("$"))
        matched = hmac.compare_digest(
            hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100000), expected
        )
        if matched:
            LEGACY_PBKDF2_VERIFICATIONS += 1
            logger.warning(
                "Legacy PBKDF2 password verified (count=%d; scheduled removal=%s). "
                "Account will be rehashed to Argon2id on login.",
                LEGACY_PBKDF2_VERIFICATIONS,
                LEGACY_PBKDF2_RETIREMENT_DATE,
            )
        return matched
    except (ValueError, VerificationError):
        return False


def create_access_token(user_id, token_version):
    now = int(time.time())
    return jwt.encode(
        dict(
            sub=user_id,
            iat=now,
            exp=now + settings.TOKEN_TTL_SECONDS,
            jti=secrets.token_urlsafe(24),
            ver=token_version,
        ),
        settings.AUTH_SECRET,
        algorithm="HS256",
    )


def decode_access_token(token):
    try:
        return jwt.decode(
            token,
            settings.AUTH_SECRET,
            algorithms=["HS256"],
            options={"require": ["iat", "exp", "jti", "ver", "sub"]},
        )
    except jwt.InvalidTokenError as exc:
        raise HTTPException(401, "Session expired or invalid") from exc


def csrf(session, nonce):
    return (
        nonce
        + "."
        + hmac.new(
            settings.AUTH_SECRET.encode(),
            (session + "|" + nonce).encode(),
            hashlib.sha256,
        ).hexdigest()
    )


def set_session(response, token=""):
    opts = dict(
        secure=settings.production,
        samesite="strict",
        max_age=settings.TOKEN_TTL_SECONDS,
        path="/",
    )
    if token:
        response.set_cookie("drishya_session", token, httponly=True, **opts)
    response.set_cookie("drishya_csrf", csrf(token, secrets.token_urlsafe(20)), **opts)


def validate_csrf(request):
    signed = request.cookies.get("drishya_csrf", "")
    header = request.headers.get("X-CSRF-Token", "")
    token = request.cookies.get("drishya_session", "")
    if (
        not signed.isascii()
        or not header.isascii()
        or not hmac.compare_digest(signed, header)
        or not hmac.compare_digest(signed, csrf(token, signed.partition(".")[0]))
    ):
        raise HTTPException(403, "Refresh the page to renew CSRF protection")


def resolve_actor(token, site=None):
    payload = decode_access_token(token)
    with get_conn() as db:
        user = db.execute(
            "SELECT user_id,username,full_name,token_version,is_active FROM users WHERE user_id=:p0",
            (payload["sub"],),
        ).fetchone()
        if not user or not user["is_active"] or user["token_version"] != payload["ver"]:
            raise HTTPException(401, "Session revoked")
        sites = [
            dict(r)
            for r in db.execute(
                "SELECT s.site_id,s.name,s.environment,m.role_name AS role FROM memberships m JOIN sites s ON s.site_id=m.site_id WHERE m.user_id=:p0 ORDER BY s.site_id",
                (user["user_id"],),
            )
        ]
    selected = next((s for s in sites if site is None or s["site_id"] == site), None)
    if not selected:
        raise HTTPException(403, "Site access denied")
    # Intentional per-site query: site_controls is protected by PostgreSQL FORCE ROW
    # LEVEL SECURITY on app.site_id, so an unscoped LEFT JOIN cannot read other sites' flags.
    for s in sites:
        with get_conn(site_id=s["site_id"]) as db:
            ctrl = db.execute(
                "SELECT engineer_review FROM site_controls WHERE site_id=:p0",
                (s["site_id"],),
            ).fetchone()
        s["engineer_review"] = bool(ctrl["engineer_review"]) if ctrl else False
    engineer_review = bool(selected["engineer_review"])
    return dict(
        user_id=user["user_id"],
        username=user["username"],
        full_name=user["full_name"],
        role=selected["role"],
        site_id=selected["site_id"],
        sites=sites,
        engineer_review=engineer_review,
        expires=payload["exp"],
    )


def get_current_actor(request: Request):
    return request.state.actor


def selected_site(actor=Depends(get_current_actor)):
    return actor["site_id"]


def require_permission(actor, permission):
    if (
        permission == "approve:rationalization"
        and actor["role"] == "engineer"
        and actor.get("engineer_review")
    ):
        return
    allowed = ROLE_PERMISSIONS.get(actor["role"], set())
    if permission not in allowed and "write:all" not in allowed:
        raise HTTPException(403, "Insufficient permissions")


def permission(name):
    def check(actor=Depends(get_current_actor)):
        require_permission(actor, name)
        return actor

    return check
