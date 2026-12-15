"""Governance Analytics: Contractor Durability Grading & Spatial Habitation Gap Detection.

Produces verbatim `ContractorDurabilityRecord[]` and `HabitationGapRecord[]` matching
`packages/shared-core/src/types/domain.ts`. Zero hardcoded blocks or scheme codes.
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any


def _haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r_m = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r_m * math.asin(min(1.0, math.sqrt(a)))


def compute_contractor_durability(
    assets: list[dict[str, Any]],
    *,
    poor_aci_threshold: float = 55.0,
    as_of_date: date | None = None,
) -> list[dict[str, Any]]:
    """Aggregate contractor performance, DLP breaches, and durability grades from real asset works."""
    today = as_of_date or date.today()
    grouped: dict[str, dict[str, Any]] = {}

    for asset in assets:
        current_aci = float(asset.get("currentAci") or 0.0)
        for work in asset.get("workHistory") or []:
            cid = str(work.get("contractorId") or "UNKNOWN")
            cname = str(work.get("contractor") or cid)
            rec = grouped.setdefault(
                cid,
                {
                    "contractorId": cid,
                    "contractorName": cname,
                    "worksCompleted": 0,
                    "totalValueLakhs": 0.0,
                    "aciSamples": [],
                    "activeDlpCount": 0,
                    "dlpBreaches": 0,
                },
            )
            rec["worksCompleted"] += 1
            rec["totalValueLakhs"] += float(work.get("costLakhs") or 0.0)
            rec["aciSamples"].append(current_aci)

            raw_exp = work.get("dlpExpiryDate")
            is_active_dlp = False
            if raw_exp:
                try:
                    is_active_dlp = date.fromisoformat(str(raw_exp)[:10]) >= today
                except ValueError:
                    is_active_dlp = False
            if is_active_dlp:
                rec["activeDlpCount"] += 1
                if current_aci < poor_aci_threshold:
                    rec["dlpBreaches"] += 1

    out: list[dict[str, Any]] = []
    for rec in grouped.values():
        samples = rec["aciSamples"]
        avg_aci = round(sum(samples) / max(1, len(samples)), 1)
        breaches = int(rec["dlpBreaches"])

        if breaches == 0 and avg_aci >= 75.0:
            grade = "A"
        elif breaches <= 1 and avg_aci >= 60.0:
            grade = "B"
        elif breaches <= 2 and avg_aci >= 45.0:
            grade = "C"
        else:
            grade = "D"

        out.append(
            {
                "contractorId": rec["contractorId"],
                "contractorName": rec["contractorName"],
                "worksCompleted": int(rec["worksCompleted"]),
                "totalValueLakhs": round(float(rec["totalValueLakhs"]), 2),
                "avgAciAfter24Months": avg_aci,
                "activeDlpCount": int(rec["activeDlpCount"]),
                "dlpBreaches": breaches,
                "durabilityGrade": grade,
            }
        )

    out.sort(key=lambda r: (r["dlpBreaches"], -r["avgAciAfter24Months"]), reverse=True)
    return out


def compute_habitation_gaps(
    *,
    assets: list[dict[str, Any]],
    blocks: list[dict[str, Any]],
    schemes: list[dict[str, Any]],
    essential_classes: tuple[str, ...] = ("OHT", "DRAIN", "PUBLIC_BUILDING"),
    gap_distance_threshold_m: float = 1200.0,
) -> list[dict[str, Any]]:
    """Compute spatial distance from each block center to nearest essential infrastructure class."""
    if not blocks:
        return []

    default_scheme = str(schemes[0]["code"]) if schemes else "GENERAL"
    scheme_codes = [str(s["code"]) for s in schemes]

    def _pick_scheme(asset_cls: str) -> str:
        upper = [c.upper() for c in scheme_codes]
        if asset_cls == "OHT":
            for code in upper:
                if "JJM" in code or "WATER" in code:
                    return code
        if asset_cls == "RURAL_ROAD":
            for code in upper:
                if "MGSMT" in code or "PMGSY" in code:
                    return code
        if asset_cls in ("DRAIN", "POND_TANK"):
            for code in upper:
                if "15TH" in code or "MGNREGA" in code:
                    return code
        return default_scheme

    assets_by_class: dict[str, list[tuple[float, float]]] = {}
    for asset in assets:
        cls = str(asset.get("assetClass") or "")
        centroid = asset.get("centroid") or [0.0, 0.0]
        if len(centroid) >= 2:
            assets_by_class.setdefault(cls, []).append((float(centroid[0]), float(centroid[1])))

    gaps: list[dict[str, Any]] = []
    for blk in blocks:
        b_code = str(blk.get("code") or "")
        b_center = blk.get("center") or [0.0, 0.0]
        b_lon, b_lat = float(b_center[0]), float(b_center[1])
        b_pop = int(blk.get("population") or 15000)

        for cls in essential_classes:
            pts = assets_by_class.get(cls) or []
            if pts:
                nearest_m = min(_haversine_m(b_lon, b_lat, p[0], p[1]) for p in pts)
            else:
                nearest_m = 5000.0

            if nearest_m >= gap_distance_threshold_m:
                severity = "HIGH" if nearest_m >= gap_distance_threshold_m * 2.2 else "MEDIUM"
                gaps.append(
                    {
                        "id": f"GAP-{b_code}-{cls}",
                        "blockTa": str(blk.get("nameTa") or b_code),
                        "blockEn": str(blk.get("nameEn") or b_code),
                        "habitationTa": f"{blk.get('nameTa') or b_code} மையக் குடியிருப்பு",
                        "habitationEn": f"{blk.get('nameEn') or b_code} Core Habitation",
                        "population": b_pop,
                        "missingClass": cls,
                        "distanceToNearestMeters": round(nearest_m, 1),
                        "gapSeverity": severity,
                        "recommendedScheme": _pick_scheme(cls),
                    }
                )

    gaps.sort(key=lambda g: g["distanceToNearestMeters"], reverse=True)
    return gaps
