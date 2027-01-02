import os
import secrets
from pathlib import Path
from urllib.parse import urlsplit

ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings:
    APP_NAME = "Drishya Plant Intelligence API"
    VERSION = "3.0.0"
    ENVIRONMENT = os.getenv("DRISHYA_ENV", "DEVELOPMENT").upper()
    DATABASE_URL = os.getenv(
        "DATABASE_URL", "sqlite:///" + str(ROOT_DIR / "database" / "drishya_local.db")
    )
    MIGRATION_DATABASE_URL = os.getenv("MIGRATION_DATABASE_URL")
    AUTH_SECRET_EXPLICIT = bool(os.getenv("AUTH_SECRET"))
    ALLOW_EPHEMERAL_SECRET = os.getenv("DRISHYA_ALLOW_EPHEMERAL_SECRET") == "1"
    AUTH_SECRET = os.getenv("AUTH_SECRET") or secrets.token_urlsafe(48)
    REDIS_URL = os.getenv("REDIS_URL")
    SEED = os.getenv("DRISHYA_SEED_DEMO") == "1"
    DEMO_PASSWORD = os.getenv("DRISHYA_DEMO_PASSWORD")
    TOKEN_TTL_SECONDS = int(os.getenv("DRISHYA_TOKEN_TTL_SECONDS", "1200"))
    MAX_REQUEST_BYTES = int(os.getenv("DRISHYA_MAX_REQUEST_BYTES", "2097152"))
    # One XLSX workbook at a time. The body is streamed to a temp file.
    MAX_UPLOAD_BYTES = int(os.getenv("DRISHYA_MAX_UPLOAD_BYTES", "15728640"))
    SAGD_DATASET_PATH = os.getenv("DRISHYA_SAGD_DATASET_PATH")
    RATE_LIMIT_PER_MIN = int(os.getenv("DRISHYA_RATE_LIMIT_PER_MIN", "240"))
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-helium").strip() or "gemini-helium"
    DRISHYA_AI_ENABLED = os.getenv("DRISHYA_AI_ENABLED", "false").lower() in {
        "1",
        "true",
        "yes",
    }
    DRISHYA_AI_EXTERNAL_EVIDENCE_ALLOWED = os.getenv(
        "DRISHYA_AI_EXTERNAL_EVIDENCE_ALLOWED", "false"
    ).lower() in {"1", "true", "yes"}
    DRISHYA_AI_TIMEOUT_SECONDS = float(os.getenv("DRISHYA_AI_TIMEOUT_SECONDS", "20"))
    DRISHYA_AI_RATE_LIMIT_PER_MIN = int(
        os.getenv("DRISHYA_AI_RATE_LIMIT_PER_MIN", "12")
    )
    DRISHYA_AI_MAX_OUTPUT_TOKENS = int(
        os.getenv("DRISHYA_AI_MAX_OUTPUT_TOKENS", "1024")
    )
    CORS_ORIGINS = [
        x.strip()
        for x in os.getenv(
            "DRISHYA_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
        ).split(",")
        if x.strip()
    ]

    @property
    def production(self):
        return self.ENVIRONMENT == "PRODUCTION"

    def validate(self):
        if (
            self.ENVIRONMENT not in {"DEVELOPMENT", "SIMULATION", "TEST", "PRODUCTION"}
            or min(
                self.MAX_REQUEST_BYTES, self.MAX_UPLOAD_BYTES, self.RATE_LIMIT_PER_MIN
            )
            < 1
            or not 0 < self.TOKEN_TTL_SECONDS <= 3600
        ):
            raise RuntimeError("Invalid environment or session lifetime")
        if (
            self.ENVIRONMENT != "TEST"
            and not self.ALLOW_EPHEMERAL_SECRET
            and not (os.getenv("AUTH_SECRET") or self.AUTH_SECRET_EXPLICIT)
        ):
            raise RuntimeError(
                "AUTH_SECRET must be set unless DRISHYA_ENV=TEST or DRISHYA_ALLOW_EPHEMERAL_SECRET=1"
            )
        if self.SEED and (self.ENVIRONMENT != "SIMULATION" or not self.DEMO_PASSWORD):
            raise RuntimeError("Explicit simulation and demo password required")
        if not self.CORS_ORIGINS or any(
            "*" in x
            or urlsplit(x).username is not None
            or urlsplit(x).query
            or urlsplit(x).fragment
            or not urlsplit(x).hostname
            or urlsplit(x).path
            or urlsplit(x).scheme not in ("https", "http")
            for x in self.CORS_ORIGINS
        ):
            raise RuntimeError("Configure explicit trusted origins")
        if self.production and (
            not self.DATABASE_URL.startswith(
                ("postgresql://", "postgres://", "postgresql+psycopg://")
            )
            or not self.REDIS_URL
            or self.DEMO_PASSWORD
            or not os.getenv("AUTH_SECRET")
            or len(self.AUTH_SECRET) < 32
            or len(set(self.AUTH_SECRET)) < 12
            or "change" in self.AUTH_SECRET.lower()
            or any(not x.startswith("https://") for x in self.CORS_ORIGINS)
        ):
            raise RuntimeError(
                "Production requires PostgreSQL, Redis, strong AUTH_SECRET, HTTPS origins and no demo settings"
            )


settings = Settings()
