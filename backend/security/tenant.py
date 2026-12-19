"""Multi-tenant isolation (PostgreSQL RLS context), 5-role RBAC, and strict BOLA/IDOR block scoping."""

from __future__ import annotations

import enum
from collections.abc import Callable

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.logging_config import ProblemException
from backend.security.auth import decode_access_token


class UserRole(str, enum.Enum):
    SAAS_SUPER_ADMIN = "SAAS_SUPER_ADMIN"
    DRDA_ADMIN = "DRDA_ADMIN"
    BLOCK_ENGINEER = "BLOCK_ENGINEER"
    FIELD_STAFF = "FIELD_STAFF"
    PUBLIC_CITIZEN = "PUBLIC_CITIZEN"


class AuthenticatedPrincipal(BaseModel):
    """Verified caller identity matching frontend AuthUser contract."""

    userId: str
    email: str
    fullName: str
    role: UserRole
    tenantId: str
    assignedBlockCode: str | None = Field(default=None)
    tokenJti: str = Field(default="", exclude=True)


_bearer_scheme = HTTPBearer(auto_error=False)


async def apply_rls_tenant_context(session: AsyncSession, tenant_id: str) -> None:
    """Bind PostgreSQL session-local tenant context enforced by native RLS policies.

    Uses parameterized set_config(..., true) (transaction-scoped equivalent of SET LOCAL)
    to eliminate any SQL injection vector while guaranteeing tenant isolation.
    """
    clean_tid = (tenant_id or "").strip()
    if not clean_tid or len(clean_tid) > 64:
        raise ProblemException(
            status=400,
            title="Invalid Tenant Context",
            detail="A valid tenant identifier is required for database scoping.",
            code="INVALID_TENANT_CONTEXT",
        )
    await session.execute(
        text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
        {"tenant_id": clean_tid},
    )


async def get_current_principal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> AuthenticatedPrincipal:
    """Extract and cryptographically verify the RS256 Bearer token."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise ProblemException(
            status=401,
            title="Authentication Required",
            detail="Missing or malformed Authorization Bearer token.",
            code="AUTH_REQUIRED",
        )

    payload = decode_access_token(credentials.credentials)
    try:
        role = UserRole(str(payload["role"]))
    except ValueError as exc:
        raise ProblemException(
            status=401,
            title="Invalid Role Claim",
            detail="Unrecognized role claim in access token.",
            code="INVALID_ROLE_CLAIM",
        ) from exc

    principal = AuthenticatedPrincipal(
        userId=str(payload["sub"]),
        email=str(payload.get("email", "")),
        fullName=str(payload.get("name", "")),
        role=role,
        tenantId=str(payload["tid"]),
        assignedBlockCode=payload.get("blk"),
        tokenJti=str(payload.get("jti", "")),
    )
    request.state.principal = principal
    return principal


def require_roles(*allowed_roles: UserRole) -> Callable[..., AuthenticatedPrincipal]:
    """FastAPI dependency enforcing RBAC role membership."""
    allowed = set(allowed_roles)

    async def _dependency(
        principal: AuthenticatedPrincipal = Depends(get_current_principal),
    ) -> AuthenticatedPrincipal:
        from backend.security import rust_bridge

        authorized = rust_bridge.check_rbac_and_block_scope(
            principal.role.value,
            [r.value for r in allowed],
            principal.assignedBlockCode,
            None,
        )
        if not authorized:
            raise ProblemException(
                status=403,
                title="Insufficient Role Permissions",
                detail=f"Role '{principal.role.value}' is not authorized for this operation.",
                code="ROLE_FORBIDDEN",
            )
        return principal

    return _dependency


def enforce_block_scope(
    principal: AuthenticatedPrincipal, target_block_code: str | None
) -> None:
    """Enforce object-level BOLA/IDOR isolation for block-scoped engineers and field staff."""
    if principal.role in (UserRole.SAAS_SUPER_ADMIN, UserRole.DRDA_ADMIN):
        return

    assigned = (principal.assignedBlockCode or "").strip()
    target = (target_block_code or "").strip()

    if principal.role == UserRole.PUBLIC_CITIZEN:
        raise ProblemException(
            status=403,
            title="Access Denied",
            detail="Public citizen role cannot access internal block-scoped resources.",
            code="CITIZEN_SCOPE_DENIED",
        )

    if principal.role in (UserRole.BLOCK_ENGINEER, UserRole.FIELD_STAFF):
        if not assigned:
            raise ProblemException(
                status=403,
                title="Block Assignment Missing",
                detail="Account has no assigned block code; access is denied (fail-closed).",
                code="BLOCK_ASSIGNMENT_MISSING",
            )
        if not target or target.upper() != assigned.upper():
            raise ProblemException(
                status=403,
                title="Block Scope Denied",
                detail=(
                    f"Access denied for block '{target or 'UNSPECIFIED'}'. "
                    f"Account is restricted to assigned block '{assigned}'."
                ),
                code="BLOCK_SCOPE_DENIED",
            )
