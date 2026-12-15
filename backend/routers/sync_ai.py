"""Offline Field PWA Sync, Idempotent Inspection Ingestion, CV Photo & Tamil Voice AI Routes."""

from __future__ import annotations

import base64
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, File, Header, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import text

from backend.ai.cv_engine import CivilCvEngine
from backend.ai.sentinel_engine import SecuritySentinelEngine
from backend.ai.voice_engine import TamilVoiceEngine
from backend.db.repositories import (
    AssetRepository,
    TenantRepository,
    resolve_condition_band_from_policy,
)
from backend.db.session import tenant_session_scope
from backend.logging_config import ProblemException
from backend.ml_training.eval_tamil_asr import extract_civil_entities_from_tamil
from backend.security.audit import append_audit_log
from backend.security.sanitizer import (
    scan_untrusted_text,
    validate_and_sanitize_image,
    validate_audio_bytes,
)
from backend.security.tenant import (
    AuthenticatedPrincipal,
    UserRole,
    enforce_block_scope,
    get_current_principal,
    require_roles,
)
from backend.services.storage import build_storage_service_from_settings

router = APIRouter(tags=["sync_and_ai"])

_cv_engine = CivilCvEngine()
_sentinel_engine = SecuritySentinelEngine()
_voice_engine = TamilVoiceEngine()


class SyncInspectionPayload(BaseModel):
    id: str = Field(default="")
    assetUid: str = Field(min_length=2, max_length=96)
    inspectorRole: str = Field(default="FIELD_STAFF")
    timestamp: str
    observedAci: float = Field(ge=0.0, le=100.0)
    voiceNoteTa: str = Field(default="", max_length=4000)
    photoDataUrl: str | None = Field(default=None)
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    gpsAccuracyM: float = Field(default=8.0, ge=0.0, le=5000.0)
    idempotencyKey: str = Field(default="")


def _decode_data_url_bytes(data_url: str) -> bytes:
    raw = (data_url or "").strip()
    if "," in raw and raw.startswith("data:"):
        _, b64 = raw.split(",", 1)
    else:
        b64 = raw
    try:
        return base64.b64decode(b64, validate=True)
    except Exception as exc:
        raise ProblemException(
            status=400,
            title="Invalid Base64 Media",
            detail="photoDataUrl could not be decoded as valid base64.",
            code="INVALID_PHOTO_BASE64",
        ) from exc


def _resolve_inspection_uuid(idempotency_key: str, payload_id: str) -> uuid.UUID:
    for candidate in (idempotency_key, payload_id):
        if candidate:
            try:
                return uuid.UUID(candidate)
            except ValueError:
                return uuid.uuid5(uuid.NAMESPACE_URL, f"kkh25-insp:{candidate}")
    return uuid.uuid4()


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return (fwd or (request.client.host if request.client else ""))[:64]


