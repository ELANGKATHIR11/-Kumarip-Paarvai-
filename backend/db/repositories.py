"""Tenant-scoped async repositories and verbatim frontend domain mappers.

Every query assumes PostgreSQL RLS tenant context is bound via `apply_rls_tenant_context`
and additionally filters explicitly by `tenant_id` (defense in depth).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.security.audit import AuditRowSnapshot, verify_audit_chain_rows

DB_TO_FRONTEND_ASSET_CLASS: dict[str, str] = {
    "road": "RURAL_ROAD",
    "oht": "OHT",
    "drain": "DRAIN",
    "building": "PUBLIC_BUILDING",
    "pond": "POND_TANK",
    "streetlight": "STREETLIGHT",
}

FRONTEND_TO_DB_ASSET_CLASS: dict[str, str] = {v: k for k, v in DB_TO_FRONTEND_ASSET_CLASS.items()}


def resolve_condition_band_from_policy(
    aci: float, aci_bands: list[dict[str, Any]] | None
) -> str:
    if aci_bands:
        ordered = sorted(aci_bands, key=lambda b: float(b.get("minAci", 0)), reverse=True)
        for cfg in ordered:
            if float(cfg["minAci"]) <= aci <= float(cfg["maxAci"]):
                return str(cfg["band"])
        return str(ordered[-1]["band"])
    return "CRITICAL"


def format_dimension_labels(asset_type: str, length_m: float, area_sqm: float) -> tuple[str, str]:
    if asset_type in ("road", "drain"):
        km = length_m / 1000.0
        if km >= 1.0:
            return f"{km:.2f} கி.மீ", f"{km:.2f} km"
        return f"{round(length_m)} மீ", f"{round(length_m)} m"
    if asset_type in ("building", "pond"):
        return f"{round(area_sqm):,} ச.மீ", f"{round(area_sqm):,} sq.m"
    if asset_type == "oht":
        return "மேல்நிலை நீர்த்தேக்கம்", "Overhead Tank"
    return "தெருவிளக்கு அலகு", "Streetlight Unit"


def map_work_row(row: dict[str, Any]) -> dict[str, Any]:
    cost_inr = float(row.get("expenditure_inr") or row.get("sanctioned_cost_inr") or 0.0)
    return {
        "id": str(row["work_id"]),
        "scheme": str(row["scheme_code"]),
        "year": int(row["work_year"]),
        "titleTa": str(row["work_description_ta"] or row["work_description_en"]),
        "titleEn": str(row["work_description_en"]),
        "costLakhs": round(cost_inr / 100000.0, 2),
        "contractor": str(row["contractor_name"]),
        "contractorId": str(row["contractor_id"]),
        "dlpYears": int(row["dlp_years"]),
        "dlpExpiryDate": str(row["dlp_expiry_date"]),
        "billStatus": str(row["bill_status"]),
        "completedDate": str(row["completion_date"]),
    }


def map_asset_row(
    row: dict[str, Any], works: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    raw_geom = row.get("geom_geojson")
    geometry = json.loads(raw_geom) if isinstance(raw_geom, str) else raw_geom
    asset_type = str(row["asset_type"])
    length_m = float(row.get("length_m") or 0.0)
    area_sqm = float(row.get("area_sqm") or 0.0)
    dim_ta, dim_en = format_dimension_labels(asset_type, length_m, area_sqm)
    repair_inr = float(row.get("estimated_repair_cost_inr") or 0.0)
    last_insp = row.get("last_inspected_at")
    last_insp_str = (
        last_insp.date().isoformat()
        if isinstance(last_insp, datetime)
        else (str(last_insp)[:10] if last_insp else None)
    )
    coastal_dist = row.get("coastal_distance_km")

    return {
        "uid": str(row["asset_uid"]),
        "qrToken": str(row["qr_token"]),
        "assetClass": DB_TO_FRONTEND_ASSET_CLASS.get(asset_type, "RURAL_ROAD"),
        "nameTa": str(row["asset_name_ta"] or row["asset_name_en"]),
        "nameEn": str(row["asset_name_en"]),
        "blockCode": str(row["block_code"]),
        "blockTa": str(row["block_name_ta"] or row["block_code"]),
        "blockEn": str(row["block_name_en"] or row["block_code"]),
        "panchayatTa": str(row["panchayat_name_ta"] or row["vp_lgd_code"]),
        "panchayatEn": str(row["panchayat_name_en"] or row["vp_lgd_code"]),
        "habitationTa": str(row["habitation_name_ta"] or ""),
        "habitationEn": str(row["habitation_name_en"] or ""),
        "geometry": geometry,
        "centroid": [
            round(float(row.get("centroid_lon") or 0.0), 6),
            round(float(row.get("centroid_lat") or 0.0), 6),
        ],
        "currentAci": round(float(row["current_aci"]), 1),
        "verifiedByHuman": bool(row.get("verified_by_human", False)),
        "verifiedNote": row.get("verified_note"),
        "monsoonFailureRisk": round(float(row.get("predicted_failure_prob") or 0.0), 3),
        "coastalExposure": bool(coastal_dist is not None and float(coastal_dist) <= 5.0),
        "estimatedRepairLakhs": round(repair_inr / 100000.0, 2),
        "citizensServed": int(row.get("population_served") or 0),
        "lengthOrCapacityTa": dim_ta,
        "lengthOrCapacityEn": dim_en,
        "photoUrl": row.get("photo_url"),
        "lastInspectedDate": last_insp_str,
        "aciHistory": row.get("aci_history_json") or [],
        "shapFactors": row.get("shap_factors_json") or [],
        "workHistory": works if works is not None else [],
        "importedFrom": row.get("imported_from"),
    }


class TenantRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_public_tenants(self) -> list[dict[str, Any]]:
        rows = (
            await self.session.execute(
                text(
                    """
                    SELECT tenant_id, district_name_ta, district_name_en, lgd_district_code
                    FROM tenants
                    WHERE is_active = TRUE
                    ORDER BY district_name_en ASC
                    """
                )
            )
        ).mappings().all()
        return [
            {
                "id": str(r["tenant_id"]),
                "nameTa": str(r["district_name_ta"]),
                "nameEn": str(r["district_name_en"]),
                "districtLgdCode": str(r["lgd_district_code"]),
            }
            for r in rows
        ]

    async def get_scoring_policy(self, tenant_id: str) -> dict[str, Any] | None:
        row = (
            await self.session.execute(
                text(
                    """
                    SELECT *
                    FROM tenant_scoring_policies
                    WHERE tenant_id = :tenant_id
                    """
                ),
                {"tenant_id": tenant_id},
            )
        ).mappings().first()
        return dict(row) if row else None

    async def get_bootstrap_config(self, tenant_id: str) -> dict[str, Any] | None:
        tenant = (
            await self.session.execute(
                text(
                    """
                    SELECT
                        tenant_id, district_name_ta, district_name_en,
                        govt_banner_ta, govt_banner_en,
                        centroid_lat, centroid_lon, default_zoom,
                        snapshot_years_json,
                        ST_XMin(bbox_geom) AS min_lon,
                        ST_YMin(bbox_geom) AS min_lat,
                        ST_XMax(bbox_geom) AS max_lon,
                        ST_YMax(bbox_geom) AS max_lat
                    FROM tenants
                    WHERE tenant_id = :tenant_id AND is_active = TRUE
                    """
                ),
                {"tenant_id": tenant_id},
            )
        ).mappings().first()
        if not tenant:
            return None

        policy = await self.get_scoring_policy(tenant_id)
        blocks_rows = (
            await self.session.execute(
                text(
                    """
                    SELECT
                        code_short, name_ta, name_en, default_zoom,
                        ST_XMin(geom) AS min_lon, ST_YMin(geom) AS min_lat,
                        ST_XMax(geom) AS max_lon, ST_YMax(geom) AS max_lat,
                        ST_X(ST_Centroid(geom)) AS c_lon,
                        ST_Y(ST_Centroid(geom)) AS c_lat
                    FROM lgd_hierarchy
                    WHERE tenant_id = :tenant_id AND level = 'BLOCK'
                    ORDER BY name_en ASC
                    """
                ),
                {"tenant_id": tenant_id},
            )
        ).mappings().all()

        schemes_rows = (
            await self.session.execute(
                text(
                    """
                    SELECT scheme_code, name_ta, name_en
                    FROM reference_schemes
                    WHERE tenant_id = :tenant_id AND is_active = TRUE
                    ORDER BY scheme_code ASC
                    """
                ),
                {"tenant_id": tenant_id},
            )
        ).mappings().all()

        return {
            "tenantId": str(tenant["tenant_id"]),
            "districtNameTa": str(tenant["district_name_ta"]),
            "districtNameEn": str(tenant["district_name_en"]),
            "govtBannerTa": str(tenant["govt_banner_ta"]),
            "govtBannerEn": str(tenant["govt_banner_en"]),
            "mapBbox": [
                float(tenant["min_lon"]),
                float(tenant["min_lat"]),
                float(tenant["max_lon"]),
                float(tenant["max_lat"]),
            ],
            "defaultCenter": [float(tenant["centroid_lon"]), float(tenant["centroid_lat"])],
            "defaultZoom": float(tenant["default_zoom"]),
            "vectorTileUrlTemplate": "/api/v1/tiles/{z}/{x}/{y}.pbf",
            "blocks": [
                {
                    "code": str(b["code_short"]),
                    "nameTa": str(b["name_ta"]),
                    "nameEn": str(b["name_en"]),
                    "bbox": [
                        float(b["min_lon"] or tenant["min_lon"]),
                        float(b["min_lat"] or tenant["min_lat"]),
                        float(b["max_lon"] or tenant["max_lon"]),
                        float(b["max_lat"] or tenant["max_lat"]),
                    ],
                    "center": [
                        float(b["c_lon"] or tenant["centroid_lon"]),
                        float(b["c_lat"] or tenant["centroid_lat"]),
                    ],
                    "zoom": float(b["default_zoom"] or 12.0),
                }
                for b in blocks_rows
            ],
            "schemes": [
                {
                    "code": str(s["scheme_code"]),
                    "nameTa": str(s["name_ta"]),
                    "nameEn": str(s["name_en"]),
                }
                for s in schemes_rows
            ],
            "aciBands": (policy or {}).get("aci_bands_json") or [],
            "snapshotYears": tenant["snapshot_years_json"] or [],
            "capabilities": {
                "monsoonBudgetAgent": True,
                "securitySentinel": True,
                "vectorTiles": True,
                "kkh18Import": True,
                "kkh36Webhook": True,
            },
            "syncedAt": datetime.now(UTC).isoformat(),
        }


class AssetRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_assets(
        self,
        tenant_id: str,
        *,
        block_code: str | None = None,
        asset_class: str | None = None,
        search: str | None = None,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        clauses = ["tenant_id = :tenant_id", "deleted_at IS NULL"]
        params: dict[str, Any] = {"tenant_id": tenant_id, "limit": max(1, min(limit, 5000))}

        if block_code and block_code.upper() != "ALL":
            clauses.append("UPPER(block_code) = UPPER(:block_code)")
            params["block_code"] = block_code
        if asset_class:
            db_type = FRONTEND_TO_DB_ASSET_CLASS.get(asset_class.upper(), asset_class.lower())
            clauses.append("asset_type = :asset_type")
            params["asset_type"] = db_type
        if search and search.strip():
            clauses.append(
                "(asset_uid ILIKE :q OR asset_name_en ILIKE :q OR asset_name_ta ILIKE :q OR panchayat_name_en ILIKE :q)"
            )
            params["q"] = f"%{search.strip()}%"

        where_sql = " AND ".join(clauses)
        asset_rows = (
            await self.session.execute(
                text(
                    f"""
                    SELECT
                        a.*,
                        ST_AsGeoJSON(a.geom) AS geom_geojson,
                        ST_X(ST_Centroid(a.geom)) AS centroid_lon,
                        ST_Y(ST_Centroid(a.geom)) AS centroid_lat
                    FROM assets_master a
                    WHERE {where_sql}
                    ORDER BY a.current_aci ASC, a.asset_uid ASC
                    LIMIT :limit
                    """
                ),
                params,
            )
        ).mappings().all()

        if not asset_rows:
            return []

        uids = [str(r["asset_uid"]) for r in asset_rows]
        work_rows = (
            await self.session.execute(
                text(
                    """
                    SELECT *
                    FROM works_ledger
                    WHERE tenant_id = :tenant_id AND asset_uid = ANY(:uids)
                    ORDER BY work_year DESC, completion_date DESC
                    """
                ),
                {"tenant_id": tenant_id, "uids": uids},
            )
        ).mappings().all()

        works_by_uid: dict[str, list[dict[str, Any]]] = {}
        for w in work_rows:
            works_by_uid.setdefault(str(w["asset_uid"]), []).append(map_work_row(dict(w)))

        return [map_asset_row(dict(r), works_by_uid.get(str(r["asset_uid"]), [])) for r in asset_rows]

    async def get_asset_by_uid(self, tenant_id: str, asset_uid: str) -> dict[str, Any] | None:
        row = (
            await self.session.execute(
                text(
                    """
                    SELECT
                        a.*,
                        ST_AsGeoJSON(a.geom) AS geom_geojson,
                        ST_X(ST_Centroid(a.geom)) AS centroid_lon,
                        ST_Y(ST_Centroid(a.geom)) AS centroid_lat
                    FROM assets_master a
                    WHERE a.tenant_id = :tenant_id
                      AND a.asset_uid = :asset_uid
                      AND a.deleted_at IS NULL
                    """
                ),
                {"tenant_id": tenant_id, "asset_uid": asset_uid},
            )
        ).mappings().first()
        if not row:
            return None

        work_rows = (
            await self.session.execute(
                text(
                    """
                    SELECT *
                    FROM works_ledger
                    WHERE tenant_id = :tenant_id AND asset_uid = :asset_uid
                    ORDER BY work_year DESC, completion_date DESC
                    """
                ),
                {"tenant_id": tenant_id, "asset_uid": asset_uid},
            )
        ).mappings().all()
        return map_asset_row(dict(row), [map_work_row(dict(w)) for w in work_rows])


class GovernanceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def verify_tenant_audit_chain(self, tenant_id: str) -> dict[str, Any]:
        rows = (
            await self.session.execute(
                text(
                    """
                    SELECT
                        log_id, tenant_id, actor_user_id, action, entity_id,
                        metadata_json, prev_hash, row_hash, created_at
                    FROM audit_logs
                    WHERE tenant_id = :tenant_id
                    ORDER BY log_id ASC
                    """
                ),
                {"tenant_id": tenant_id},
            )
        ).mappings().all()

        snapshots = [
            AuditRowSnapshot(
                log_id=int(r["log_id"]),
                tenant_id=str(r["tenant_id"]),
                actor_user_id=str(r["actor_user_id"]),
                action=str(r["action"]),
                entity_id=str(r["entity_id"]),
                metadata_json=dict(r["metadata_json"] or {}),
                prev_hash=str(r["prev_hash"]),
                row_hash=str(r["row_hash"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]
        return verify_audit_chain_rows(snapshots)
