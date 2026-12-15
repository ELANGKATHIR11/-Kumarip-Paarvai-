"""MLOps Continuous Data Verification, Injection Gate & Automated Model Retraining Pipeline."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.ml_training.manifest import DEFAULT_ARTIFACTS_DIR, ModelManifestStore
from backend.ml_training.train_security_sentinel import train_and_export_sentinel_model
from backend.scripts.bootstrap_tenant import load_tenant_config
from backend.security.firewall import inspect_payload_for_waf


def verify_incoming_assets_payload(
    records: list[dict[str, Any]],
    tenant_cfg: dict[str, Any],
) -> dict[str, Any]:
    """Validate incoming asset records for WAF injection signatures and tenant bbox containment."""
    bbox = list(tenant_cfg.get("map_bbox") or [])
    min_lng, min_lat, max_lng, max_lat = (
        (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))
        if len(bbox) == 4
        else (-180.0, -90.0, 180.0, 90.0)
    )
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    for idx, rec in enumerate(records):
        serialized = json.dumps(rec, ensure_ascii=False)
        waf_hit = inspect_payload_for_waf(serialized)
        if waf_hit:
            rejected.append({"index": idx, "reason": f"WAF_SIGNATURE:{waf_hit}"})
            continue

        lat = rec.get("lat")
        lng = rec.get("lng")
        if lat is not None and lng is not None:
            f_lat, f_lng = float(lat), float(lng)
            if not (min_lat <= f_lat <= max_lat and min_lng <= f_lng <= max_lng):
                rejected.append({"index": idx, "reason": "OUTSIDE_TENANT_BBOX"})
                continue

        accepted.append(rec)

    return {
        "received": len(records),
        "acceptedCount": len(accepted),
        "rejectedCount": len(rejected),
        "accepted": accepted,
        "rejected": rejected,
    }


def verify_manifest_sha256(artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR) -> dict[str, Any]:
    """Verify SHA-256 cryptographic digests of all ACTIVE artifacts in `model_manifest.json`."""
    store = ModelManifestStore(artifacts_dir)
    entries = list((store.load().get("models") or {}).values())
    verified: list[str] = []
    mismatches: list[str] = []

    for entry in entries:
        uri = Path(str(entry.get("artifact_uri") or ""))
        if not uri.is_file():
            mismatches.append(f"{entry.get('model_id')}:MISSING_FILE")
            continue
        digest = hashlib.sha256(uri.read_bytes()).hexdigest()
        if digest != entry.get("sha256"):
            mismatches.append(f"{entry.get('model_id')}:SHA256_MISMATCH")
        else:
            verified.append(str(entry.get("model_id")))

    return {
        "valid": len(mismatches) == 0,
        "verifiedModels": verified,
        "mismatches": mismatches,
    }


def run_continuous_mlops_pipeline(
    *,
    tenant_cfg_path: Path | str,
    incoming_records: list[dict[str, Any]] | None = None,
    artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR,
) -> dict[str, Any]:
    """Execute continuous data verification, model retraining, and manifest SHA-256 check."""
    tenant_cfg = load_tenant_config(tenant_cfg_path)
    tid = str(tenant_cfg["tenant_id"])
    verification = verify_incoming_assets_payload(incoming_records or [], tenant_cfg)

    data_root = Path(__file__).resolve().parents[1] / "data"
    trained_entry = train_and_export_sentinel_model(
        tenant_cfg_path=tenant_cfg_path,
        osm_geojson_path=data_root / "gis" / f"{tid}_osm.geojson",
        inspections_csv_path=data_root / "sample_csv" / f"{tid}_sample_inspections_log.csv",
        works_csv_path=data_root / "sample_csv" / f"{tid}_sample_works_ledger.csv",
        artifacts_dir=artifacts_dir,
    )
    integrity = verify_manifest_sha256(artifacts_dir)

    return {
        "tenantId": str(tenant_cfg["tenant_id"]),
        "pipelineStatus": "COMPLETED" if integrity["valid"] else "INTEGRITY_FAILED",
        "dataVerification": {
            "received": verification["received"],
            "acceptedCount": verification["acceptedCount"],
            "rejectedCount": verification["rejectedCount"],
            "rejected": verification["rejected"],
        },
        "retrainedModel": {
            "modelId": trained_entry["model_id"],
            "version": trained_entry["version"],
            "f1": trained_entry["metrics"].get("synthetic_spoof_benchmark_f1"),
        },
        "manifestIntegrity": integrity,
        "liveMapVersion": datetime.now(UTC).strftime("v%Y%m%d.%H%M%S"),
        "completedAt": datetime.now(UTC).isoformat(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run KKH-25 MLOps Continuous Verification & Retraining")
    parser.add_argument("--tenant-config", required=True)
    args = parser.parse_args()
    report = run_continuous_mlops_pipeline(tenant_cfg_path=args.tenant_config)
    print(json.dumps(report, indent=2))
    return 0 if report["pipelineStatus"] == "COMPLETED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
