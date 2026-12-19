"""Asymmetric RS256 JWT authentication, Argon2id password hashing, rotating refresh cookies, and brute-force lockout."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Response

from backend.config import Settings, get_settings
from backend.logging_config import ProblemException

REFRESH_COOKIE_NAME = "kkh25_refresh_token"
REFRESH_COOKIE_PATH = "/api/v1/auth"


@dataclass(frozen=True)
class KeyMaterial:
    private_pem: str
    public_pem: str


_ephemeral_dev_keys: KeyMaterial | None = None


def get_rsa_key_material(settings: Settings | None = None) -> KeyMaterial:
    """Load RS256 PEM keys from environment, or generate ephemeral in-memory keys in dev/test only."""
    global _ephemeral_dev_keys
    cfg = settings or get_settings()

    if cfg.JWT_PRIVATE_KEY_PEM.strip() and cfg.JWT_PUBLIC_KEY_PEM.strip():
        return KeyMaterial(
            private_pem=cfg.JWT_PRIVATE_KEY_PEM.strip(),
            public_pem=cfg.JWT_PUBLIC_KEY_PEM.strip(),
        )

    if cfg.ENV == "production":
        raise RuntimeError("RS256 JWT_PRIVATE_KEY_PEM and JWT_PUBLIC_KEY_PEM must be set in production.")

    if _ephemeral_dev_keys is None:
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        private_pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("utf-8")
        public_pem = private_key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("utf-8")
        _ephemeral_dev_keys = KeyMaterial(private_pem=private_pem, public_pem=public_pem)

    return _ephemeral_dev_keys


def build_password_hasher(settings: Settings | None = None) -> PasswordHasher:
    cfg = settings or get_settings()
    return PasswordHasher(
        time_cost=cfg.ARGON2_TIME_COST,
        memory_cost=cfg.ARGON2_MEMORY_COST_KIB,
        parallelism=cfg.ARGON2_PARALLELISM,
        hash_len=32,
        salt_len=16,
        type=Type.ID,
    )


def hash_password(plain_password: str, settings: Settings | None = None) -> str:
    if not plain_password or len(plain_password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    return build_password_hasher(settings).hash(plain_password)


def verify_password(
    plain_password: str, password_hash: str, settings: Settings | None = None
) -> tuple[bool, bool]:
    """Verify Argon2id password hash. Returns (is_valid, needs_rehash)."""
    hasher = build_password_hasher(settings)
    try:
        valid = hasher.verify(password_hash, plain_password)
        return valid, hasher.check_needs_rehash(password_hash) if valid else False
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False, False


def create_access_token(
    *,
    user_id: str,
    tenant_id: str,
    email: str,
    full_name: str,
    role: str,
    assigned_block_code: str | None = None,
    settings: Settings | None = None,
) -> tuple[str, int]:
    """Issue a signed RS256 access token. Returns (token, expires_in_seconds)."""
    cfg = settings or get_settings()
    keys = get_rsa_key_material(cfg)
    now = datetime.now(UTC)
    ttl_seconds = cfg.ACCESS_TOKEN_TTL_MIN * 60
    exp = now + timedelta(seconds=ttl_seconds)

    claims: dict[str, Any] = {
        "sub": user_id,
        "tid": tenant_id,
        "email": email,
        "name": full_name,
        "role": role,
        "blk": assigned_block_code,
        "iss": cfg.JWT_ISSUER,
        "aud": cfg.JWT_AUDIENCE,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": str(uuid.uuid4()),
        "typ": "access",
    }
    encoded = jwt.encode(claims, keys.private_pem, algorithm="RS256")
    return encoded, ttl_seconds


def decode_access_token(token: str, settings: Settings | None = None) -> dict[str, Any]:
    """Verify RS256 signature, issuer, audience, and expiry."""
    cfg = settings or get_settings()
    keys = get_rsa_key_material(cfg)
    try:
        payload = jwt.decode(
            token,
            keys.public_pem,
            algorithms=["RS256"],
            issuer=cfg.JWT_ISSUER,
            audience=cfg.JWT_AUDIENCE,
            options={"require": ["sub", "tid", "role", "exp", "iat", "jti"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise ProblemException(
            status=401,
            title="Token Expired",
            detail="Access token has expired. Refresh session or sign in again.",
            code="TOKEN_EXPIRED",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise ProblemException(
            status=401,
            title="Invalid Token",
            detail="Authentication token could not be verified.",
            code="INVALID_TOKEN",
        ) from exc

    if payload.get("typ") != "access":
        raise ProblemException(
            status=401,
            title="Invalid Token Type",
            detail="Bearer token must be an access token.",
            code="INVALID_TOKEN_TYPE",
        )
    return payload


def generate_refresh_token() -> tuple[str, str]:
    """Generate a high-entropy opaque refresh token and its SHA-256 storage digest."""
    raw_token = secrets.token_urlsafe(48)
    return raw_token, hash_refresh_token(raw_token)


def hash_refresh_token(raw_token: str) -> str:
    from backend.security import rust_bridge

    return rust_bridge.sha256_hex(raw_token)


def set_refresh_cookie(
    response: Response, raw_refresh_token: str, settings: Settings | None = None
) -> None:
    cfg = settings or get_settings()
    max_age = cfg.REFRESH_TOKEN_TTL_DAYS * 86400
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_refresh_token,
        max_age=max_age,
        httponly=True,
        secure=cfg.COOKIE_SECURE,
        samesite="strict",
        path=REFRESH_COOKIE_PATH,
        domain=cfg.COOKIE_DOMAIN or None,
    )


def clear_refresh_cookie(response: Response, settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path=REFRESH_COOKIE_PATH,
        domain=cfg.COOKIE_DOMAIN or None,
        httponly=True,
        secure=cfg.COOKIE_SECURE,
        samesite="strict",
    )


def is_account_locked(locked_until: datetime | None, now: datetime | None = None) -> bool:
    if locked_until is None:
        return False
    ref = now or datetime.now(UTC)
    if locked_until.tzinfo is None:
        locked_until = locked_until.replace(tzinfo=UTC)
    return locked_until > ref


def compute_next_lockout(
    current_failed_attempts: int, settings: Settings | None = None, now: datetime | None = None
) -> tuple[int, datetime | None]:
    """Increment failed login attempts and compute locked_until when threshold is reached."""
    cfg = settings or get_settings()
    ref = now or datetime.now(UTC)
    next_count = current_failed_attempts + 1
    if next_count >= cfg.MAX_FAILED_LOGINS:
        return next_count, ref + timedelta(minutes=cfg.LOCKOUT_MINUTES)
    return next_count, None


def _derive_mfa_key(settings: Settings | None = None) -> bytes:
    """Derive a 32-byte AES-256-GCM key from PHONE_HASH_SALT (or JWT key material)."""
    cfg = settings or get_settings()
    seed = (cfg.PHONE_HASH_SALT or cfg.JWT_PRIVATE_KEY_PEM or "kkh25-dev-mfa-key").encode("utf-8")
    return hashlib.sha256(b"kkh25-mfa-v1:" + seed).digest()


def encrypt_mfa_secret(plain_secret: str, settings: Settings | None = None) -> str:
    """Encrypt a TOTP Base32 secret with AES-256-GCM and return base64(nonce + ciphertext)."""
    import base64
    import os
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key = _derive_mfa_key(settings)
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, plain_secret.encode("utf-8"), None)
    return base64.b64encode(nonce + ct).decode("ascii")


def decrypt_mfa_secret(encoded: str, settings: Settings | None = None) -> str:
    """Decrypt a base64(nonce + ciphertext) AES-256-GCM TOTP secret."""
    import base64
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    raw = base64.b64decode(encoded.encode("ascii"))
    nonce, ct = raw[:12], raw[12:]
    key = _derive_mfa_key(settings)
    return AESGCM(key).decrypt(nonce, ct, None).decode("utf-8")
