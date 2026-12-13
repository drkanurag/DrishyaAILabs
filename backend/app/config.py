"""Application configuration loaded from environment variables with production safety checks."""

from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = ROOT_DIR / "database" / "drishya_local.db"

_UNSAFE_SECRETS = {
    "",
    "change-me-in-production",
    "drishya-dev-secret-change-in-prod",
    "secret",
    "dev-secret",
}


class Settings:
    APP_NAME: str = "Drishya Plant Intelligence API"
    VERSION: str = "3.0.0"

    @property
    def ENVIRONMENT(self) -> str:
        return os.getenv("DRISHYA_ENV", "SIMULATION").strip().upper()

    @property
    def IS_PRODUCTION(self) -> bool:
        return self.ENVIRONMENT in {"PRODUCTION", "PROD"}

    @property
    def DATABASE_URL(self) -> str:
        return os.getenv("DATABASE_URL", f"sqlite:///{DEFAULT_DB_PATH}").strip()

    @property
    def REDIS_URL(self) -> str:
        return os.getenv("REDIS_URL", "").strip()

    @property
    def AUTH_SECRET(self) -> str:
        return os.getenv("AUTH_SECRET") or os.getenv("DRISHYA_JWT_SECRET", "drishya-dev-secret-change-in-prod")

    @property
    def JWT_SECRET(self) -> str:
        return self.AUTH_SECRET

    @property
    def ACCESS_TOKEN_TTL_MINUTES(self) -> int:
        return int(os.getenv("DRISHYA_ACCESS_TOKEN_TTL_MINUTES", "20"))

    @property
    def TOKEN_TTL_SECONDS(self) -> int:
        return int(os.getenv("DRISHYA_TOKEN_TTL_SECONDS", str(self.ACCESS_TOKEN_TTL_MINUTES * 60)))

    @property
    def SEED_DEMO_ACCOUNTS(self) -> bool:
        flag = os.getenv("DRISHYA_SEED_DEMO_ACCOUNTS", "true").strip().lower() in {"1", "true", "yes"}
        return self.ENVIRONMENT == "SIMULATION" and flag and not self.IS_PRODUCTION

    @property
    def ALLOW_DEMO_HEADER_BYPASS(self) -> bool:
        """Backward-compatible opt-in only for SIMULATION unit/integration tests when explicitly enabled."""
        flag = os.getenv("DRISHYA_ALLOW_DEMO_HEADER", "false").strip().lower() in {"1", "true", "yes"}
        return self.ENVIRONMENT == "SIMULATION" and flag and not self.IS_PRODUCTION

    @property
    def MAX_REQUEST_BYTES(self) -> int:
        return int(os.getenv("DRISHYA_MAX_REQUEST_BYTES", str(2 * 1024 * 1024)))

    @property
    def RATE_LIMIT_PER_MIN(self) -> int:
        return int(os.getenv("DRISHYA_RATE_LIMIT_PER_MIN", "240"))

    @property
    def INGEST_RATE_LIMIT_PER_MIN(self) -> int:
        return int(os.getenv("DRISHYA_INGEST_RATE_LIMIT_PER_MIN", "120"))

    @property
    def COOKIE_SECURE(self) -> bool:
        default = "true" if self.IS_PRODUCTION else "false"
        return os.getenv("DRISHYA_COOKIE_SECURE", default).strip().lower() in {"1", "true", "yes"}

    @property
    def COOKIE_SAMESITE(self) -> str:
        return os.getenv("DRISHYA_COOKIE_SAMESITE", "lax").strip().lower()

    @property
    def CORS_ORIGINS(self) -> list[str]:
        origins = [
            o.strip()
            for o in os.getenv("DRISHYA_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
            if o.strip()
        ]
        return [o for o in origins if o != "*"]

    @property
    def TRUSTED_ORIGINS(self) -> list[str]:
        raw = os.getenv("DRISHYA_TRUSTED_ORIGINS", "")
        if raw.strip():
            return [o.strip() for o in raw.split(",") if o.strip() and o.strip() != "*"]
        return self.CORS_ORIGINS

    @property
    def LLM_PROVIDER(self) -> str:
        return os.getenv("DRISHYA_LLM_PROVIDER", "").strip().lower()

    @property
    def LLM_API_KEY(self) -> str:
        return os.getenv("DRISHYA_LLM_API_KEY", "").strip()

    @property
    def LLM_MODEL(self) -> str:
        return os.getenv("DRISHYA_LLM_MODEL", "").strip()

    def validate_startup(self) -> None:
        """Fail fast if production mode is started with unsafe defaults."""
        if not self.IS_PRODUCTION:
            return
        if self.AUTH_SECRET in _UNSAFE_SECRETS or len(self.AUTH_SECRET) < 32:
            raise RuntimeError(
                "Unsafe AUTH_SECRET/DRISHYA_JWT_SECRET detected in PRODUCTION mode. "
                "Provide a strong secret of at least 32 characters."
            )
        if self.DATABASE_URL.startswith("sqlite"):
            raise RuntimeError("SQLite is not permitted as the database in PRODUCTION mode; configure PostgreSQL.")
        if not self.CORS_ORIGINS:
            raise RuntimeError("DRISHYA_CORS_ORIGINS must explicitly list allowed frontend origins in PRODUCTION mode.")


settings = Settings()
