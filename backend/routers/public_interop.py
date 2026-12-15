"""Public Login-Free Citizen QR Routes, DRDA Ecosystem Interop (KKH-18/24/27/36) & Official Exports."""

from __future__ import annotations

import base64
import csv
import io
import json
import secrets
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import text

from backend.analytics.reports import (
    compute_contractor_durability,
    compute_habitation_gaps,
)
from backend.db.repositories import (
    FRONTEND_TO_DB_ASSET_CLASS,
    AssetRepository,
    GovernanceRepository,
    TenantRepository,
    resolve_condition_band_from_policy,
)
from backend.db.session import get_session_factory, tenant_session_scope
from backend.logging_config import ProblemException
from backend.ml_training.eval_tamil_asr import extract_civil_entities_from_tamil
from backend.scripts.bootstrap_tenant import build_qr_token, geometry_centroid
from backend.security.audit import append_audit_log
from backend.security.sanitizer import (
    hash_phone_number,
    scan_untrusted_text,
    validate_and_sanitize_image,
)
from backend.security.tenant import (
    AuthenticatedPrincipal,
    UserRole,
    apply_rls_tenant_context,
    get_current_principal,
    require_roles,
)
from backend.services.storage import build_storage_service_from_settings

router = APIRouter(tags=["public_and_interop"])


class CitizenReportPayload(BaseModel):
    issueType: str = Field(min_length=2, max_length=120)
    description: str = Field(min_length=3, max_length=2000)
    photoDataUrl: str | None = Field(default=None)
    reporterPhone: str | None = Field(default=None, max_length=24)
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lng: float | None = Field(default=None, ge=-180.0, le=180.0)


class Kkh36WhatsappPayload(BaseModel):
    assetUid: str = Field(min_length=2, max_length=96)
    messageTa: str = Field(min_length=2, max_length=2000)
    senderPhone: str | None = Field(default=None, max_length=24)


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return (fwd or (request.client.host if request.client else ""))[:64]


