"""Regression tests for JWT validation, CSRF binding, and actor revocation."""

from __future__ import annotations

import time
import uuid

import jwt
import pytest
from fastapi import HTTPException
from starlette.requests import Request

from backend.app.config import settings
from backend.core.database import get_conn
from backend.core.security import (
    create_access_token,
    csrf,
    decode_access_token,
    hash_password,
    resolve_actor,
    validate_csrf,
)


def test_valid_hs256_token_decodes_cleanly() -> None:
    token = create_access_token("user-1", 3)
    payload = decode_access_token(token)
    assert payload["sub"] == "user-1"
    assert payload["ver"] == 3


def test_expired_token_is_rejected() -> None:
    now = int(time.time())
    token = jwt.encode(
        {"sub": "u1", "iat": now - 100, "exp": now - 10, "jti": "j1", "ver": 1},
        settings.AUTH_SECRET,
        algorithm="HS256",
    )
    with pytest.raises(HTTPException) as exc:
        decode_access_token(token)
    assert exc.value.status_code == 401


def test_invalid_signature_is_rejected() -> None:
    now = int(time.time())
    token = jwt.encode(
        {"sub": "u1", "iat": now, "exp": now + 60, "jti": "j1", "ver": 1},
        "a-completely-different-secret-key-0123456789",
        algorithm="HS256",
    )
    with pytest.raises(HTTPException) as exc:
        decode_access_token(token)
    assert exc.value.status_code == 401


@pytest.mark.parametrize("alg", ["HS384", "HS512"])
def test_unexpected_algorithm_is_rejected(alg: str) -> None:
    now = int(time.time())
    token = jwt.encode(
        {"sub": "u1", "iat": now, "exp": now + 60, "jti": "j1", "ver": 1},
        settings.AUTH_SECRET,
        algorithm=alg,
    )
    with pytest.raises(HTTPException) as exc:
        decode_access_token(token)
    assert exc.value.status_code == 401


def test_alg_none_token_is_rejected() -> None:
    import base64
    import json

    b64 = (
        lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    )
    now = int(time.time())
    forged = f"{b64({'alg': 'none', 'typ': 'JWT'})}.{b64({'sub': 'u1', 'iat': now, 'exp': now + 60, 'jti': 'j1', 'ver': 1})}."
    with pytest.raises(HTTPException) as exc:
        decode_access_token(forged)
    assert exc.value.status_code == 401


@pytest.mark.parametrize("missing", ["iat", "exp", "jti", "ver", "sub"])
def test_missing_required_claim_is_rejected(missing: str) -> None:
    now = int(time.time())
    claims = {"sub": "u1", "iat": now, "exp": now + 60, "jti": "j1", "ver": 1}
    claims.pop(missing)
    token = jwt.encode(claims, settings.AUTH_SECRET, algorithm="HS256")
    with pytest.raises(HTTPException) as exc:
        decode_access_token(token)
    assert exc.value.status_code == 401


def test_revoked_inactive_and_cross_site_actor_checks(monkeypatch, tmp_path) -> None:
    from backend.core.database import database_engine, init_database

    db_path = tmp_path / "jwt_actor.db"
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setattr(settings, "SEED", False)
    monkeypatch.setattr(settings, "ENVIRONMENT", "TEST")
    database_engine.cache_clear()
    init_database()

    uid = str(uuid.uuid4())
    now_iso = "2026-01-01T00:00:00+00:00"
    with get_conn() as db:
        db.execute(
            "INSERT INTO sites (site_id, name, environment, created_at) VALUES (:p0,:p1,'SIMULATION',:p2)",
            ("site-a", "Site A", now_iso),
        )
        db.execute(
            "INSERT INTO sites (site_id, name, environment, created_at) VALUES (:p0,:p1,'SIMULATION',:p2)",
            ("site-b", "Site B", now_iso),
        )
        db.execute(
            """INSERT INTO users (user_id, username, full_name, role_name, password_hash, token_version, is_active, created_at)
               VALUES (:p0,'alice','Alice','operator',:p1,2,1,:p2)""",
            (uid, hash_password("Test-Only-Password-123!"), now_iso),
        )
        db.execute(
            "INSERT INTO memberships (user_id, site_id, role_name) VALUES (:p0,'site-a','operator')",
            (uid,),
        )

    valid_tok = create_access_token(uid, 2)
    actor = resolve_actor(valid_tok, "site-a")
    assert actor["site_id"] == "site-a"

    with pytest.raises(HTTPException) as cross:
        resolve_actor(valid_tok, "site-b")
    assert cross.value.status_code == 403

    stale_tok = create_access_token(uid, 1)
    with pytest.raises(HTTPException) as revoked:
        resolve_actor(stale_tok, "site-a")
    assert revoked.value.status_code == 401

    with get_conn() as db:
        db.execute("UPDATE users SET is_active=0 WHERE user_id=:p0", (uid,))
    with pytest.raises(HTTPException) as inactive:
        resolve_actor(valid_tok, "site-a")
    assert inactive.value.status_code == 401
    database_engine.cache_clear()


def test_csrf_rejects_missing_or_unbound_header() -> None:
    session_a = "sess-a"
    session_b = "sess-b"
    cookie_val = csrf(session_a, "nonce-123")

    def _req(sess: str, cookie: str, header: str) -> Request:
        headers = [
            (b"cookie", f"drishya_session={sess}; drishya_csrf={cookie}".encode()),
            (b"x-csrf-token", header.encode()),
        ]
        return Request(
            {"type": "http", "method": "POST", "path": "/", "headers": headers}
        )

    validate_csrf(_req(session_a, cookie_val, cookie_val))

    with pytest.raises(HTTPException) as wrong_session:
        validate_csrf(_req(session_b, cookie_val, cookie_val))
    assert wrong_session.value.status_code == 403

    with pytest.raises(HTTPException) as missing_header:
        validate_csrf(_req(session_a, cookie_val, ""))
    assert missing_header.value.status_code == 403
