"""Tenant Bootstrap, GIS Asset Registry, HITL ACI Verification, PostGIS MVT Vector Tiles & Media Routes."""

from __future__ import annotations

import mimetypes
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import text

from backend.db.repositories import (
    AssetRepository,
    TenantRepository,
    resolve_condition_band_from_policy,
)
from backend.db.session import tenant_session_scope
from backend.logging_config import ProblemException
from backend.security.audit import append_audit_log
from backend.security.sanitizer import scan_untrusted_text
from backend.security.tenant import (
    AuthenticatedPrincipal,
    UserRole,
    enforce_block_scope,
    get_current_principal,
    require_roles,
)
from backend.services.storage import StorageError, build_storage_service_from_settings

router = APIRouter(tags=["assets"])


class VerifyAciRequest(BaseModel):
    aci: float = Field(ge=0.0, le=100.0)
    note: str | None = Field(default=None, max_length=1000)


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return (fwd or (request.client.host if request.client else ""))[:64]


@router.get("/api/v1/bootstrap")
async def get_bootstrap(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    async with tenant_session_scope(principal.tenantId) as session:
        cfg = await TenantRepository(session).get_bootstrap_config(principal.tenantId)
        if not cfg:
            raise ProblemException(
                status=404,
                title="Tenant Not Configured",
                detail=f"Bootstrap configuration not found for tenant '{principal.tenantId}'.",
                code="TENANT_NOT_FOUND",
            )
        return cfg


@router.get("/api/v1/assets")
async def list_assets(
    block_code: str | None = Query(default=None),
    asset_class: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=120),
    principal: AuthenticatedPrincipal = Depends(
        require_roles(
            UserRole.SAAS_SUPER_ADMIN,
            UserRole.DRDA_ADMIN,
            UserRole.BLOCK_ENGINEER,
            UserRole.FIELD_STAFF,
        )
    ),
) -> list[dict[str, Any]]:
    effective_block = block_code
    if principal.role in (UserRole.BLOCK_ENGINEER, UserRole.FIELD_STAFF) and principal.assignedBlockCode:
        if block_code and block_code.upper() != "ALL":
            enforce_block_scope(principal, block_code)
        effective_block = principal.assignedBlockCode

    async with tenant_session_scope(principal.tenantId) as session:
        return await AssetRepository(session).list_assets(
            principal.tenantId,
            block_code=effective_block,
            asset_class=asset_class,
            search=q,
        )


@router.get("/api/v1/assets/{uid}")
async def get_asset_detail(
    uid: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    async with tenant_session_scope(principal.tenantId) as session:
        asset = await AssetRepository(session).get_asset_by_uid(principal.tenantId, uid)
        if not asset:
            raise ProblemException(
                status=404,
                title="Asset Not Found",
                detail=f"Asset '{uid}' does not exist in your tenant.",
                code="ASSET_NOT_FOUND",
            )
        try:
            enforce_block_scope(principal, asset["blockCode"])
        except ProblemException:
            await session.execute(
                text(
                    """
                    INSERT INTO security_events (
                        tenant_id, event_type, severity, actor_email, asset_uid,
                        details_ta, details_en, blocked
                    )
                    VALUES (
                        :tenant_id, 'BLOCK_SCOPE_DENIED', 'MEDIUM', :actor_email, :asset_uid,
                        'ஒதுக்கப்படாத வட்டார சொத்து அணுகல் முயற்சி தடுக்கப்பட்டது.',
                        'Cross-block object access attempt blocked by BOLA enforcement.',
                        TRUE
                    )
                    """
                ),
                {
                    "tenant_id": principal.tenantId,
                    "actor_email": principal.email,
                    "asset_uid": uid,
                },
            )
            raise
        return asset


@router.patch("/api/v1/assets/{uid}/verify-aci")
async def verify_asset_aci(
    uid: str,
    payload: VerifyAciRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(UserRole.DRDA_ADMIN, UserRole.BLOCK_ENGINEER)
    ),
) -> dict[str, Any]:
    clean_note = ""
    if payload.note:
        scan = scan_untrusted_text(payload.note)
        clean_note = scan.sanitized_text[:1000]

    async with tenant_session_scope(principal.tenantId) as session:
        repo = AssetRepository(session)
        existing = await repo.get_asset_by_uid(principal.tenantId, uid)
        if not existing:
            raise ProblemException(
                status=404,
                title="Asset Not Found",
                detail=f"Asset '{uid}' not found.",
                code="ASSET_NOT_FOUND",
            )
        enforce_block_scope(principal, existing["blockCode"])

        policy = await TenantRepository(session).get_scoring_policy(principal.tenantId)
        aci_bands = (policy or {}).get("aci_bands_json") or []
        new_band = resolve_condition_band_from_policy(payload.aci, aci_bands)

        await session.execute(
            text(
                """
                UPDATE assets_master
                SET current_aci = :aci,
                    condition_band = :band,
                    verified_by_human = TRUE,
                    verified_note = :note,
                    updated_at = NOW()
                WHERE tenant_id = :tenant_id AND asset_uid = :asset_uid
                """
            ),
            {
                "aci": round(payload.aci, 1),
                "band": new_band,
                "note": clean_note or None,
                "tenant_id": principal.tenantId,
                "asset_uid": uid,
            },
        )

        await append_audit_log(
            session,
            tenant_id=principal.tenantId,
            actor_user_id=principal.userId,
            actor_role=principal.role.value,
            action="VERIFY_ASSET_ACI",
            entity_type="ASSET",
            entity_id=uid,
            metadata={
                "previous_aci": existing["currentAci"],
                "verified_aci": round(payload.aci, 1),
                "condition_band": new_band,
                "note": clean_note,
            },
            ip_address=_client_ip(request),
        )

        updated = await repo.get_asset_by_uid(principal.tenantId, uid)
        return updated or existing


