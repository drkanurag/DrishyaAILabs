"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = ROOT_DIR / "database" / "drishya_local.db"


class Settings:
    APP_NAME: str = "Drishya Plant Intelligence API"
    VERSION: str = "2.0.0"
    ENVIRONMENT: str = os.getenv("DRISHYA_ENV", "SIMULATION")
    DATABASE_URL: str = os.getenv("DATABASE_URL", f"sqlite:///{DEFAULT_DB_PATH}")
    JWT_SECRET: str = os.getenv("DRISHYA_JWT_SECRET", "drishya-dev-secret-change-in-prod")
    TOKEN_TTL_SECONDS: int = int(os.getenv("DRISHYA_TOKEN_TTL_SECONDS", "28800"))
    MAX_REQUEST_BYTES: int = int(os.getenv("DRISHYA_MAX_REQUEST_BYTES", str(2 * 1024 * 1024)))
    RATE_LIMIT_PER_MIN: int = int(os.getenv("DRISHYA_RATE_LIMIT_PER_MIN", "240"))
    CORS_ORIGINS: list[str] = [
        o.strip()
        for o in os.getenv("DRISHYA_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
        if o.strip()
    ]


settings = Settings()
