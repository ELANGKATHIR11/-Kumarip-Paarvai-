"""Externalized Multi-Tenant Bootstrap & Ingestion CLI (Zero Hardcoded Domain Constants).

Capabilities:
  1. Upserts tenant metadata, scoring policy, reference schemes, and LGD block hierarchy
     from an external JSON profile (`--tenant-config`).
  2. Ingests real Overpass GeoJSON features (`--osm-geojson`) into `assets_master` with
     PostGIS geographic length/area calculations.
  3. Ingests real Open-Meteo ERA5 + forecast weather CSV (`--weather-csv`) into
     `weather_observations`.
  4. Ingests real/sample works ledger (`--works-csv`) and inspections (`--inspections-csv`).
  5. Optional standalone generator (`--generate-sample-ledger-csv <out_dir>`) deriving
     CSV files strictly from real downloaded OSM geometries + tenant config, explicitly
     tagged `data_provenance = 'SAMPLE_INGESTED'`.
  6. Provisions initial `DRDA_ADMIN` user using `BOOTSTRAP_ADMIN_EMAIL` /
     `BOOTSTRAP_ADMIN_PASSWORD` from `.env` or generating a high-entropy random password
     printed ONCE to stderr (never hardcoded or stored in plaintext).
  7. Appends genesis `BOOTSTRAP_TENANT` hash-chained audit block and verifies integrity.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import os
import secrets
import sys
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.services.weather_sync import parse_weather_csv, upsert_weather_rows

OSM_TO_DB_ASSET_TYPE: dict[str, str] = {
    "RURAL_ROAD": "road",
    "OHT": "oht",
    "DRAIN": "drain",
    "PUBLIC_BUILDING": "building",
    "POND_TANK": "pond",
    "STREETLIGHT": "streetlight",
}

ASSET_TYPE_LABELS_TA: dict[str, str] = {
    "road": "கிராமப்புற சாலை",
    "oht": "மேல்நிலை நீர்த்தேக்கத் தொட்டி",
    "drain": "மழைநீர் வடிகால்",
    "building": "பொதுக் கட்டிடம்",
    "pond": "ஊரணி / குளம்",
    "streetlight": "தெருவிளக்கு",
}

ASSET_TYPE_LABELS_EN: dict[str, str] = {
    "road": "Rural Road",
    "oht": "Overhead Tank",
    "drain": "Stormwater Drain",
    "building": "Public Building",
    "pond": "Village Pond",
    "streetlight": "Streetlight",
}


def load_tenant_config(path: Path | str) -> dict[str, Any]:
    cfg_path = Path(path)
    if not cfg_path.is_file():
        raise FileNotFoundError(f"Tenant config JSON not found: {cfg_path}")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    required = [
        "tenant_id",
        "district_name_en",
        "district_name_ta",
        "govt_banner_en",
        "govt_banner_ta",
        "state_code",
        "lgd_district_code",
        "map_bbox",
        "centroid_lat",
        "centroid_lon",
        "blocks",
        "schemes",
        "scoring_policy",
    ]
    missing = [k for k in required if k not in cfg]
    if missing:
        raise ValueError(f"Tenant config missing required keys: {', '.join(missing)}")
    return cfg


def geometry_centroid(geometry: dict[str, Any]) -> tuple[float, float]:
    """Compute simple (lon, lat) centroid for GeoJSON Point / LineString / Polygon."""
    gtype = geometry.get("type")
    coords = geometry.get("coordinates")
    if gtype == "Point" and isinstance(coords, list) and len(coords) >= 2:
        return float(coords[0]), float(coords[1])
    if gtype == "LineString" and isinstance(coords, list) and coords:
        xs = [float(pt[0]) for pt in coords]
        ys = [float(pt[1]) for pt in coords]
        return sum(xs) / len(xs), sum(ys) / len(ys)
    if gtype == "Polygon" and isinstance(coords, list) and coords and coords[0]:
        ring = coords[0]
        xs = [float(pt[0]) for pt in ring]
        ys = [float(pt[1]) for pt in ring]
        return sum(xs) / len(xs), sum(ys) / len(ys)
    return 0.0, 0.0


def assign_block_for_point(lon: float, lat: float, blocks: list[dict[str, Any]]) -> dict[str, Any]:
    """Assign a feature coordinate to a tenant block using dynamic config bboxes & centers."""
    if not blocks:
        raise ValueError("Tenant config defines zero blocks.")

    for blk in blocks:
        bbox = blk.get("bbox")
        if bbox and len(bbox) == 4:
            min_lon, min_lat, max_lon, max_lat = map(float, bbox)
            if min_lon <= lon <= max_lon and min_lat <= lat <= max_lat:
                return blk

    def _dist_sq(blk: dict[str, Any]) -> float:
        center = blk.get("center") or [0.0, 0.0]
        return (float(center[0]) - lon) ** 2 + (float(center[1]) - lat) ** 2

    return min(blocks, key=_dist_sq)


def build_asset_uid(tenant_id: str, db_asset_type: str, osm_type: str, osm_id: Any) -> str:
    prefix = tenant_id.upper().replace("_", "-")
    type_code = db_asset_type[:3].upper()
    return f"{prefix}-{type_code}-{str(osm_type)[:1].upper()}{osm_id}"


def build_qr_token(tenant_id: str, asset_uid: str) -> str:
    digest = hashlib.sha256(f"{tenant_id}:{asset_uid}".encode()).hexdigest()[:12].upper()
    return f"QR-{tenant_id.upper()}-{digest}"


def select_balanced_osm_features(
    features: list[dict[str, Any]], max_assets: int
) -> list[dict[str, Any]]:
    """Deterministically select a balanced cross-class sample of real OSM geometries."""
    if max_assets <= 0 or len(features) <= max_assets:
        return list(features)

    buckets: dict[str, list[dict[str, Any]]] = {}
    for feat in features:
        props = feat.get("properties") or {}
        cls = str(props.get("asset_class") or "RURAL_ROAD")
        buckets.setdefault(cls, []).append(feat)

    # Sort each class deterministically by hashed OSM ID (named features prioritized first)
    for cls, items in buckets.items():
        items.sort(
            key=lambda f: (
                0 if not str((f.get("properties") or {}).get("name_en", "")).startswith(cls) else 1,
                hashlib.sha256(str(f.get("id", "")).encode("utf-8")).hexdigest(),
            )
        )

    selected: list[dict[str, Any]] = []
    class_order = sorted(buckets.keys())
    idx_map = {c: 0 for c in class_order}

    while len(selected) < max_assets:
        added_round = False
        for cls in class_order:
            i = idx_map[cls]
            if i < len(buckets[cls]) and len(selected) < max_assets:
                selected.append(buckets[cls][i])
                idx_map[cls] = i + 1
                added_round = True
        if not added_round:
            break

    return selected


def resolve_condition_band(aci: float, aci_bands: list[dict[str, Any]]) -> str:
    ordered = sorted(aci_bands, key=lambda b: float(b.get("minAci", 0)), reverse=True)
    for cfg in ordered:
        if float(cfg["minAci"]) <= aci <= float(cfg["maxAci"]):
            return str(cfg["band"])
    return str(ordered[-1]["band"]) if ordered else "CRITICAL"


def _deterministic_unit_float(seed: str) -> float:
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") / float(0xFFFFFFFF)


def generate_sample_ledger_csvs(
    *,
    tenant_cfg: dict[str, Any],
    osm_geojson_path: Path | str,
    out_dir: Path | str,
    max_assets: int = 250,
) -> dict[str, Any]:
    """Generate sample works & inspections CSVs strictly from real downloaded OSM GeoJSON.

    Explicitly marks rows with `data_provenance=SAMPLE_INGESTED` so official ledgers
    and sample bootstrapped ledgers are always auditable and distinct.
    """
    geo_path = Path(osm_geojson_path)
    if not geo_path.is_file():
        raise FileNotFoundError(f"OSM GeoJSON not found: {geo_path}")

    geojson = json.loads(geo_path.read_text(encoding="utf-8"))
    raw_features = geojson.get("features") or []
    features = select_balanced_osm_features(raw_features, max_assets)

    tenant_id = str(tenant_cfg["tenant_id"])
    blocks = list(tenant_cfg["blocks"])
    schemes = list(tenant_cfg["schemes"])
    if not schemes:
        raise ValueError("Tenant config defines zero schemes.")

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    works_csv_path = out_path / f"{tenant_id}_sample_works_ledger.csv"
    inspections_csv_path = out_path / f"{tenant_id}_sample_inspections_log.csv"

    today = date.today()
    works_rows: list[dict[str, Any]] = []
    inspection_rows: list[dict[str, Any]] = []

    for idx, feat in enumerate(features):
        props = feat.get("properties") or {}
        geom = feat.get("geometry") or {}
        db_type = OSM_TO_DB_ASSET_TYPE.get(str(props.get("asset_class") or ""), "road")
        asset_uid = build_asset_uid(
            tenant_id, db_type, str(props.get("osm_type") or "way"), props.get("osm_id") or idx
        )
        lon, lat = geometry_centroid(geom)
        block = assign_block_for_point(lon, lat, blocks)

        u1 = _deterministic_unit_float(f"work:{asset_uid}")
        u2 = _deterministic_unit_float(f"insp:{asset_uid}")

        # Generate 1 realistic ledger work record for ~75% of selected real OSM assets
        if u1 <= 0.75:
            scheme = schemes[idx % len(schemes)]
            dlp_years = int(scheme.get("default_dlp_years", 3))
            days_ago = int(90 + u1 * 1450)
            completion_dt = today - timedelta(days=days_ago)
            start_dt = completion_dt - timedelta(days=95)
            dlp_expiry = date(
                completion_dt.year + dlp_years,
                completion_dt.month,
                min(completion_dt.day, 28),
            )
            base_cost = {
                "road": 1850000.0,
                "oht": 1420000.0,
                "drain": 780000.0,
                "building": 2250000.0,
                "pond": 950000.0,
                "streetlight": 240000.0,
            }.get(db_type, 800000.0)
            sanctioned = round(base_cost * (0.65 + u2 * 0.85), 2)
            expenditure = round(sanctioned * (0.91 + 0.08 * u1), 2)
            contractor_num = (idx % 12) + 1
            bill_status = (
                "PAID"
                if days_ago > 180
                else ("PART_PAID" if days_ago > 120 else "FINAL_BILL_PENDING")
            )
            type_en = ASSET_TYPE_LABELS_EN.get(db_type, "Rural Asset")
            type_ta = ASSET_TYPE_LABELS_TA.get(db_type, "கிராமச் சொத்து")

            works_rows.append(
                {
                    "work_id": f"WRK-{tenant_id.upper()}-{completion_dt.year}-{idx + 1:04d}",
                    "asset_uid": asset_uid,
                    "scheme_code": scheme["scheme_code"],
                    "work_year": completion_dt.year,
                    "work_description_en": f"{scheme['scheme_code']} Rehabilitation — {type_en} ({block['name_en']})",
                    "work_description_ta": f"{scheme['scheme_code']} சீரமைப்பு — {type_ta} ({block['name_ta']})",
                    "sanctioned_cost_inr": f"{sanctioned:.2f}",
                    "expenditure_inr": f"{expenditure:.2f}",
                    "contractor_id": f"CTR-{tenant_id.upper()}-{contractor_num:03d}",
                    "contractor_name": f"Rural Works Contractor #{contractor_num:02d} ({block['name_en']})",
                    "dlp_years": dlp_years,
                    "start_date": start_dt.isoformat(),
                    "completion_date": completion_dt.isoformat(),
                    "dlp_expiry_date": dlp_expiry.isoformat(),
                    "bill_status": bill_status,
                    "data_provenance": "SAMPLE_INGESTED",
                }
            )

        # Generate baseline field inspection record for ~65% of assets
        if u2 <= 0.65:
            age_factor = u1 * 48.0
            coastal_penalty = 8.0 if block.get("coastal_flag") else 0.0
            aci_val = round(max(22.0, min(94.0, 92.0 - age_factor - coastal_penalty)), 1)
            insp_days_ago = int(5 + u2 * 180)
            captured_dt = datetime.now(UTC) - timedelta(days=insp_days_ago)
            insp_uuid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"kkh25-sample-insp:{tenant_id}:{asset_uid}"))
            inspection_rows.append(
                {
                    "inspection_uuid": insp_uuid,
                    "asset_uid": asset_uid,
                    "captured_at": captured_dt.isoformat(),
                    "gps_lat": f"{lat:.6f}",
                    "gps_lon": f"{lon:.6f}",
                    "gps_accuracy_m": f"{round(4.5 + u1 * 9.0, 1)}",
                    "geofence_verified": "true",
                    "verified_aci": f"{aci_val:.1f}",
                    "status": "VERIFIED" if u1 < 0.82 else "AI_DRAFT",
                    "tamil_transcript": f"{block['name_ta']} கள ஆய்வு பதிவு (ACI {aci_val:.1f})",
                    "data_provenance": "SAMPLE_INGESTED",
                }
            )

    works_fields = [
        "work_id",
        "asset_uid",
        "scheme_code",
        "work_year",
        "work_description_en",
        "work_description_ta",
        "sanctioned_cost_inr",
        "expenditure_inr",
        "contractor_id",
        "contractor_name",
        "dlp_years",
        "start_date",
        "completion_date",
        "dlp_expiry_date",
        "bill_status",
        "data_provenance",
    ]
    with works_csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=works_fields)
        writer.writeheader()
        writer.writerows(works_rows)

    insp_fields = [
        "inspection_uuid",
        "asset_uid",
        "captured_at",
        "gps_lat",
        "gps_lon",
        "gps_accuracy_m",
        "geofence_verified",
        "verified_aci",
        "status",
        "tamil_transcript",
        "data_provenance",
    ]
    with inspections_csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=insp_fields)
        writer.writeheader()
        writer.writerows(inspection_rows)

    return {
        "tenant_id": tenant_id,
        "selected_osm_features": len(features),
        "works_csv": str(works_csv_path),
        "works_count": len(works_rows),
        "inspections_csv": str(inspections_csv_path),
        "inspections_count": len(inspection_rows),
        "data_provenance": "SAMPLE_INGESTED",
    }


async def run_db_bootstrap(
    *,
    tenant_cfg: dict[str, Any],
    osm_geojson_path: Path | None,
    weather_csv_path: Path | None,
    works_csv_path: Path | None,
    inspections_csv_path: Path | None,
    max_assets: int,
    data_provenance: str,
) -> dict[str, Any]:
    """Execute full idempotent PostgreSQL + PostGIS tenant bootstrap under RLS."""
    from sqlalchemy import text

    from backend.db.repositories import GovernanceRepository
    from backend.db.session import get_session_factory
    from backend.security.audit import append_audit_log
    from backend.security.auth import hash_password
    from backend.security.tenant import apply_rls_tenant_context

    tenant_id = str(tenant_cfg["tenant_id"])
    min_lon, min_lat, max_lon, max_lat = map(float, tenant_cfg["map_bbox"])
    policy = tenant_cfg["scoring_policy"]
    aci_bands = list(policy["aci_bands"])
    blocks = list(tenant_cfg["blocks"])
    schemes = list(tenant_cfg["schemes"])

    session_factory = get_session_factory()

    summary: dict[str, Any] = {
        "tenant_id": tenant_id,
        "blocks_upserted": 0,
        "schemes_upserted": 0,
        "assets_upserted": 0,
        "weather_rows_upserted": 0,
        "works_upserted": 0,
        "inspections_upserted": 0,
        "admin_provisioned": False,
        "audit_chain_valid": False,
    }

    generated_password_notice: tuple[str, str] | None = None

    async with session_factory() as session:
        async with session.begin():
            # 1. Upsert tenant registry row (not RLS-restricted)
            await session.execute(
                text(
                    """
                    INSERT INTO tenants (
                        tenant_id, district_name_en, district_name_ta,
                        govt_banner_en, govt_banner_ta, state_code,
                        lgd_district_code, plan_tier, bbox_geom,
                        centroid_lat, centroid_lon, default_zoom,
                        snapshot_years_json, is_active
                    )
                    VALUES (
                        :tenant_id, :district_name_en, :district_name_ta,
                        :govt_banner_en, :govt_banner_ta, :state_code,
                        :lgd_district_code, :plan_tier,
                        ST_MakeEnvelope(:min_lon, :min_lat, :max_lon, :max_lat, 4326),
                        :centroid_lat, :centroid_lon, :default_zoom,
                        CAST(:snapshot_years_json AS jsonb), TRUE
                    )
                    ON CONFLICT (tenant_id) DO UPDATE SET
                        district_name_en = EXCLUDED.district_name_en,
                        district_name_ta = EXCLUDED.district_name_ta,
                        govt_banner_en = EXCLUDED.govt_banner_en,
                        govt_banner_ta = EXCLUDED.govt_banner_ta,
                        bbox_geom = EXCLUDED.bbox_geom,
                        centroid_lat = EXCLUDED.centroid_lat,
                        centroid_lon = EXCLUDED.centroid_lon,
                        default_zoom = EXCLUDED.default_zoom,
                        snapshot_years_json = EXCLUDED.snapshot_years_json,
                        is_active = TRUE
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "district_name_en": tenant_cfg["district_name_en"],
                    "district_name_ta": tenant_cfg["district_name_ta"],
                    "govt_banner_en": tenant_cfg["govt_banner_en"],
                    "govt_banner_ta": tenant_cfg["govt_banner_ta"],
                    "state_code": tenant_cfg["state_code"],
                    "lgd_district_code": str(tenant_cfg["lgd_district_code"]),
                    "plan_tier": str(tenant_cfg.get("plan_tier", "STATE_ENTERPRISE")),
                    "min_lon": min_lon,
                    "min_lat": min_lat,
                    "max_lon": max_lon,
                    "max_lat": max_lat,
                    "centroid_lat": float(tenant_cfg["centroid_lat"]),
                    "centroid_lon": float(tenant_cfg["centroid_lon"]),
                    "default_zoom": float(tenant_cfg.get("default_zoom", 10.5)),
                    "snapshot_years_json": json.dumps(tenant_cfg.get("snapshot_years", [])),
                },
            )

            # Bind PostgreSQL RLS tenant context for all subsequent queries in this transaction
            await apply_rls_tenant_context(session, tenant_id)

            # 2. Upsert dynamic scoring policy
            await session.execute(
                text(
                    """
                    INSERT INTO tenant_scoring_policies (
                        tenant_id, aci_bands_json, defect_severity_weights_json,
                        spatial_buffer_meters, duplicate_lookback_months,
                        default_geofence_meters, max_travel_speed_kmh,
                        phash_hamming_threshold, isolation_forest_contamination,
                        pulp_weights_json, block_equity_cap_ratio, updated_at
                    )
                    VALUES (
                        :tenant_id, CAST(:aci_bands_json AS jsonb), CAST(:defect_weights_json AS jsonb),
                        :spatial_buffer_meters, :duplicate_lookback_months,
                        :default_geofence_meters, :max_travel_speed_kmh,
                        :phash_hamming_threshold, :isolation_forest_contamination,
                        CAST(:pulp_weights_json AS jsonb), :block_equity_cap_ratio, NOW()
                    )
                    ON CONFLICT (tenant_id) DO UPDATE SET
                        aci_bands_json = EXCLUDED.aci_bands_json,
                        defect_severity_weights_json = EXCLUDED.defect_severity_weights_json,
                        spatial_buffer_meters = EXCLUDED.spatial_buffer_meters,
                        duplicate_lookback_months = EXCLUDED.duplicate_lookback_months,
                        default_geofence_meters = EXCLUDED.default_geofence_meters,
                        max_travel_speed_kmh = EXCLUDED.max_travel_speed_kmh,
                        phash_hamming_threshold = EXCLUDED.phash_hamming_threshold,
                        isolation_forest_contamination = EXCLUDED.isolation_forest_contamination,
                        pulp_weights_json = EXCLUDED.pulp_weights_json,
                        block_equity_cap_ratio = EXCLUDED.block_equity_cap_ratio,
                        updated_at = NOW()
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "aci_bands_json": json.dumps(aci_bands, ensure_ascii=False),
                    "defect_weights_json": json.dumps(policy["defect_severity_weights"]),
                    "spatial_buffer_meters": float(policy.get("spatial_buffer_meters", 25.0)),
                    "duplicate_lookback_months": int(policy.get("duplicate_lookback_months", 36)),
                    "default_geofence_meters": float(policy.get("default_geofence_meters", 150.0)),
                    "max_travel_speed_kmh": float(policy.get("max_travel_speed_kmh", 120.0)),
                    "phash_hamming_threshold": int(policy.get("phash_hamming_threshold", 6)),
                    "isolation_forest_contamination": float(
                        policy.get("isolation_forest_contamination", 0.05)
                    ),
                    "pulp_weights_json": json.dumps(policy["pulp_weights"]),
                    "block_equity_cap_ratio": float(policy.get("block_equity_cap_ratio", 0.45)),
                },
            )

            # 3. Upsert reference schemes
            for scheme in schemes:
                await session.execute(
                    text(
                        """
                        INSERT INTO reference_schemes (
                            tenant_id, scheme_code, name_en, name_ta,
                            default_dlp_years, funding_source, is_active
                        )
                        VALUES (
                            :tenant_id, :scheme_code, :name_en, :name_ta,
                            :default_dlp_years, :funding_source, TRUE
                        )
                        ON CONFLICT (tenant_id, scheme_code) DO UPDATE SET
                            name_en = EXCLUDED.name_en,
                            name_ta = EXCLUDED.name_ta,
                            default_dlp_years = EXCLUDED.default_dlp_years,
                            funding_source = EXCLUDED.funding_source,
                            is_active = TRUE
                        """
                    ),
                    {
                        "tenant_id": tenant_id,
                        "scheme_code": str(scheme["scheme_code"]),
                        "name_en": str(scheme["name_en"]),
                        "name_ta": str(scheme["name_ta"]),
                        "default_dlp_years": int(scheme.get("default_dlp_years", 3)),
                        "funding_source": str(scheme.get("funding_source", "STATE")),
                    },
                )
            summary["schemes_upserted"] = len(schemes)

            # 4. Upsert LGD district + blocks
            await session.execute(
                text(
                    """
                    INSERT INTO lgd_hierarchy (
                        tenant_id, lgd_code, level, code_short, name_en, name_ta,
                        parent_lgd_code, population, coastal_flag, default_zoom, geom
                    )
                    VALUES (
                        :tenant_id, :lgd_code, 'DISTRICT', :code_short, :name_en, :name_ta,
                        NULL, :population, FALSE, :default_zoom,
                        ST_Multi(ST_MakeEnvelope(:min_lon, :min_lat, :max_lon, :max_lat, 4326))
                    )
                    ON CONFLICT (tenant_id, lgd_code) DO UPDATE SET
                        name_en = EXCLUDED.name_en,
                        name_ta = EXCLUDED.name_ta,
                        geom = EXCLUDED.geom
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "lgd_code": str(tenant_cfg["lgd_district_code"]),
                    "code_short": tenant_id.upper(),
                    "name_en": tenant_cfg["district_name_en"],
                    "name_ta": tenant_cfg["district_name_ta"],
                    "population": sum(int(b.get("population", 0)) for b in blocks),
                    "default_zoom": float(tenant_cfg.get("default_zoom", 10.5)),
                    "min_lon": min_lon,
                    "min_lat": min_lat,
                    "max_lon": max_lon,
                    "max_lat": max_lat,
                },
            )

            for blk in blocks:
                b_min_lon, b_min_lat, b_max_lon, b_max_lat = map(float, blk["bbox"])
                await session.execute(
                    text(
                        """
                        INSERT INTO lgd_hierarchy (
                            tenant_id, lgd_code, level, code_short, name_en, name_ta,
                            parent_lgd_code, population, coastal_flag, default_zoom, geom
                        )
                        VALUES (
                            :tenant_id, :lgd_code, 'BLOCK', :code_short, :name_en, :name_ta,
                            :parent_lgd_code, :population, :coastal_flag, :default_zoom,
                            ST_Multi(ST_MakeEnvelope(:min_lon, :min_lat, :max_lon, :max_lat, 4326))
                        )
                        ON CONFLICT (tenant_id, lgd_code) DO UPDATE SET
                            code_short = EXCLUDED.code_short,
                            name_en = EXCLUDED.name_en,
                            name_ta = EXCLUDED.name_ta,
                            population = EXCLUDED.population,
                            coastal_flag = EXCLUDED.coastal_flag,
                            default_zoom = EXCLUDED.default_zoom,
                            geom = EXCLUDED.geom
                        """
                    ),
                    {
                        "tenant_id": tenant_id,
                        "lgd_code": str(blk["lgd_code"]),
                        "code_short": str(blk["code"]),
                        "name_en": str(blk["name_en"]),
                        "name_ta": str(blk["name_ta"]),
                        "parent_lgd_code": str(tenant_cfg["lgd_district_code"]),
                        "population": int(blk.get("population", 0)),
                        "coastal_flag": bool(blk.get("coastal_flag", False)),
                        "default_zoom": float(blk.get("zoom", 12.0)),
                        "min_lon": b_min_lon,
                        "min_lat": b_min_lat,
                        "max_lon": b_max_lon,
                        "max_lat": b_max_lat,
                    },
                )
            summary["blocks_upserted"] = len(blocks)

            # 5. Ingest real Overpass GeoJSON into assets_master with PostGIS calculations
            if osm_geojson_path and osm_geojson_path.is_file():
                geo_payload = json.loads(osm_geojson_path.read_text(encoding="utf-8"))
                selected = select_balanced_osm_features(
                    geo_payload.get("features") or [], max_assets
                )
                for idx, feat in enumerate(selected):
                    props = feat.get("properties") or {}
                    geom = feat.get("geometry") or {}
                    db_type = OSM_TO_DB_ASSET_TYPE.get(str(props.get("asset_class") or ""), "road")
                    asset_uid = build_asset_uid(
                        tenant_id,
                        db_type,
                        str(props.get("osm_type") or "way"),
                        props.get("osm_id") or idx,
                    )
                    qr_token = build_qr_token(tenant_id, asset_uid)
                    lon, lat = geometry_centroid(geom)
                    blk = assign_block_for_point(lon, lat, blocks)

                    raw_name_en = str(props.get("name_en") or "").strip()
                    if not raw_name_en:
                        raw_name_en = f"{ASSET_TYPE_LABELS_EN.get(db_type, 'Asset')} #{idx + 1}"
                    raw_name_ta = str(props.get("name_ta") or "").strip()
                    if not raw_name_ta:
                        raw_name_ta = f"{blk['name_ta']} {ASSET_TYPE_LABELS_TA.get(db_type, 'சொத்து')} #{idx + 1}"

                    coastal_flag = bool(blk.get("coastal_flag", False))
                    # Approximate distance to southern/coastal edge of district bbox
                    dist_south_km = max(0.2, abs(lat - min_lat) * 111.32)
                    coastal_dist_km = round(dist_south_km if coastal_flag else dist_south_km + 6.0, 2)

                    pop_served = max(
                        120,
                        int(
                            (int(blk.get("population", 25000)) / max(20, len(selected)))
                            * (0.6 + _deterministic_unit_float(f"pop:{asset_uid}") * 1.4)
                        ),
                    )
                    base_repair_inr = {
                        "road": 1450000.0,
                        "oht": 980000.0,
                        "drain": 620000.0,
                        "building": 1650000.0,
                        "pond": 740000.0,
                        "streetlight": 180000.0,
                    }.get(db_type, 500000.0)
                    est_repair_inr = round(
                        base_repair_inr * (0.55 + _deterministic_unit_float(f"rep:{asset_uid}") * 0.9),
                        2,
                    )
                    default_aci = 65.0
                    default_band = resolve_condition_band(default_aci, aci_bands)

                    await session.execute(
                        text(
                            """
                            INSERT INTO assets_master (
                                asset_uid, tenant_id, vp_lgd_code, block_code,
                                block_name_en, block_name_ta,
                                panchayat_name_en, panchayat_name_ta,
                                habitation_name_en, habitation_name_ta,
                                asset_type, asset_name_en, asset_name_ta,
                                geom, length_m, area_sqm,
                                population_served, coastal_distance_km, monsoon_runoff_zone,
                                estimated_repair_cost_inr, qr_token,
                                current_aci, condition_band,
                                imported_from, data_provenance, updated_at
                            )
                            VALUES (
                                :asset_uid, :tenant_id, :vp_lgd_code, :block_code,
                                :block_name_en, :block_name_ta,
                                :panchayat_name_en, :panchayat_name_ta,
                                :habitation_name_en, :habitation_name_ta,
                                :asset_type, :asset_name_en, :asset_name_ta,
                                ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326),
                                COALESCE(
                                    CASE
                                        WHEN GeometryType(ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326)) IN ('LINESTRING', 'MULTILINESTRING')
                                        THEN ST_Length(ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326)::geography)
                                        ELSE 0.0
                                    END,
                                    0.0
                                ),
                                COALESCE(
                                    CASE
                                        WHEN GeometryType(ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326)) IN ('POLYGON', 'MULTIPOLYGON')
                                        THEN ST_Area(ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326)::geography)
                                        ELSE 0.0
                                    END,
                                    0.0
                                ),
                                :population_served, :coastal_distance_km, :monsoon_runoff_zone,
                                :estimated_repair_cost_inr, :qr_token,
                                :current_aci, :condition_band,
                                'OSM_OVERPASS', :data_provenance, NOW()
                            )
                            ON CONFLICT (asset_uid) DO UPDATE SET
                                geom = EXCLUDED.geom,
                                length_m = EXCLUDED.length_m,
                                area_sqm = EXCLUDED.area_sqm,
                                block_code = EXCLUDED.block_code,
                                block_name_en = EXCLUDED.block_name_en,
                                block_name_ta = EXCLUDED.block_name_ta,
                                updated_at = NOW()
                            """
                        ),
                        {
                            "asset_uid": asset_uid,
                            "tenant_id": tenant_id,
                            "vp_lgd_code": str(blk["lgd_code"]),
                            "block_code": str(blk["code"]),
                            "block_name_en": str(blk["name_en"]),
                            "block_name_ta": str(blk["name_ta"]),
                            "panchayat_name_en": f"{blk['name_en']} VP",
                            "panchayat_name_ta": f"{blk['name_ta']} ஊராட்சி",
                            "habitation_name_en": str(blk["name_en"]),
                            "habitation_name_ta": str(blk["name_ta"]),
                            "asset_type": db_type,
                            "asset_name_en": raw_name_en[:240],
                            "asset_name_ta": raw_name_ta[:280],
                            "geojson": json.dumps(geom),
                            "population_served": pop_served,
                            "coastal_distance_km": coastal_dist_km,
                            "monsoon_runoff_zone": bool(db_type in ("drain", "pond") or coastal_flag),
                            "estimated_repair_cost_inr": est_repair_inr,
                            "qr_token": qr_token,
                            "current_aci": default_aci,
                            "condition_band": default_band,
                            "data_provenance": data_provenance,
                        },
                    )
                summary["assets_upserted"] = len(selected)

            # 6. Ingest real Open-Meteo weather CSV
            if weather_csv_path and weather_csv_path.is_file():
                w_rows = parse_weather_csv(weather_csv_path)
                summary["weather_rows_upserted"] = await upsert_weather_rows(
                    session, tenant_id, w_rows
                )

            # 7. Ingest works ledger CSV (if provided)
            if works_csv_path and works_csv_path.is_file():
                with works_csv_path.open("r", encoding="utf-8", newline="") as fh:
                    reader = csv.DictReader(fh)
                    w_count = 0
                    for row in reader:
                        await session.execute(
                            text(
                                """
                                INSERT INTO works_ledger (
                                    work_id, tenant_id, asset_uid, scheme_code, work_year,
                                    work_description_en, work_description_ta,
                                    sanctioned_cost_inr, expenditure_inr,
                                    contractor_id, contractor_name, dlp_years,
                                    start_date, completion_date, dlp_expiry_date, bill_status
                                )
                                VALUES (
                                    :work_id, :tenant_id, :asset_uid, :scheme_code, :work_year,
                                    :work_description_en, :work_description_ta,
                                    :sanctioned_cost_inr, :expenditure_inr,
                                    :contractor_id, :contractor_name, :dlp_years,
                                    :start_date, :completion_date, :dlp_expiry_date, :bill_status
                                )
                                ON CONFLICT (work_id) DO UPDATE SET
                                    expenditure_inr = EXCLUDED.expenditure_inr,
                                    bill_status = EXCLUDED.bill_status,
                                    dlp_expiry_date = EXCLUDED.dlp_expiry_date
                                """
                            ),
                            {
                                "work_id": row["work_id"],
                                "tenant_id": tenant_id,
                                "asset_uid": row["asset_uid"],
                                "scheme_code": row["scheme_code"],
                                "work_year": int(row["work_year"]),
                                "work_description_en": row["work_description_en"],
                                "work_description_ta": row["work_description_ta"],
                                "sanctioned_cost_inr": float(row["sanctioned_cost_inr"]),
                                "expenditure_inr": float(row["expenditure_inr"]),
                                "contractor_id": row["contractor_id"],
                                "contractor_name": row["contractor_name"],
                                "dlp_years": int(row["dlp_years"]),
                                "start_date": date.fromisoformat(row["start_date"])
                                if row.get("start_date")
                                else None,
                                "completion_date": date.fromisoformat(row["completion_date"]),
                                "dlp_expiry_date": date.fromisoformat(row["dlp_expiry_date"]),
                                "bill_status": row.get("bill_status") or "PAID",
                            },
                        )
                        w_count += 1
                    summary["works_upserted"] = w_count

            # 8. Ingest inspections CSV (if provided) and sync asset ACI/condition band
            if inspections_csv_path and inspections_csv_path.is_file():
                with inspections_csv_path.open("r", encoding="utf-8", newline="") as fh:
                    reader = csv.DictReader(fh)
                    i_count = 0
                    for row in reader:
                        aci_val = float(row["verified_aci"])
                        band = resolve_condition_band(aci_val, aci_bands)
                        captured_dt = datetime.fromisoformat(row["captured_at"])
                        status_val = row.get("status") or "VERIFIED"
                        await session.execute(
                            text(
                                """
                                INSERT INTO inspections_log (
                                    inspection_uuid, tenant_id, asset_uid, captured_at,
                                    gps_lat, gps_lon, gps_accuracy_m, geofence_verified,
                                    tamil_transcript, ai_suggested_aci, verified_aci, status
                                )
                                VALUES (
                                    CAST(:inspection_uuid AS uuid), :tenant_id, :asset_uid, :captured_at,
                                    :gps_lat, :gps_lon, :gps_accuracy_m, :geofence_verified,
                                    :tamil_transcript, :verified_aci, :verified_aci, :status
                                )
                                ON CONFLICT (inspection_uuid) DO NOTHING
                                """
                            ),
                            {
                                "inspection_uuid": row["inspection_uuid"],
                                "tenant_id": tenant_id,
                                "asset_uid": row["asset_uid"],
                                "captured_at": captured_dt,
                                "gps_lat": float(row["gps_lat"]),
                                "gps_lon": float(row["gps_lon"]),
                                "gps_accuracy_m": float(row.get("gps_accuracy_m") or 8.0),
                                "geofence_verified": str(row.get("geofence_verified", "true")).lower()
                                == "true",
                                "tamil_transcript": row.get("tamil_transcript") or "",
                                "verified_aci": aci_val,
                                "status": status_val,
                            },
                        )
                        await session.execute(
                            text(
                                """
                                UPDATE assets_master
                                SET current_aci = :aci,
                                    condition_band = :band,
                                    verified_by_human = :verified,
                                    last_inspected_at = :captured_at,
                                    updated_at = NOW()
                                WHERE tenant_id = :tenant_id AND asset_uid = :asset_uid
                                """
                            ),
                            {
                                "aci": aci_val,
                                "band": band,
                                "verified": status_val == "VERIFIED",
                                "captured_at": captured_dt,
                                "tenant_id": tenant_id,
                                "asset_uid": row["asset_uid"],
                            },
                        )
                        i_count += 1
                    summary["inspections_upserted"] = i_count

            # 9. Provision initial DRDA_ADMIN user (zero hardcoded password)
            admin_email = (
                os.environ.get("BOOTSTRAP_ADMIN_EMAIL") or f"drda.admin@{tenant_id}.gov.in"
            ).strip().lower()
            existing_admin = (
                await session.execute(
                    text(
                        """
                        SELECT user_id
                        FROM users
                        WHERE tenant_id = :tenant_id AND email = :email
                        """
                    ),
                    {"tenant_id": tenant_id, "email": admin_email},
                )
            ).first()

            if existing_admin:
                actor_id = str(existing_admin[0])
            else:
                env_pw = (os.environ.get("BOOTSTRAP_ADMIN_PASSWORD") or "").strip()
                if env_pw:
                    raw_pw = env_pw
                else:
                    raw_pw = secrets.token_urlsafe(18)
                    generated_password_notice = (admin_email, raw_pw)

                pw_hash = hash_password(raw_pw)
                inserted_user = (
                    await session.execute(
                        text(
                            """
                            INSERT INTO users (
                                tenant_id, full_name, email, password_hash, role, is_active
                            )
                            VALUES (
                                :tenant_id, :full_name, :email, :password_hash, 'DRDA_ADMIN', TRUE
                            )
                            RETURNING user_id
                            """
                        ),
                        {
                            "tenant_id": tenant_id,
                            "full_name": f"{tenant_cfg['district_name_en']} DRDA Administrator",
                            "email": admin_email,
                            "password_hash": pw_hash,
                        },
                    )
                ).first()
                actor_id = str(inserted_user[0]) if inserted_user else "bootstrap-cli"
                summary["admin_provisioned"] = True

            # 10. Append genesis/bootstrap audit entry and verify chain integrity
            await append_audit_log(
                session,
                tenant_id=tenant_id,
                actor_user_id=actor_id,
                actor_role="SAAS_SUPER_ADMIN",
                action="BOOTSTRAP_TENANT",
                entity_type="TENANT",
                entity_id=tenant_id,
                metadata={
                    "blocks": summary["blocks_upserted"],
                    "schemes": summary["schemes_upserted"],
                    "assets": summary["assets_upserted"],
                    "weather_rows": summary["weather_rows_upserted"],
                    "works": summary["works_upserted"],
                    "inspections": summary["inspections_upserted"],
                    "data_provenance": data_provenance,
                },
                ip_address="127.0.0.1",
            )

            chain_proof = await GovernanceRepository(session).verify_tenant_audit_chain(tenant_id)
            summary["audit_chain_valid"] = bool(chain_proof["valid"])
            summary["audit_verified_entries"] = int(chain_proof["verifiedEntries"])

    if generated_password_notice is not None:
        email_out, one_time_pw = generated_password_notice
        print(
            f"\n[BOOTSTRAP ONE-TIME ADMIN CREDENTIAL — SAVE NOW, NOT STORED IN PLAINTEXT]\n"
            f"  Tenant : {tenant_id}\n"
            f"  Email  : {email_out}\n"
            f"  Pass   : {one_time_pw}\n",
            file=sys.stderr,
        )

    return summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="KKH-25 Zero-Hardcoding Multi-Tenant Bootstrap & Sample CSV Generator"
    )
    parser.add_argument(
        "--tenant-config",
        required=True,
        help="Path to external tenant JSON profile (e.g., backend/config/tenants/kanniyakumari.json)",
    )
    parser.add_argument("--osm-geojson", default="", help="Path to Overpass GeoJSON file")
    parser.add_argument("--weather-csv", default="", help="Path to Open-Meteo weather CSV")
    parser.add_argument("--works-csv", default="", help="Optional path to works ledger CSV")
    parser.add_argument("--inspections-csv", default="", help="Optional path to inspections CSV")
    parser.add_argument(
        "--generate-sample-ledger-csv",
        default="",
        help="Optional directory to emit SAMPLE_INGESTED works/inspections CSVs from real OSM GeoJSON",
    )
    parser.add_argument(
        "--max-assets",
        type=int,
        default=250,
        help="Maximum balanced real OSM assets to ingest/emit (default: 250)",
    )
    parser.add_argument(
        "--data-provenance",
        choices=["OFFICIAL", "SAMPLE_INGESTED"],
        default="OFFICIAL",
        help="Provenance marker stored on assets_master (default: OFFICIAL)",
    )
    args = parser.parse_args()

    tenant_cfg = load_tenant_config(args.tenant_config)
    tenant_id = str(tenant_cfg["tenant_id"])

    default_osm = REPO_ROOT / "backend" / "data" / "gis" / f"{tenant_id}_osm.geojson"
    default_weather = REPO_ROOT / "backend" / "data" / "weather" / f"{tenant_id}_weather.csv"
    osm_path = Path(args.osm_geojson) if args.osm_geojson else (default_osm if default_osm.is_file() else None)
    weather_path = (
        Path(args.weather_csv)
        if args.weather_csv
        else (default_weather if default_weather.is_file() else None)
    )

    if args.generate_sample_ledger_csv:
        if osm_path is None:
            print(
                "Error: --osm-geojson is required (or run fetch_datasets.py first) to generate sample ledger CSVs.",
                file=sys.stderr,
            )
            return 2
        result = generate_sample_ledger_csvs(
            tenant_cfg=tenant_cfg,
            osm_geojson_path=osm_path,
            out_dir=Path(args.generate_sample_ledger_csv),
            max_assets=args.max_assets,
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    works_path = Path(args.works_csv) if args.works_csv else None
    inspections_path = Path(args.inspections_csv) if args.inspections_csv else None
    summary = asyncio.run(
        run_db_bootstrap(
            tenant_cfg=tenant_cfg,
            osm_geojson_path=osm_path,
            weather_csv_path=weather_path,
            works_csv_path=works_path,
            inspections_csv_path=inspections_path,
            max_assets=args.max_assets,
            data_provenance=args.data_provenance,
        )
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