@router.get("/api/v1/tiles/{z}/{x}/{y}.pbf")
async def get_vector_tile(
    z: int,
    x: int,
    y: int,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(
            UserRole.SAAS_SUPER_ADMIN,
            UserRole.DRDA_ADMIN,
            UserRole.BLOCK_ENGINEER,
            UserRole.FIELD_STAFF,
        )
    ),
) -> Response:
    """Serve live PostGIS Mapbox Vector Tiles (ST_AsMVT) scoped strictly to caller tenant & block."""
    if z < 0 or z > 20 or x < 0 or y < 0:
        raise ProblemException(
            status=400,
            title="Invalid Tile Coordinates",
            detail="Tile z/x/y coordinates are out of range.",
            code="INVALID_TILE_COORDS",
        )

    block_filter = (
        principal.assignedBlockCode
        if principal.role in (UserRole.BLOCK_ENGINEER, UserRole.FIELD_STAFF) and principal.assignedBlockCode
        else None
    )

    async with tenant_session_scope(principal.tenantId) as session:
        sql = """
            WITH bounds AS (
                SELECT ST_TileEnvelope(:z, :x, :y) AS geom
            ),
            mvt_geom AS (
                SELECT
                    a.asset_uid AS uid,
                    a.asset_type,
                    a.block_code,
                    a.current_aci,
                    a.condition_band,
                    a.predicted_failure_prob,
                    ST_AsMVTGeom(
                        ST_Transform(a.geom, 3857),
                        bounds.geom,
                        4096,
                        256,
                        true
                    ) AS geom
                FROM assets_master a, bounds
                WHERE a.tenant_id = :tenant_id
                  AND a.deleted_at IS NULL
                  AND (CAST(:block_code AS TEXT) IS NULL OR UPPER(a.block_code) = UPPER(CAST(:block_code AS TEXT)))
                  AND ST_Intersects(ST_Transform(a.geom, 3857), bounds.geom)
            )
            SELECT ST_AsMVT(mvt_geom.*, 'assets', 4096, 'geom') AS tile
            FROM mvt_geom
        """
        row = (
            await session.execute(
                text(sql),
                {
                    "z": z,
                    "x": x,
                    "y": y,
                    "tenant_id": principal.tenantId,
                    "block_code": block_filter,
                },
            )
        ).first()
        tile_bytes = bytes(row[0]) if row and row[0] else b""

    return Response(
        content=tile_bytes,
        media_type="application/vnd.mapbox-vector-tile",
        headers={"Cache-Control": "private, max-age=60"},
    )


@router.get("/api/v1/media/{tenant_id}/{category}/{filename}")
async def serve_local_media(
    tenant_id: str,
    category: str,
    filename: str,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(
            UserRole.SAAS_SUPER_ADMIN,
            UserRole.DRDA_ADMIN,
            UserRole.BLOCK_ENGINEER,
            UserRole.FIELD_STAFF,
        )
    ),
) -> Response:
    """Serve path-confined local media strictly scoped to caller's tenant."""
    if principal.role != UserRole.SAAS_SUPER_ADMIN and principal.tenantId != tenant_id:
        raise ProblemException(
            status=403,
            title="Cross-Tenant Media Denied",
            detail="Requested media does not belong to your tenant.",
            code="MEDIA_TENANT_FORBIDDEN",
        )

    storage = build_storage_service_from_settings()
    object_key = f"{tenant_id}/{category}/{filename}"
    try:
        data = storage.get_bytes(object_key)
    except StorageError as exc:
        raise ProblemException(
            status=400,
            title="Invalid Media Path",
            detail=str(exc),
            code="INVALID_MEDIA_KEY",
        ) from exc
    except FileNotFoundError as exc:
        raise ProblemException(
            status=404,
            title="Media Not Found",
            detail="Requested media artifact was not found.",
            code="MEDIA_NOT_FOUND",
        ) from exc

    mime, _ = mimetypes.guess_type(filename)
    return Response(
        content=data,
        media_type=mime or "application/octet-stream",
        headers={"Cache-Control": "private, max-age=3600"},
    )