def build_minimal_pdf_bytes(title: str, lines: list[str]) -> bytes:
    """Generate a valid single-page PDF 1.4 document with zero native binary dependencies."""
    def _escape(s: str) -> str:
        ascii_safe = s.encode("ascii", "replace").decode("ascii")
        return ascii_safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    content_lines = [
        "BT",
        "/F1 14 Tf",
        "50 780 Td",
        f"({_escape(title)}) Tj",
        "/F1 10 Tf",
        "0 -22 Td",
    ]
    for line in lines[:42]:
        content_lines.append(f"({_escape(line)}) Tj")
        content_lines.append("0 -15 Td")
    content_lines.append("ET")
    stream_bytes = "\n".join(content_lines).encode("ascii")

    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        (
            f"5 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream endobj\n"
        ),
    ]

    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(buf.tell())
        buf.write(obj)

    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.write(
        (
            f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return buf.getvalue()


async def _find_asset_tenant_by_qr(session: Any, qr_token: str) -> tuple[str, str] | None:
    """Resolve (tenant_id, asset_uid) across active tenants cleanly under RLS."""
    tenants = await TenantRepository(session).list_public_tenants()
    for t in tenants:
        tid = t["id"]
        await apply_rls_tenant_context(session, tid)
        row = (
            await session.execute(
                text(
                    """
                    SELECT asset_uid
                    FROM assets_master
                    WHERE tenant_id = :tenant_id AND qr_token = :qr_token AND deleted_at IS NULL
                    """
                ),
                {"tenant_id": tid, "qr_token": qr_token},
            )
        ).first()
        if row:
            return tid, str(row[0])
    return None


@router.get("/api/v1/public/asset/{qr_token}")
async def get_public_asset_card(qr_token: str) -> dict[str, Any]:
    session_factory = get_session_factory()
    async with session_factory() as session:
        async with session.begin():
            found = await _find_asset_tenant_by_qr(session, qr_token)
            if not found:
                raise ProblemException(
                    status=404,
                    title="Public Asset Not Found",
                    detail=f"No infrastructure asset matches QR token '{qr_token}'.",
                    code="QR_ASSET_NOT_FOUND",
                )
            tid, asset_uid = found
            await apply_rls_tenant_context(session, tid)

            asset = await AssetRepository(session).get_asset_by_uid(tid, asset_uid)
            boot = await TenantRepository(session).get_bootstrap_config(tid)
            report_rows = (
                await session.execute(
                    text(
                        """
                        SELECT report_id, tracking_code, asset_uid, category, description,
                               photo_url, gps_lat, gps_lon, created_at, status
                        FROM citizen_reports
                        WHERE tenant_id = :tenant_id AND asset_uid = :asset_uid
                        ORDER BY created_at DESC
                        LIMIT 15
                        """
                    ),
                    {"tenant_id": tid, "asset_uid": asset_uid},
                )
            ).mappings().all()

            return {
                "asset": asset,
                "recentReports": [
                    {
                        "id": str(r["report_id"]),
                        "trackingId": str(r["tracking_code"]),
                        "assetUid": str(r["asset_uid"]),
                        "qrToken": qr_token,
                        "issueType": str(r["category"]),
                        "description": str(r["description"]),
                        "photoDataUrl": r["photo_url"],
                        "lat": r["gps_lat"],
                        "lng": r["gps_lon"],
                        "createdAt": r["created_at"].isoformat(),
                        "status": "SUBMITTED",
                    }
                    for r in report_rows
                ],
                "govtBannerTa": (boot or {}).get("govtBannerTa"),
                "govtBannerEn": (boot or {}).get("govtBannerEn"),
            }


@router.post("/api/v1/public/asset/{qr_token}/report")
async def submit_public_asset_report(
    qr_token: str, payload: CitizenReportPayload
) -> dict[str, Any]:
    desc_scan = scan_untrusted_text(payload.description)
    cat_scan = scan_untrusted_text(payload.issueType)
    if not desc_scan.safe or not cat_scan.safe:
        raise ProblemException(
            status=400,
            title="Invalid Grievance Content",
            detail="Grievance text contains disallowed markup or script content.",
            code="UNSAFE_REPORT_TEXT",
        )

    session_factory = get_session_factory()
    async with session_factory() as session:
        async with session.begin():
            found = await _find_asset_tenant_by_qr(session, qr_token)
            if not found:
                raise ProblemException(
                    status=404,
                    title="Public Asset Not Found",
                    detail=f"No infrastructure asset matches QR token '{qr_token}'.",
                    code="QR_ASSET_NOT_FOUND",
                )
            tid, asset_uid = found
            await apply_rls_tenant_context(session, tid)

            photo_url: str | None = None
            if payload.photoDataUrl:
                raw_b64 = payload.photoDataUrl.split(",", 1)[1] if "," in payload.photoDataUrl else payload.photoDataUrl
                sanitized = validate_and_sanitize_image(base64.b64decode(raw_b64))
                stored = build_storage_service_from_settings().put_bytes(
                    tenant_id=tid,
                    category="citizen_reports",
                    extension="webp",
                    payload=sanitized.webp_bytes,
                    content_type="image/webp",
                )
                photo_url = stored.url

            phone_hash = hash_phone_number(payload.reporterPhone) if payload.reporterPhone else None
            tracking_code = f"GRV-{tid.upper()}-{secrets.token_hex(4).upper()}"

            inserted = (
                await session.execute(
                    text(
                        """
                        INSERT INTO citizen_reports (
                            tenant_id, asset_uid, reporter_phone_hash, category,
                            description, photo_url, gps_lat, gps_lon, tracking_code, status
                        )
                        VALUES (
                            :tenant_id, :asset_uid, :phone_hash, :category,
                            :description, :photo_url, :lat, :lng, :tracking_code, 'SUBMITTED'
                        )
                        RETURNING report_id, created_at
                        """
                    ),
                    {
                        "tenant_id": tid,
                        "asset_uid": asset_uid,
                        "phone_hash": phone_hash,
                        "category": cat_scan.sanitized_text[:120],
                        "description": desc_scan.sanitized_text[:2000],
                        "photo_url": photo_url,
                        "lat": payload.lat,
                        "lng": payload.lng,
                        "tracking_code": tracking_code,
                    },
                )
            ).first()

            return {
                "id": str(inserted[0]),
                "trackingId": tracking_code,
                "assetUid": asset_uid,
                "qrToken": qr_token,
                "issueType": cat_scan.sanitized_text[:120],
                "description": desc_scan.sanitized_text[:2000],
                "photoDataUrl": photo_url,
                "lat": payload.lat,
                "lng": payload.lng,
                "createdAt": inserted[1].isoformat(),
                "status": "SUBMITTED",
            }


@router.post("/api/v1/integrations/kkh18/import-survey")
async def import_kkh18_survey(
    geojson: dict[str, Any],
    request: Request,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(UserRole.DRDA_ADMIN, UserRole.BLOCK_ENGINEER)
    ),
) -> dict[str, Any]:
    features = geojson.get("features")
    if geojson.get("type") != "FeatureCollection" or not isinstance(features, list) or not features:
        raise ProblemException(
            status=400,
            title="Invalid KKH-18 GeoJSON",
            detail="Payload must be a non-empty GeoJSON FeatureCollection.",
            code="INVALID_KKH18_GEOJSON",
        )
    if len(features) > 500:
        raise ProblemException(
            status=413,
            title="Import Batch Too Large",
            detail="Maximum 500 GeoJSON features per import request.",
            code="KKH18_BATCH_LIMIT",
        )

    async with tenant_session_scope(principal.tenantId) as session:
        t_repo = TenantRepository(session)
        a_repo = AssetRepository(session)
        boot = await t_repo.get_bootstrap_config(principal.tenantId)
        policy = await t_repo.get_scoring_policy(principal.tenantId) or {}
        aci_bands = list(policy.get("aci_bands_json") or [])
        blocks = (boot or {}).get("blocks") or []
        default_blk = blocks[0] if blocks else {"code": "UNKNOWN", "nameEn": "Unknown", "nameTa": "தெரியவில்லை"}

        imported = 0
        updated = 0
        uids: list[str] = []

        for idx, feat in enumerate(features):
            geom = feat.get("geometry")
            props = feat.get("properties") or {}
            if not isinstance(geom, dict) or geom.get("type") not in ("Point", "LineString", "Polygon"):
                continue

            raw_cls = str(props.get("assetClass") or props.get("asset_class") or "RURAL_ROAD").upper()
            db_type = FRONTEND_TO_DB_ASSET_CLASS.get(raw_cls, "road")
            uid = str(
                props.get("uid")
                or props.get("asset_uid")
                or f"{principal.tenantId.upper()}-KKH18-{secrets.token_hex(4).upper()}"
            )[:96]
            qr_token = build_qr_token(principal.tenantId, uid)
            blk_code = str(props.get("blockCode") or principal.assignedBlockCode or default_blk["code"])
            matched_blk = next((b for b in blocks if b["code"].upper() == blk_code.upper()), default_blk)

            name_en = scan_untrusted_text(str(props.get("nameEn") or props.get("name") or f"KKH-18 Asset #{idx + 1}")).sanitized_text[:240]
            name_ta = scan_untrusted_text(str(props.get("nameTa") or name_en)).sanitized_text[:280]
            aci = max(0.0, min(100.0, float(props.get("currentAci") or 65.0)))
            band = resolve_condition_band_from_policy(aci, aci_bands)
            _lon, _lat = geometry_centroid(geom)

            exists = (
                await session.execute(
                    text("SELECT 1 FROM assets_master WHERE tenant_id = :tid AND asset_uid = :uid"),
                    {"tid": principal.tenantId, "uid": uid},
                )
            ).first()

            await session.execute(
                text(
                    """
                    INSERT INTO assets_master (
                        asset_uid, tenant_id, vp_lgd_code, block_code,
                        block_name_en, block_name_ta, panchayat_name_en, panchayat_name_ta,
                        asset_type, asset_name_en, asset_name_ta, geom,
                        population_served, estimated_repair_cost_inr, qr_token,
                        current_aci, condition_band, imported_from, data_provenance, updated_at
                    )
                    VALUES (
                        :uid, :tid, :vp_lgd, :blk_code,
                        :blk_en, :blk_ta, :pan_en, :pan_ta,
                        :asset_type, :name_en, :name_ta,
                        ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326),
                        :pop, :repair_inr, :qr_token,
                        :aci, :band, 'KKH-18', 'OFFICIAL', NOW()
                    )
                    ON CONFLICT (asset_uid) DO UPDATE SET
                        geom = EXCLUDED.geom,
                        asset_name_en = EXCLUDED.asset_name_en,
                        asset_name_ta = EXCLUDED.asset_name_ta,
                        current_aci = EXCLUDED.current_aci,
                        condition_band = EXCLUDED.condition_band,
                        imported_from = 'KKH-18',
                        updated_at = NOW()
                    """
                ),
                {
                    "uid": uid,
                    "tid": principal.tenantId,
                    "vp_lgd": str(props.get("vpLgdCode") or blk_code),
                    "blk_code": matched_blk["code"],
                    "blk_en": matched_blk["nameEn"],
                    "blk_ta": matched_blk["nameTa"],
                    "pan_en": str(props.get("panchayatEn") or f"{matched_blk['nameEn']} VP"),
                    "pan_ta": str(props.get("panchayatTa") or f"{matched_blk['nameTa']} ஊராட்சி"),
                    "asset_type": db_type,
                    "name_en": name_en,
                    "name_ta": name_ta,
                    "geojson": json.dumps(geom),
                    "pop": int(props.get("citizensServed") or 800),
                    "repair_inr": float(props.get("estimatedRepairLakhs") or 8.0) * 100000.0,
                    "qr_token": qr_token,
                    "aci": aci,
                    "band": band,
                },
            )
            if exists:
                updated += 1
            else:
                imported += 1
            uids.append(uid)

        await append_audit_log(
            session,
            tenant_id=principal.tenantId,
            actor_user_id=principal.userId,
            actor_role=principal.role.value,
            action="KKH18_SURVEY_IMPORT",
            entity_type="IMPORT",
            entity_id=f"kkh18-{len(uids)}",
            metadata={"imported": imported, "updated": updated},
            ip_address=_client_ip(request),
        )

        refreshed = [
            a for a in await a_repo.list_assets(principal.tenantId) if a["uid"] in set(uids)
        ]
        return {"importedCount": imported, "updatedCount": updated, "assets": refreshed}


@router.post("/api/v1/integrations/kkh36/whatsapp-webhook")
async def kkh36_whatsapp_webhook(
    payload: Kkh36WhatsappPayload,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    scan = scan_untrusted_text(payload.messageTa)
    async with tenant_session_scope(principal.tenantId) as session:
        if not scan.safe:
            await session.execute(
                text(
                    """
                    INSERT INTO security_events (
                        tenant_id, event_type, severity, actor_email, asset_uid,
                        details_ta, details_en, blocked
                    )
                    VALUES (
                        :tenant_id, 'PROMPT_INJECTION', 'HIGH', :actor_email, :asset_uid,
                        'KKH-36 வாட்ஸ்அப் செய்தியில் பாதுகாப்பற்ற உள்ளீடு தடுக்கப்பட்டது.',
                        'Blocked prompt-injection or XSS payload in KKH-36 WhatsApp webhook.',
                        TRUE
                    )
                    """
                ),
                {
                    "tenant_id": principal.tenantId,
                    "actor_email": principal.email,
                    "asset_uid": payload.assetUid,
                },
            )
            raise ProblemException(
                status=400,
                title="Unsafe Webhook Payload",
                detail="Message failed prompt-injection / XSS safety screening.",
                code="KKH36_UNSAFE_MESSAGE",
            )

        asset = await AssetRepository(session).get_asset_by_uid(principal.tenantId, payload.assetUid)
        if not asset:
            raise ProblemException(
                status=404,
                title="Asset Not Found",
                detail=f"Asset '{payload.assetUid}' not found.",
                code="ASSET_NOT_FOUND",
            )

        entities = extract_civil_entities_from_tamil(scan.sanitized_text)
        phone_hash = hash_phone_number(payload.senderPhone) if payload.senderPhone else None
        tracking_code = f"WA36-{principal.tenantId.upper()}-{secrets.token_hex(4).upper()}"

        inserted = (
            await session.execute(
                text(
                    """
                    INSERT INTO citizen_reports (
                        tenant_id, asset_uid, reporter_phone_hash, category,
                        description, tracking_code, status
                    )
                    VALUES (
                        :tenant_id, :asset_uid, :phone_hash, :category,
                        :description, :tracking_code, 'SUBMITTED'
                    )
                    RETURNING report_id, created_at
                    """
                ),
                {
                    "tenant_id": principal.tenantId,
                    "asset_uid": payload.assetUid,
                    "phone_hash": phone_hash,
                    "category": str(entities.get("detected_defect") or "WHATSAPP_REPORT"),
                    "description": scan.sanitized_text,
                    "tracking_code": tracking_code,
                },
            )
        ).first()

        await append_audit_log(
            session,
            tenant_id=principal.tenantId,
            actor_user_id=principal.userId,
            actor_role=principal.role.value,
            action="KKH36_WHATSAPP_INGEST",
            entity_type="CITIZEN_REPORT",
            entity_id=str(inserted[0]),
            metadata={"asset_uid": payload.assetUid, "defect": entities.get("detected_defect")},
            ip_address=_client_ip(request),
        )

        return {
            "logId": str(inserted[0]),
            "assetUid": payload.assetUid,
            "status": "INGESTED",
            "receivedAt": inserted[1].isoformat(),
        }


@router.get("/api/v1/integrations/kkh24/habitation-gaps")
async def list_kkh24_habitation_gaps(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> list[dict[str, Any]]:
    async with tenant_session_scope(principal.tenantId) as session:
        boot = await TenantRepository(session).get_bootstrap_config(principal.tenantId)
        assets = await AssetRepository(session).list_assets(principal.tenantId)
        return compute_habitation_gaps(
            assets=assets,
            blocks=(boot or {}).get("blocks") or [],
            schemes=(boot or {}).get("schemes") or [],
        )


@router.get("/api/v1/integrations/kkh27/contractor-durability")
async def list_kkh27_contractor_durability(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
) -> list[dict[str, Any]]:
    async with tenant_session_scope(principal.tenantId) as session:
        assets = await AssetRepository(session).list_assets(principal.tenantId)
        return compute_contractor_durability(assets)


@router.get("/api/v1/exports/gram-sabha-pdf")
async def export_gram_sabha_pdf(
    block_code: str | None = Query(default=None),
    principal: AuthenticatedPrincipal = Depends(
        require_roles(UserRole.DRDA_ADMIN, UserRole.BLOCK_ENGINEER)
    ),
) -> Response:
    async with tenant_session_scope(principal.tenantId) as session:
        boot = await TenantRepository(session).get_bootstrap_config(principal.tenantId)
        assets = await AssetRepository(session).list_assets(
            principal.tenantId, block_code=block_code
        )
        district_en = (boot or {}).get("districtNameEn") or principal.tenantId
        critical_cnt = sum(1 for a in assets if float(a["currentAci"]) < 40.0)
        lines = [
            f"District: {district_en} | Scope: {block_code or 'ALL BLOCKS'}",
            f"Generated UTC: {datetime.now(UTC).isoformat()}",
            f"Total Assets Audited: {len(assets)} | Critical (<40 ACI): {critical_cnt}",
            "-" * 78,
            "UID | Block | Class | ACI | Est. Repair (Lakhs) | Citizens",
        ]
        for a in assets[:35]:
            lines.append(
                f"{a['uid']} | {a['blockEn']} | {a['assetClass']} | {a['currentAci']} | {a['estimatedRepairLakhs']} | {a['citizensServed']}"
            )
        pdf_bytes = build_minimal_pdf_bytes(
            f"Gram Sabha Infrastructure Audit Brief - {district_en}", lines
        )

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="gram-sabha-audit-brief.pdf"'},
    )


@router.get("/api/v1/exports/sasta-audit-pack")
async def export_sasta_audit_pack(
    format: str = Query(default="csv", pattern="^(csv|json)$"),
    principal: AuthenticatedPrincipal = Depends(
        require_roles(UserRole.DRDA_ADMIN, UserRole.BLOCK_ENGINEER)
    ),
) -> Response:
    async with tenant_session_scope(principal.tenantId) as session:
        assets = await AssetRepository(session).list_assets(principal.tenantId)
        audit_proof = await GovernanceRepository(session).verify_tenant_audit_chain(principal.tenantId)

        if format == "json":
            payload = {
                "tenantId": principal.tenantId,
                "generatedAt": datetime.now(UTC).isoformat(),
                "auditChainVerification": audit_proof,
                "assetCount": len(assets),
                "assets": assets,
            }
            return Response(
                content=json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"),
                media_type="application/json",
                headers={"Content-Disposition": 'attachment; filename="sasta-audit-pack.json"'},
            )

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "asset_uid",
                "block_en",
                "asset_class",
                "current_aci",
                "monsoon_failure_risk",
                "estimated_repair_lakhs",
                "citizens_served",
                "works_count",
                "audit_chain_valid",
            ]
        )
        for a in assets:
            writer.writerow(
                [
                    a["uid"],
                    a["blockEn"],
                    a["assetClass"],
                    a["currentAci"],
                    a["monsoonFailureRisk"],
                    a["estimatedRepairLakhs"],
                    a["citizensServed"],
                    len(a.get("workHistory") or []),
                    audit_proof["valid"],
                ]
            )

        return Response(
            content=buf.getvalue().encode("utf-8"),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="sasta-audit-pack.csv"'},
        )
