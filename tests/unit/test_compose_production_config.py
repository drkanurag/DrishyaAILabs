"""Regression test for Finding 02: compose migrate service satisfies production validation."""

from __future__ import annotations

import secrets
from pathlib import Path

from backend.app.config import Settings

ROOT = Path(__file__).resolve().parents[2]


def _make_test_secret() -> str:
    return secrets.token_urlsafe(32)


def test_compose_migrate_service_defines_redis_url() -> None:
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    migrate_block = compose.split("  migrate:", 1)[1].split("  backend:", 1)[0]
    assert "REDIS_URL:" in migrate_block
    assert "AUTH_SECRET:" in migrate_block
    assert "DRISHYA_CORS_ORIGINS:" in migrate_block


def test_production_settings_require_redis_url(monkeypatch) -> None:
    secret = _make_test_secret()
    db_password = _make_test_secret()
    monkeypatch.setenv("AUTH_SECRET", secret)
    s = Settings()
    s.ENVIRONMENT = "PRODUCTION"
    s.DATABASE_URL = (
        f"postgresql+psycopg://drishya_app:{db_password}@postgres:5432/drishya"
    )
    s.AUTH_SECRET = secret
    s.AUTH_SECRET_EXPLICIT = True
    s.DEMO_PASSWORD = None
    s.SEED = False
    s.CORS_ORIGINS = ["https://plant.example.com"]
    s.REDIS_URL = None
    try:
        s.validate()
    except RuntimeError as exc:
        assert "Redis" in str(exc)
    else:
        raise AssertionError("Expected RuntimeError when REDIS_URL is missing in PRODUCTION")
    s.REDIS_URL = "redis://redis:6379/0"
    s.validate()