@router.get("/api/v1/sync/block-snapshot/{block_code}")
async def get_block_snapshot(
    block_code: str,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    enforce_block_scope(principal, block_code)
    async with tenant_session_scope(principal.tenantId) as session:
        assets = await AssetRepository(session).list_assets(
            principal.tenantId, block_code=block_code
        )
        return {
            "blockCode": block_code.upper(),
            "syncedAt": datetime.now(UTC).isoformat(),
            "assets": assets,
        }


@router.post("/api/v1/sync/inspection")
async def sync_inspection(
    payload: SyncInspectionPayload,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: AuthenticatedPrincipal = Depends(
        require_roles(UserRole.DRDA_ADMIN, UserRole.BLOCK_ENGINEER, UserRole.FIELD_STAFF)
    ),
) -> dict[str, Any]:
    insp_uuid = _resolve_inspection_uuid(idempotency_key or payload.idempotencyKey, payload.id)
    captured_dt = (
        datetime.fromisoformat(payload.timestamp.replace("Z", "+00:00"))
        if payload.timestamp
        else datetime.now(UTC)
    )
    if captured_dt.tzinfo is None:
        captured_dt = captured_dt.replace(tzinfo=UTC)

    voice_scan = scan_untrusted_text(payload.voiceNoteTa)

    async with tenant_session_scope(principal.tenantId) as session:
        asset_repo = AssetRepository(session)
        tenant_repo = TenantRepository(session)

        asset = await asset_repo.get_asset_by_uid(principal.tenantId, payload.assetUid)
        if not asset:
            raise ProblemException(
                status=404,
                title="Asset Not Found",
                detail=f"Asset '{payload.assetUid}' not found.",
                code="ASSET_NOT_FOUND",
            )
        enforce_block_scope(principal, asset["blockCode"])

        # Idempotent replay check
        existing_insp = (
            await session.execute(
                text(
                    """
                    SELECT inspection_uuid
                    FROM inspections_log
                    WHERE tenant_id = :tenant_id AND inspection_uuid = :insp_uuid
                    """
                ),
                {"tenant_id": principal.tenantId, "insp_uuid": insp_uuid},
            )
        ).first()
        if existing_insp:
            return {"inspectionId": str(insp_uuid), "asset": asset}

        if not voice_scan.safe:
            await session.execute(
                text(
                    """
                    INSERT INTO security_events (
                        tenant_id, event_type, severity, actor_email, asset_uid,
                        details_ta, details_en, blocked
                    )
                    VALUES (
                        :tenant_id, 'PROMPT_INJECTION', 'HIGH', :actor_email, :asset_uid,
                        'களக் குறிப்பில் பாதுகாப்பற்ற கட்டளை வடிவம் தடுக்கப்பட்டது.',
                        :details_en, TRUE
                    )
                    """
                ),
                {
                    "tenant_id": principal.tenantId,
                    "actor_email": principal.email,
                    "asset_uid": payload.assetUid,
                    "details_en": f"Blocked unsafe voice/note input matching rules: {', '.join(voice_scan.matched_rules)}",
                },
            )
            raise ProblemException(
                status=400,
                title="Unsafe Input Blocked",
                detail="Voice note contains disallowed instruction or script patterns.",
                code="PROMPT_INJECTION_BLOCKED",
            )

        policy = await tenant_repo.get_scoring_policy(principal.tenantId) or {}
        defect_weights = dict(policy.get("defect_severity_weights_json") or {})
        aci_bands = list(policy.get("aci_bands_json") or [])

        photo_url: str | None = None
        photo_sha256: str | None = None
        photo_phash: str | None = None
        cv_result: dict[str, Any] = {"defects": [], "suggestedAci": None, "modelVersion": None}

        if payload.photoDataUrl:
            raw_img = _decode_data_url_bytes(payload.photoDataUrl)
            sanitized_img = validate_and_sanitize_image(raw_img)
            photo_sha256 = sanitized_img.sha256
            photo_phash = sanitized_img.phash
            stored = build_storage_service_from_settings().put_bytes(
                tenant_id=principal.tenantId,
                category="inspections",
                extension="webp",
                payload=sanitized_img.webp_bytes,
                content_type="image/webp",
            )
            photo_url = stored.url
            cv_result = _cv_engine.inspect_image_bytes(
                sanitized_img.webp_bytes, defect_severity_weights=defect_weights
            )

        # Fetch prior pHashes & actor's previous capture for anti-spoof Sentinel checks
        hist_rows = (
            await session.execute(
                text(
                    """
                    SELECT asset_uid, photo_phash
                    FROM inspections_log
                    WHERE tenant_id = :tenant_id AND photo_phash IS NOT NULL
                    ORDER BY captured_at DESC
                    LIMIT 500
                    """
                ),
                {"tenant_id": principal.tenantId},
            )
        ).all()
        historical_phashes = [(str(r[0]), str(r[1])) for r in hist_rows]

        prev_row = (
            await session.execute(
                text(
                    """
                    SELECT gps_lat, gps_lon, captured_at
                    FROM inspections_log
                    WHERE tenant_id = :tenant_id AND inspector_id = CAST(:inspector_id AS uuid)
                    ORDER BY captured_at DESC
                    LIMIT 1
                    """
                ),
                {"tenant_id": principal.tenantId, "inspector_id": principal.userId},
            )
        ).mappings().first()

        centroid = asset["centroid"]
        sentinel_res = _sentinel_engine.evaluate_inspection(
            asset_uid=payload.assetUid,
            actor_email=principal.email,
            captured_at=captured_dt,
            gps_lat=payload.lat,
            gps_lon=payload.lng,
            gps_accuracy_m=payload.gpsAccuracyM,
            asset_centroid_lon=float(centroid[0]),
            asset_centroid_lat=float(centroid[1]),
            photo_phash=photo_phash,
            historical_phashes=historical_phashes,
            previous_capture=dict(prev_row) if prev_row else None,
            policy=policy,
        )

        # Persist any detected threats into security_events
        for threat in sentinel_res["threats"]:
            await session.execute(
                text(
                    """
                    INSERT INTO security_events (
                        tenant_id, event_type, severity, actor_email, asset_uid,
                        anomaly_score, details_ta, details_en, blocked
                    )
                    VALUES (
                        :tenant_id, :event_type, :severity, :actor_email, :asset_uid,
                        :anomaly_score, :details_ta, :details_en, :blocked
                    )
                    """
                ),
                {
                    "tenant_id": principal.tenantId,
                    "event_type": threat["eventType"],
                    "severity": threat["severity"],
                    "actor_email": principal.email,
                    "asset_uid": payload.assetUid,
                    "anomaly_score": threat.get("anomalyScore"),
                    "details_ta": threat["detailsTa"],
                    "details_en": threat["detailsEn"],
                    "blocked": bool(threat["blocked"]),
                },
            )

        extracted_voice = extract_civil_entities_from_tamil(voice_scan.sanitized_text)
        insp_status = "FLAGGED_SPOOF" if sentinel_res["flaggedSpoof"] else "AI_DRAFT"

        await session.execute(
            text(
                """
                INSERT INTO inspections_log (
                    inspection_uuid, tenant_id, asset_uid, inspector_id,
                    captured_at, gps_lat, gps_lon, gps_accuracy_m, geofence_verified,
                    photo_url, photo_sha256, photo_phash, tamil_transcript,
                    extracted_voice_json, ai_defects_json, ai_suggested_aci,
                    cv_model_version, verified_aci, security_risk_score, status
                )
                VALUES (
                    :insp_uuid, :tenant_id, :asset_uid, CAST(:inspector_id AS uuid),
                    :captured_at, :gps_lat, :gps_lon, :gps_accuracy_m, :geofence_verified,
                    :photo_url, :photo_sha256, :photo_phash, :tamil_transcript,
                    CAST(:extracted_voice_json AS jsonb), CAST(:ai_defects_json AS jsonb),
                    :ai_suggested_aci, :cv_model_version, :verified_aci,
                    :security_risk_score, :status
                )
                """
            ),
            {
                "insp_uuid": insp_uuid,
                "tenant_id": principal.tenantId,
                "asset_uid": payload.assetUid,
                "inspector_id": principal.userId,
                "captured_at": captured_dt,
                "gps_lat": payload.lat,
                "gps_lon": payload.lng,
                "gps_accuracy_m": payload.gpsAccuracyM,
                "geofence_verified": sentinel_res["geofenceVerified"],
                "photo_url": photo_url,
                "photo_sha256": photo_sha256,
                "photo_phash": photo_phash,
                "tamil_transcript": voice_scan.sanitized_text,
                "extracted_voice_json": json.dumps(extracted_voice, ensure_ascii=False),
                "ai_defects_json": json.dumps(cv_result.get("defects") or []),
                "ai_suggested_aci": cv_result.get("suggestedAci"),
                "cv_model_version": cv_result.get("modelVersion"),
                "verified_aci": round(payload.observedAci, 1),
                "security_risk_score": sentinel_res["securityRiskScore"],
                "status": insp_status,
            },
        )

        if sentinel_res["flaggedSpoof"]:
            first_msg = sentinel_res["threats"][0]["detailsEn"] if sentinel_res["threats"] else "Spoof detected."
            raise ProblemException(
                status=409,
                title="Inspection Flagged by Security Sentinel",
                detail=first_msg,
                code="SPOOF_DETECTED",
            )

        new_band = resolve_condition_band_from_policy(payload.observedAci, aci_bands)
        current_year = captured_dt.year
        aci_hist = [h for h in (asset.get("aciHistory") or []) if int(h.get("year", 0)) != current_year]
        aci_hist.append({"year": current_year, "aci": round(payload.observedAci, 1)})
        aci_hist.sort(key=lambda h: int(h["year"]))

        await session.execute(
            text(
                """
                UPDATE assets_master
                SET current_aci = :aci,
                    condition_band = :band,
                    photo_url = COALESCE(:photo_url, photo_url),
                    last_inspected_at = :captured_at,
                    aci_history_json = CAST(:aci_history_json AS jsonb),
                    updated_at = NOW()
                WHERE tenant_id = :tenant_id AND asset_uid = :asset_uid
                """
            ),
            {
                "aci": round(payload.observedAci, 1),
                "band": new_band,
                "photo_url": photo_url,
                "captured_at": captured_dt,
                "aci_history_json": json.dumps(aci_hist),
                "tenant_id": principal.tenantId,
                "asset_uid": payload.assetUid,
            },
        )

        await append_audit_log(
            session,
            tenant_id=principal.tenantId,
            actor_user_id=principal.userId,
            actor_role=principal.role.value,
            action="SYNC_FIELD_INSPECTION",
            entity_type="INSPECTION",
            entity_id=str(insp_uuid),
            metadata={
                "asset_uid": payload.assetUid,
                "observed_aci": round(payload.observedAci, 1),
                "geofence_verified": sentinel_res["geofenceVerified"],
            },
            ip_address=_client_ip(request),
        )

        updated_asset = await asset_repo.get_asset_by_uid(principal.tenantId, payload.assetUid)
        return {"inspectionId": str(insp_uuid), "asset": updated_asset or asset}


@router.post("/api/v1/ai/inspect-photo")
async def ai_inspect_photo(
    file: UploadFile = File(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    raw_bytes = await file.read()
    sanitized = validate_and_sanitize_image(raw_bytes)
    async with tenant_session_scope(principal.tenantId) as session:
        policy = await TenantRepository(session).get_scoring_policy(principal.tenantId) or {}
        weights = dict(policy.get("defect_severity_weights_json") or {})
    result = _cv_engine.inspect_image_bytes(
        sanitized.webp_bytes, defect_severity_weights=weights
    )
    return {**result, "photoSha256": sanitized.sha256, "photoPhash": sanitized.phash}


@router.post("/api/v1/ai/transcribe-voice")
async def ai_transcribe_voice(
    file: UploadFile = File(...),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    _ = principal
    raw_bytes = await file.read()
    mime = validate_audio_bytes(raw_bytes)
    return await _voice_engine.transcribe_audio_bytes(
        raw_bytes,
        filename=file.filename or "voice.webm",
        content_type=mime,
    )
