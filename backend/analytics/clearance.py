"""PostGIS Spatial Clearance, DLP Warranty Lockout & Duplicate-Work Detection Engine.

Reads `spatial_buffer_meters` and `duplicate_lookback_months` strictly from the tenant's
`tenant_scoring_policies` row. Returns verbatim `ClearanceVerdict` objects matching
`packages/shared-core/src/types/domain.ts`.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


def _parse_iso_date(val: Any) -> date | None:
    if isinstance(val, date):
        return val
    if not val:
        return None
    try:
        return date.fromisoformat(str(val)[:10])
    except ValueError:
        return None


def evaluate_clearance_rules(
    *,
    asset_uid: str,
    proposed_scheme: str,
    estimated_repair_lakhs: float,
    candidate_works: list[dict[str, Any]],
    duplicate_lookback_months: int,
    as_of_date: date | None = None,
) -> dict[str, Any]:
    """Pure deterministic clearance evaluator producing RED / AMBER / GREEN verdicts.

    Each item in `candidate_works` must contain:
      - `work`: mapped frontend `WorkRecord` dict
      - `asset_uid`: str (owner asset of the work)
      - `distance_meters`: float (0.0 for the same asset, >0 for nearby PostGIS overlap)
    """
    today = as_of_date or date.today()
    lookback_cutoff = today - timedelta(days=int(duplicate_lookback_months * 30.4375))

    # 1. Check RED_DLP_LOCKOUT first (strictest governance safeguard)
    active_dlp_matches: list[tuple[int, float, str, dict[str, Any]]] = []
    for item in candidate_works:
        work = item["work"]
        exp_dt = _parse_iso_date(work.get("dlpExpiryDate"))
        if exp_dt is not None and exp_dt >= today:
            remaining_days = (exp_dt - today).days
            active_dlp_matches.append(
                (
                    remaining_days,
                    float(item.get("distance_meters") or 0.0),
                    str(item["asset_uid"]),
                    work,
                )
            )

    if active_dlp_matches:
        # Prioritize same-asset active DLP, then longest remaining DLP
        active_dlp_matches.sort(key=lambda tup: (0 if tup[2] == asset_uid else 1, -tup[0]))
        rem_days, dist_m, conflict_uid, conflict_work = active_dlp_matches[0]
        savings = round(
            max(float(estimated_repair_lakhs or 0.0), float(conflict_work.get("costLakhs") or 0.0)),
            2,
        )
        same_asset = conflict_uid == asset_uid
        reason_ta = (
            f"ஒப்பந்த உத்தரவாதக் காலம் (DLP) இன்னும் {rem_days} நாட்கள் செயலில் உள்ளது "
            f"({conflict_work['scheme']} / ஒப்பந்ததாரர்: {conflict_work['contractor']}). "
            f"புதிய {proposed_scheme} நிதி ஒதுக்கீடு தடுக்கப்பட்டது."
            if same_asset
            else f"{dist_m:.1f} மீட்டர் சுற்றளவில் உள்ள {conflict_uid} சொத்தில் DLP உத்தரவாதம் "
            f"({rem_days} நாட்கள்) செயலில் உள்ளதால் {proposed_scheme} பணி தடுக்கப்பட்டது."
        )
        reason_en = (
            f"Active Defect Liability Period ({rem_days} days remaining under {conflict_work['scheme']}, "
            f"contractor: {conflict_work['contractor']}). New {proposed_scheme} funding is locked out."
            if same_asset
            else f"Overlapping asset {conflict_uid} within {dist_m:.1f}m has active DLP "
            f"({rem_days} days remaining). New {proposed_scheme} sanction blocked."
        )
        return {
            "status": "RED_DLP_LOCKOUT",
            "assetUid": asset_uid,
            "proposedScheme": proposed_scheme,
            "conflictingWork": conflict_work,
            "conflictingAssetUid": conflict_uid,
            "remainingDlpDays": rem_days,
            "overlapDistanceMeters": round(dist_m, 2),
            "potentialSavingsLakhs": savings,
            "reasonTa": reason_ta,
            "reasonEn": reason_en,
        }

    # 2. Check AMBER_DUPLICATE_RISK (recent work within tenant duplicate_lookback_months)
    recent_matches: list[tuple[date, float, str, dict[str, Any]]] = []
    for item in candidate_works:
        work = item["work"]
        comp_dt = _parse_iso_date(work.get("completedDate"))
        if comp_dt is not None and comp_dt >= lookback_cutoff:
            recent_matches.append(
                (
                    comp_dt,
                    float(item.get("distance_meters") or 0.0),
                    str(item["asset_uid"]),
                    work,
                )
            )

    if recent_matches:
        recent_matches.sort(key=lambda tup: (0 if tup[2] == asset_uid else 1, -tup[0].toordinal()))
        comp_dt, dist_m, conflict_uid, conflict_work = recent_matches[0]
        months_ago = max(1, round((today - comp_dt).days / 30.4375))
        savings = round(
            max(float(estimated_repair_lakhs or 0.0), float(conflict_work.get("costLakhs") or 0.0)),
            2,
        )
        reason_ta = (
            f"கடந்த {months_ago} மாதங்களுக்குள் ({conflict_work['scheme']}, {comp_dt.isoformat()}) "
            f"{conflict_uid} சொத்தில் பணி முடிந்துள்ளதால் இரட்டை நிதி அபாயம் உள்ளது ({dist_m:.1f} மீ)."
        )
        reason_en = (
            f"Duplicate-work risk: {conflict_work['scheme']} work completed {months_ago} month(s) ago "
            f"({comp_dt.isoformat()}) on {conflict_uid} within {dist_m:.1f}m buffer (policy lookback: {duplicate_lookback_months} months)."
        )
        return {
            "status": "AMBER_DUPLICATE_RISK",
            "assetUid": asset_uid,
            "proposedScheme": proposed_scheme,
            "conflictingWork": conflict_work,
            "conflictingAssetUid": conflict_uid,
            "remainingDlpDays": 0,
            "overlapDistanceMeters": round(dist_m, 2),
            "potentialSavingsLakhs": savings,
            "reasonTa": reason_ta,
            "reasonEn": reason_en,
        }

    # 3. GREEN_CLEARED
    return {
        "status": "GREEN_CLEARED",
        "assetUid": asset_uid,
        "proposedScheme": proposed_scheme,
        "conflictingWork": None,
        "conflictingAssetUid": None,
        "remainingDlpDays": 0,
        "overlapDistanceMeters": 0.0,
        "potentialSavingsLakhs": 0.0,
        "reasonTa": f"{proposed_scheme} திட்டத்திற்கு தடையில்லா அனுமதி வழங்கப்பட்டது (செயலில் உள்ள DLP அல்லது இரட்டைப் பணி எதுவும் இல்லை).",
        "reasonEn": f"Cleared for {proposed_scheme} sanction (no active DLP lockouts or overlapping recent works within policy buffer).",
    }


async def run_postgis_spatial_clearance(
    session: AsyncSession,
    *,
    tenant_id: str,
    asset_uid: str,
    proposed_scheme: str,
    proposed_geometry: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute parameterized PostGIS ST_DWithin spatial clearance query against PostgreSQL."""
    from sqlalchemy import text

    from backend.db.repositories import TenantRepository, map_work_row

    policy = await TenantRepository(session).get_scoring_policy(tenant_id)
    if not policy:
        raise ValueError(f"Tenant scoring policy not configured for '{tenant_id}'.")

    buffer_m = float(policy["spatial_buffer_meters"])
    lookback_months = int(policy["duplicate_lookback_months"])

    target_row = (
        await session.execute(
            text(
                """
                SELECT asset_uid, estimated_repair_cost_inr, ST_AsGeoJSON(geom) AS geom_geojson
                FROM assets_master
                WHERE tenant_id = :tenant_id
                  AND asset_uid = :asset_uid
                  AND deleted_at IS NULL
                """
            ),
            {"tenant_id": tenant_id, "asset_uid": asset_uid},
        )
    ).mappings().first()

    if not target_row:
        raise LookupError(f"Asset '{asset_uid}' not found in tenant '{tenant_id}'.")

    geom_json_str = json.dumps(proposed_geometry) if proposed_geometry else str(target_row["geom_geojson"])
    est_lakhs = round(float(target_row["estimated_repair_cost_inr"] or 0.0) / 100000.0, 2)

    nearby_works = (
        await session.execute(
            text(
                """
                WITH target_geom AS (
                    SELECT ST_SetSRID(ST_GeomFromGeoJSON(:target_geojson), 4326) AS g
                )
                SELECT
                    w.*,
                    a.asset_uid AS matched_asset_uid,
                    ST_Distance(a.geom::geography, tg.g::geography) AS distance_meters
                FROM works_ledger w
                JOIN assets_master a
                  ON a.asset_uid = w.asset_uid
                 AND a.tenant_id = w.tenant_id
                CROSS JOIN target_geom tg
                WHERE w.tenant_id = :tenant_id
                  AND a.deleted_at IS NULL
                  AND (
                      a.asset_uid = :asset_uid
                      OR ST_DWithin(a.geom::geography, tg.g::geography, :buffer_m)
                  )
                ORDER BY distance_meters ASC, w.dlp_expiry_date DESC
                """
            ),
            {
                "tenant_id": tenant_id,
                "asset_uid": asset_uid,
                "target_geojson": geom_json_str,
                "buffer_m": buffer_m,
            },
        )
    ).mappings().all()

    candidates = [
        {
            "asset_uid": str(r["matched_asset_uid"]),
            "distance_meters": float(r["distance_meters"] or 0.0),
            "work": map_work_row(dict(r)),
        }
        for r in nearby_works
    ]

    return evaluate_clearance_rules(
        asset_uid=asset_uid,
        proposed_scheme=proposed_scheme,
        estimated_repair_lakhs=est_lakhs,
        candidate_works=candidates,
        duplicate_lookback_months=lookback_months,
    )
