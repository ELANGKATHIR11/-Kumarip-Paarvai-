"""Centralized strict configuration powered by pydantic-settings.

Zero hardcoded secrets, domain values, or geographic constants.
Fails fast on startup in ENV=production if critical security settings are absent.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    # Runtime Environment
    ENV: Literal["development", "staging", "production", "test"] = "development"
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = Field(default=8000, ge=1, le=65535)
    LOG_LEVEL: str = "INFO"

    # Database
    DATABASE_URL: str = Field(default="", description="PostgreSQL 16 + PostGIS asyncpg URL")

    # Strict CORS (comma-separated origins; wildcard '*' disallowed for credentialed APIs)
    ALLOWED_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    # S3 / Cloudflare R2 Object Storage
    S3_ENDPOINT_URL: str = ""
    S3_REGION: str = "auto"
    S3_BUCKET: str = "kkh25-media"
    S3_ACCESS_KEY: str = ""
    S3_SECRET_KEY: str = ""
    LOCAL_STORAGE_DIR: str = str(BACKEND_ROOT / "data" / "uploads")

    # Asymmetric RS256 JWT Settings
    JWT_PRIVATE_KEY_PEM: str = ""
    JWT_PUBLIC_KEY_PEM: str = ""
    JWT_ISSUER: str = "kkh25-digital-twin"
    JWT_AUDIENCE: str = "kkh25-web-client"
    ACCESS_TOKEN_TTL_MIN: int = Field(default=15, ge=1, le=120)
    REFRESH_TOKEN_TTL_DAYS: int = Field(default=14, ge=1, le=90)
    COOKIE_SECURE: bool = False
    COOKIE_DOMAIN: str = ""

    # Argon2id & Lockout
    ARGON2_TIME_COST: int = Field(default=3, ge=1, le=16)
    ARGON2_MEMORY_COST_KIB: int = Field(default=65536, ge=8192, le=524288)
    ARGON2_PARALLELISM: int = Field(default=2, ge=1, le=16)
    MAX_FAILED_LOGINS: int = Field(default=5, ge=3, le=20)
    LOCKOUT_MINUTES: int = Field(default=15, ge=1, le=1440)

    # DPDP Salted Phone Hash
    PHONE_HASH_SALT: str = ""

    # Rate Limiting (SlowAPI syntax)
    RATE_LIMIT_DEFAULT: str = "120/minute"
    RATE_LIMIT_AUTH: str = "10/minute"
    RATE_LIMIT_PUBLIC: str = "60/minute"

    # Media, Disk & Scheduler Caps
    MAX_PHOTO_BYTES: int = Field(default=5 * 1024 * 1024, ge=65536, le=25 * 1024 * 1024)
    MAX_AUDIO_BYTES: int = Field(default=10 * 1024 * 1024, ge=65536, le=50 * 1024 * 1024)
    MAX_DATASET_DISK_MB: int = Field(default=450, ge=50, le=500)
    WEATHER_SYNC_INTERVAL_HOURS: int = Field(default=6, ge=1, le=168)
    SENTINEL_SCAN_INTERVAL_MIN: int = Field(default=15, ge=1, le=1440)

    # Artifacts & Data Roots
    DATA_DIR: str = str(BACKEND_ROOT / "data")
    ARTIFACTS_DIR: str = str(BACKEND_ROOT / "artifacts")

    # Optional Cloud AI Keys (Honest UNCONFIGURED status when empty)
    BHASHINI_API_KEY: str = ""
    BHASHINI_USER_ID: str = ""
    BHASHINI_PIPELINE_ID: str = ""
    GROQ_API_KEY: str = ""
    GEMINI_API_KEY: str = ""

    @field_validator("JWT_PRIVATE_KEY_PEM", "JWT_PUBLIC_KEY_PEM", mode="before")
    @classmethod
    def _unescape_pem_newlines(cls, value: str) -> str:
        if isinstance(value, str) and "\\n" in value:
            return value.replace("\\n", "\n")
        return value or ""

    @property
    def allowed_origins_list(self) -> list[str]:
        origins = [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]
        if "*" in origins:
            raise ValueError("Wildcard '*' CORS origin is forbidden on credentialed GovTech APIs.")
        return origins

    @property
    def data_path(self) -> Path:
        return Path(self.DATA_DIR).resolve()

    @property
    def artifacts_path(self) -> Path:
        return Path(self.ARTIFACTS_DIR).resolve()

    @property
    def local_storage_path(self) -> Path:
        return Path(self.LOCAL_STORAGE_DIR).resolve()

    @property
    def is_s3_configured(self) -> bool:
        return bool(self.S3_ENDPOINT_URL and self.S3_ACCESS_KEY and self.S3_SECRET_KEY)

    @model_validator(mode="after")
    def _validate_production_security(self) -> Settings:
        # Validate ALLOWED_ORIGINS has no wildcards regardless of env
        _ = self.allowed_origins_list

        if self.ENV == "production":
            missing: list[str] = []
            if not self.DATABASE_URL:
                missing.append("DATABASE_URL")
            if not self.JWT_PRIVATE_KEY_PEM.strip():
                missing.append("JWT_PRIVATE_KEY_PEM")
            if not self.JWT_PUBLIC_KEY_PEM.strip():
                missing.append("JWT_PUBLIC_KEY_PEM")
            if not self.PHONE_HASH_SALT.strip() or len(self.PHONE_HASH_SALT.strip()) < 16:
                missing.append("PHONE_HASH_SALT (>=16 chars)")
            if not self.COOKIE_SECURE:
                missing.append("COOKIE_SECURE=true")
            if missing:
                raise ValueError(
                    f"Production startup blocked — missing required security configuration: {', '.join(missing)}"
                )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
