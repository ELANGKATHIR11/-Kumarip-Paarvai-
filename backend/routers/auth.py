"""Authentication, RS256 JWT rotation, brute-force lockout, and public tenant discovery routes."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import text

from backend.config import get_settings
from backend.db.repositories import TenantRepository
from backend.db.session import get_session_factory
from backend.logging_config import ProblemException
from backend.security.audit import append_audit_log
from backend.security.auth import (
    REFRESH_COOKIE_NAME,
    clear_refresh_cookie,
    compute_next_lockout,
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    is_account_locked,
    set_refresh_cookie,
    verify_password,
)
from backend.security.tenant import (
    AuthenticatedPrincipal,
    apply_rls_tenant_context,
    get_current_principal,
)

router = APIRouter(tags=["auth"])


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=256)
    tenantId: str = Field(min_length=2, max_length=64)
    mfaCode: str | None = Field(default=None, max_length=16)


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if fwd:
        return fwd[:64]
    return (request.client.host if request.client else "")[:64]


def _format_auth_user(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "userId": str(row["user_id"]),
        "email": str(row["email"]),
        "fullName": str(row["full_name"]),
        "role": str(row["role"]),
        "tenantId": str(row["tenant_id"]),
        "assignedBlockCode": row.get("assigned_block_code"),
    }


@router.get("/api/v1/public/tenants")
async def list_public_tenants() -> list[dict[str, Any]]:
    session_factory = get_session_factory()
    async with session_factory() as session:
        return await TenantRepository(session).list_public_tenants()


@router.post("/api/v1/auth/login")
async def login(payload: LoginRequest, request: Request, response: Response) -> dict[str, Any]:
    settings = get_settings()
    tenant_id = payload.tenantId.strip()
    email = payload.email.strip().lower()
    ip_addr = _client_ip(request)
    user_agent = (request.headers.get("user-agent") or "")[:300]

    session_factory = get_session_factory()
    async with session_factory() as session:
        async with session.begin():
            await apply_rls_tenant_context(session, tenant_id)

            user_row = (
                await session.execute(
                    text(
                        """
                        SELECT
                            user_id, tenant_id, full_name, email, password_hash,
                            role, assigned_block_code, failed_login_attempts,
                            locked_until, is_active
                        FROM users
                        WHERE tenant_id = :tenant_id AND LOWER(email) = :email
                        FOR UPDATE
                        """
                    ),
                    {"tenant_id": tenant_id, "email": email},
                )
            ).mappings().first()

            if not user_row or not user_row["is_active"]:
                raise ProblemException(
                    status=401,
                    title="Invalid Credentials",
                    detail="Email, password, or district tenant is invalid.",
                    code="INVALID_CREDENTIALS",
                )

            if is_account_locked(user_row["locked_until"]):
                raise ProblemException(
                    status=429,
                    title="Account Temporarily Locked",
                    detail="Too many failed login attempts. Please retry after lockout window.",
                    code="ACCOUNT_LOCKED",
                )

            valid, needs_rehash = verify_password(payload.password, str(user_row["password_hash"]), settings)
            if not valid:
                next_count, locked_until = compute_next_lockout(
                    int(user_row["failed_login_attempts"] or 0), settings
                )
                await session.execute(
                    text(
                        """
                        UPDATE users
                        SET failed_login_attempts = :attempts,
                            locked_until = :locked_until
                        WHERE user_id = :user_id
                        """
                    ),
                    {
                        "attempts": next_count,
                        "locked_until": locked_until,
                        "user_id": user_row["user_id"],
                    },
                )
                raise ProblemException(
                    status=401,
                    title="Invalid Credentials",
                    detail="Email, password, or district tenant is invalid.",
                    code="INVALID_CREDENTIALS",
                )

            # Reset lockout counter & opportunistically rehash Argon2id params
            new_hash = hash_password(payload.password, settings) if needs_rehash else user_row["password_hash"]
            await session.execute(
                text(
                    """
                    UPDATE users
                    SET failed_login_attempts = 0,
                        locked_until = NULL,
                        password_hash = :password_hash
                    WHERE user_id = :user_id
                    """
                ),
                {"password_hash": new_hash, "user_id": user_row["user_id"]},
            )

            access_token, expires_in = create_access_token(
                user_id=str(user_row["user_id"]),
                tenant_id=str(user_row["tenant_id"]),
                email=str(user_row["email"]),
                full_name=str(user_row["full_name"]),
                role=str(user_row["role"]),
                assigned_block_code=user_row.get("assigned_block_code"),
                settings=settings,
            )

            raw_refresh, refresh_hash = generate_refresh_token()
            family_id = uuid.uuid4()
            expires_at = datetime.now(UTC) + timedelta(days=settings.REFRESH_TOKEN_TTL_DAYS)
            await session.execute(
                text(
                    """
                    INSERT INTO refresh_tokens (
                        family_id, tenant_id, user_id, token_hash, expires_at, ip_address, user_agent
                    )
                    VALUES (
                        :family_id, :tenant_id, :user_id, :token_hash, :expires_at, :ip_address, :user_agent
                    )
                    """
                ),
                {
                    "family_id": family_id,
                    "tenant_id": tenant_id,
                    "user_id": user_row["user_id"],
                    "token_hash": refresh_hash,
                    "expires_at": expires_at,
                    "ip_address": ip_addr,
                    "user_agent": user_agent,
                },
            )

            await append_audit_log(
                session,
                tenant_id=tenant_id,
                actor_user_id=str(user_row["user_id"]),
                actor_role=str(user_row["role"]),
                action="AUTH_LOGIN",
                entity_type="USER",
                entity_id=str(user_row["user_id"]),
                metadata={"email": email},
                ip_address=ip_addr,
            )

    set_refresh_cookie(response, raw_refresh, settings)
    return {
        "accessToken": access_token,
        "expiresInSeconds": expires_in,
        "user": _format_auth_user(dict(user_row)),
    }


@router.post("/api/v1/auth/refresh")
async def refresh_session(request: Request, response: Response) -> dict[str, Any]:
    settings = get_settings()
    raw_cookie = request.cookies.get(REFRESH_COOKIE_NAME, "").strip()
    if not raw_cookie:
        raise ProblemException(
            status=401,
            title="Refresh Token Missing",
            detail="No active session cookie was provided.",
            code="REFRESH_MISSING",
        )

    token_digest = hash_refresh_token(raw_cookie)
    ip_addr = _client_ip(request)
    user_agent = (request.headers.get("user-agent") or "")[:300]

    session_factory = get_session_factory()
    # Look up tenant_id for this opaque token hash via non-RLS lookup function or per-tenant lookup
    async with session_factory() as session:
        async with session.begin():
            # Resolve tenant across active tenants cleanly (refresh_tokens is RLS-protected)
            tenants = await TenantRepository(session).list_public_tenants()
            found_row: dict[str, Any] | None = None
            found_tid: str | None = None

            for t in tenants:
                tid = t["id"]
                await apply_rls_tenant_context(session, tid)
                row = (
                    await session.execute(
                        text(
                            """
                            SELECT
                                rt.token_id, rt.family_id, rt.tenant_id, rt.user_id,
                                rt.expires_at, rt.revoked_at,
                                u.full_name, u.email, u.role, u.assigned_block_code, u.is_active
                            FROM refresh_tokens rt
                            JOIN users u ON u.user_id = rt.user_id AND u.tenant_id = rt.tenant_id
                            WHERE rt.token_hash = :token_hash
                            FOR UPDATE
                            """
                        ),
                        {"token_hash": token_digest},
                    )
                ).mappings().first()
                if row:
                    found_row = dict(row)
                    found_tid = tid
                    break

            if not found_row or not found_tid:
                clear_refresh_cookie(response, settings)
                raise ProblemException(
                    status=401,
                    title="Invalid Refresh Session",
                    detail="Refresh token is invalid or expired.",
                    code="REFRESH_INVALID",
                )

            now_utc = datetime.now(UTC)
            if found_row["revoked_at"] is not None:
                # Token reuse detected! Revoke entire family and log high-severity security event.
                await session.execute(
                    text(
                        """
                        UPDATE refresh_tokens
                        SET revoked_at = NOW()
                        WHERE family_id = :family_id AND revoked_at IS NULL
                        """
                    ),
                    {"family_id": found_row["family_id"]},
                )
                await session.execute(
                    text(
                        """
                        INSERT INTO security_events (
                            tenant_id, event_type, severity, actor_email,
                            details_ta, details_en, blocked
                        )
                        VALUES (
                            :tenant_id, 'REFRESH_REUSE', 'HIGH', :actor_email,
                            'மீண்டும் பயன்படுத்தப்பட்ட புதுப்பிப்பு டோக்கன் கண்டறியப்பட்டு அமர்வு முடக்கப்பட்டது.',
                            'Revoked refresh token reuse detected; entire session family invalidated.',
                            TRUE
                        )
                        """
                    ),
                    {"tenant_id": found_tid, "actor_email": found_row["email"]},
                )
                clear_refresh_cookie(response, settings)
                raise ProblemException(
                    status=401,
                    title="Session Revoked",
                    detail="Refresh token reuse detected. Please sign in again.",
                    code="REFRESH_REUSE_DETECTED",
                )

            if found_row["expires_at"] <= now_utc or not found_row["is_active"]:
                clear_refresh_cookie(response, settings)
                raise ProblemException(
                    status=401,
                    title="Session Expired",
                    detail="Refresh session has expired. Please sign in again.",
                    code="REFRESH_EXPIRED",
                )

            # Rotate: revoke current token and issue successor in same family
            await session.execute(
                text("UPDATE refresh_tokens SET revoked_at = NOW() WHERE token_id = :token_id"),
                {"token_id": found_row["token_id"]},
            )
            new_raw, new_hash = generate_refresh_token()
            new_exp = now_utc + timedelta(days=settings.REFRESH_TOKEN_TTL_DAYS)
            await session.execute(
                text(
                    """
                    INSERT INTO refresh_tokens (
                        family_id, tenant_id, user_id, token_hash, expires_at, ip_address, user_agent
                    )
                    VALUES (
                        :family_id, :tenant_id, :user_id, :token_hash, :expires_at, :ip_address, :user_agent
                    )
                    """
                ),
                {
                    "family_id": found_row["family_id"],
                    "tenant_id": found_tid,
                    "user_id": found_row["user_id"],
                    "token_hash": new_hash,
                    "expires_at": new_exp,
                    "ip_address": ip_addr,
                    "user_agent": user_agent,
                },
            )

            access_token, expires_in = create_access_token(
                user_id=str(found_row["user_id"]),
                tenant_id=found_tid,
                email=str(found_row["email"]),
                full_name=str(found_row["full_name"]),
                role=str(found_row["role"]),
                assigned_block_code=found_row.get("assigned_block_code"),
                settings=settings,
            )

    set_refresh_cookie(response, new_raw, settings)
    return {
        "accessToken": access_token,
        "expiresInSeconds": expires_in,
        "user": _format_auth_user(found_row),
    }


@router.post("/api/v1/auth/logout", status_code=204)
async def logout(
    request: Request,
    response: Response,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> Response:
    settings = get_settings()
    raw_cookie = request.cookies.get(REFRESH_COOKIE_NAME, "").strip()
    session_factory = get_session_factory()
    async with session_factory() as session, session.begin():
        await apply_rls_tenant_context(session, principal.tenantId)
        if raw_cookie:
            await session.execute(
                text(
                    """
                        UPDATE refresh_tokens
                        SET revoked_at = NOW()
                        WHERE tenant_id = :tenant_id AND token_hash = :token_hash
                        """
                ),
                {
                    "tenant_id": principal.tenantId,
                    "token_hash": hash_refresh_token(raw_cookie),
                },
            )
        await append_audit_log(
            session,
            tenant_id=principal.tenantId,
            actor_user_id=principal.userId,
            actor_role=principal.role.value,
            action="AUTH_LOGOUT",
            entity_type="USER",
            entity_id=principal.userId,
            metadata={"email": principal.email},
            ip_address=_client_ip(request),
        )

    clear_refresh_cookie(response, settings)
    response.status_code = 204
    return response


@router.get("/api/v1/auth/me")
async def get_me(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    return principal.model_dump()


class MfaVerifyRequest(BaseModel):
    secret: str = Field(min_length=16, max_length=128)
    code: str = Field(min_length=6, max_length=8)


@router.post("/api/v1/auth/mfa/enroll")
async def enroll_mfa(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    """Generate a TOTP RFC 6238 secret and 10 single-use recovery codes via Rust/PyO3.

    Persists the secret encrypted with AES-256-GCM and recovery codes as SHA-256 hashes.
    """
    from backend.security import rust_bridge
    from backend.security.auth import encrypt_mfa_secret

    if not rust_bridge.RUST_CORE_AVAILABLE:
        raise ProblemException(
            status=503,
            title="MFA Engine Unavailable",
            detail="Compiled Rust PyO3 module 'kkh25_core' is required for TOTP MFA.",
            code="MFA_ENGINE_UNAVAILABLE",
        )
    secret = rust_bridge.generate_totp_secret()
    recovery_codes = rust_bridge.generate_recovery_codes(10)
    secret_enc = encrypt_mfa_secret(secret)
    recovery_hashes = [rust_bridge.sha256_hex(c) for c in recovery_codes]

    session_factory = get_session_factory()
    async with session_factory() as session, session.begin():
        await apply_rls_tenant_context(session, principal.tenantId)
        await session.execute(
            text(
                """
                UPDATE users
                SET mfa_secret_enc = :secret_enc,
                    mfa_recovery_hashes = CAST(:recovery_hashes AS json),
                    mfa_enabled = false
                WHERE tenant_id = :tenant_id AND user_id = :user_id
                """
            ),
            {
                "secret_enc": secret_enc,
                "recovery_hashes": __import__("json").dumps(recovery_hashes),
                "tenant_id": principal.tenantId,
                "user_id": principal.userId,
            },
        )

    otpauth_uri = (
        f"otpauth://totp/KKH25:{principal.email}?secret={secret}&issuer=KKH25-DRDA&digits=6&period=30"
    )
    return {
        "secret": secret,
        "otpauthUri": otpauth_uri,
        "recoveryCodes": recovery_codes,
        "persisted": True,
    }


@router.post("/api/v1/auth/mfa/verify")
async def verify_mfa(
    payload: MfaVerifyRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    """Verify a 6-digit TOTP code against the encrypted stored secret and activate MFA."""
    from backend.security import rust_bridge
    from backend.security.auth import decrypt_mfa_secret

    if not rust_bridge.RUST_CORE_AVAILABLE:
        raise ProblemException(
            status=503,
            title="MFA Engine Unavailable",
            detail="Compiled Rust PyO3 module 'kkh25_core' is required for TOTP MFA.",
            code="MFA_ENGINE_UNAVAILABLE",
        )

    secret_to_verify = payload.secret
    session_factory = get_session_factory()
    async with session_factory() as session, session.begin():
        await apply_rls_tenant_context(session, principal.tenantId)
        row = (
            await session.execute(
                text(
                    """
                    SELECT mfa_secret_enc FROM users
                    WHERE tenant_id = :tenant_id AND user_id = :user_id
                    """
                ),
                {"tenant_id": principal.tenantId, "user_id": principal.userId},
            )
        ).mappings().first()
        if row and row["mfa_secret_enc"]:
            secret_to_verify = decrypt_mfa_secret(str(row["mfa_secret_enc"]))

        valid = rust_bridge.verify_totp_code(secret_to_verify, payload.code, skew_steps=1)
        if not valid:
            raise ProblemException(
                status=401,
                title="Invalid MFA Code",
                detail="The 6-digit TOTP verification code is invalid or expired.",
                code="INVALID_MFA_CODE",
            )
        await session.execute(
            text(
                """
                UPDATE users SET mfa_enabled = true
                WHERE tenant_id = :tenant_id AND user_id = :user_id
                """
            ),
            {"tenant_id": principal.tenantId, "user_id": principal.userId},
        )
    return {"verified": True, "mfaEnabled": True, "userId": principal.userId}
