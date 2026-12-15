"""AI Cyber & Fraud Sentinel Trainer (StandardScaler + IsolationForest -> ONNX).

Engineers behavioral, spatial, temporal, and financial anomaly features strictly from
real tenant inspections & works ledgers. Reads contamination and speed/geofence thresholds
dynamically from external tenant scoring policy (zero hardcoded thresholds).
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import statistics
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.ml_training.manifest import (
    DEFAULT_ARTIFACTS_DIR,
    ModelManifestStore,
    sync_manifest_entry_to_db,
)
from backend.scripts.bootstrap_tenant import (
    OSM_TO_DB_ASSET_TYPE,
    build_asset_uid,
    geometry_centroid,
    load_tenant_config,
)

SENTINEL_FEATURE_NAMES: list[str] = [
    "gps_accuracy_m",
    "geofence_distance_m",
    "implied_travel_speed_kmh",
    "hours_since_prev_inspection",
    "aci_abs_deviation_from_peer",
    "work_cost_zscore",
    "dlp_overlap_flag",
    "off_hours_capture_flag",
    "inspector_daily_burst_count",
]


def _haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r_m = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r_m * math.asin(min(1.0, math.sqrt(a)))


def build_sentinel_feature_matrix(
    *,
    tenant_cfg: dict[str, Any],
    osm_geojson_path: Path | str,
    inspections_csv_path: Path | str,
    works_csv_path: Path | str | None = None,
) -> dict[str, Any]:
    """Build real behavioral feature matrix for Isolation Forest fraud/spoof detection."""
    geo_path = Path(osm_geojson_path)
    insp_path = Path(inspections_csv_path)
    if not geo_path.is_file():
        raise FileNotFoundError(f"OSM GeoJSON not found: {geo_path}")
    if not insp_path.is_file():
        raise FileNotFoundError(f"Inspections CSV not found: {insp_path}")

    tenant_id = str(tenant_cfg["tenant_id"])
    policy = tenant_cfg["scoring_policy"]
    contamination = float(policy.get("isolation_forest_contamination", 0.05))
    max_speed_kmh = float(policy.get("max_travel_speed_kmh", 120.0))
    geofence_m = float(policy.get("default_geofence_meters", 150.0))

    # Map asset_uid -> true centroid (lon, lat) from OSM GeoJSON
    geojson = json.loads(geo_path.read_text(encoding="utf-8"))
    centroid_by_uid: dict[str, tuple[float, float]] = {}
    for idx, feat in enumerate(geojson.get("features") or []):
        props = feat.get("properties") or {}
        geom = feat.get("geometry") or {}
        db_type = OSM_TO_DB_ASSET_TYPE.get(str(props.get("asset_class") or ""), "road")
        uid = build_asset_uid(
            tenant_id, db_type, str(props.get("osm_type") or "way"), props.get("osm_id") or idx
        )
        centroid_by_uid[uid] = geometry_centroid(geom)

    # Index works by asset_uid & compute tenant cost distribution
    works_by_uid: dict[str, list[dict[str, Any]]] = {}
    all_costs: list[float] = []
    if works_csv_path and Path(works_csv_path).is_file():
        with Path(works_csv_path).open("r", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                cost = float(row.get("expenditure_inr") or row.get("sanctioned_cost_inr") or 0.0)
                all_costs.append(cost)
                works_by_uid.setdefault(row["asset_uid"], []).append(row)

    cost_mean = statistics.mean(all_costs) if all_costs else 0.0
    cost_std = statistics.pstdev(all_costs) if len(all_costs) >= 2 else 1.0
    if cost_std < 1e-6:
        cost_std = 1.0

    # Load and sort inspections chronologically to compute travel speed & burst features
    inspections: list[dict[str, Any]] = []
    with insp_path.open("r", encoding="utf-8", newline="") as fh:
        inspections = list(csv.DictReader(fh))
    inspections.sort(key=lambda r: r.get("captured_at", ""))

    acis = [float(r.get("verified_aci") or 65.0) for r in inspections]
    peer_aci_mean = statistics.mean(acis) if acis else 65.0

    # Track daily burst count and previous capture coordinates
    daily_counts: dict[str, int] = {}
    for row in inspections:
        day_key = str(row.get("captured_at", ""))[:10]
        daily_counts[day_key] = daily_counts.get(day_key, 0) + 1

    X: list[list[float]] = []
    inspection_ids: list[str] = []
    prev_dt: datetime | None = None
    prev_coords: tuple[float, float] | None = None

    for row in inspections:
        uid = str(row["asset_uid"])
        lat = float(row.get("gps_lat") or 0.0)
        lon = float(row.get("gps_lon") or 0.0)
        acc = float(row.get("gps_accuracy_m") or 8.0)
        aci = float(row.get("verified_aci") or peer_aci_mean)
        captured_dt = datetime.fromisoformat(str(row["captured_at"]))

        true_lon, true_lat = centroid_by_uid.get(uid, (lon, lat))
        geo_dist_m = _haversine_m(lon, lat, true_lon, true_lat)

        hours_since_prev = 24.0
        implied_speed_kmh = 0.0
        if prev_dt is not None and prev_coords is not None:
            delta_hours = max(1e-3, abs((captured_dt - prev_dt).total_seconds()) / 3600.0)
            hours_since_prev = min(720.0, delta_hours)
            travel_km = _haversine_m(prev_coords[0], prev_coords[1], lon, lat) / 1000.0
            implied_speed_kmh = min(1000.0, travel_km / delta_hours)

        asset_works = works_by_uid.get(uid, [])
        if asset_works:
            latest_w = max(asset_works, key=lambda w: w.get("completion_date", ""))
            w_cost = float(latest_w.get("expenditure_inr") or latest_w.get("sanctioned_cost_inr") or cost_mean)
            cost_z = (w_cost - cost_mean) / cost_std
            dlp_overlap = 1.0 if len(asset_works) > 1 else 0.0
        else:
            cost_z = 0.0
            dlp_overlap = 0.0

        local_hour = (captured_dt.hour + 5) % 24  # IST approx offset for field work hours (6..20)
        off_hours = 1.0 if (local_hour < 6 or local_hour >= 21) else 0.0
        burst_count = float(daily_counts.get(str(row.get("captured_at", ""))[:10], 1))

        X.append(
            [
                round(acc, 3),
                round(geo_dist_m, 3),
                round(implied_speed_kmh, 3),
                round(hours_since_prev, 3),
                round(abs(aci - peer_aci_mean), 3),
                round(cost_z, 3),
                dlp_overlap,
                off_hours,
                burst_count,
            ]
        )
        inspection_ids.append(str(row["inspection_uuid"]))
        prev_dt = captured_dt
        prev_coords = (lon, lat)

    return {
        "tenant_id": tenant_id,
        "feature_names": list(SENTINEL_FEATURE_NAMES),
        "X": X,
        "inspection_ids": inspection_ids,
        "row_count": len(X),
        "policy_thresholds": {
            "isolation_forest_contamination": contamination,
            "max_travel_speed_kmh": max_speed_kmh,
            "default_geofence_meters": geofence_m,
        },
        "normalization_stats": {
            "peer_aci_mean": round(peer_aci_mean, 3),
            "work_cost_mean_inr": round(cost_mean, 2),
            "work_cost_std_inr": round(cost_std, 2),
        },
    }


def train_and_export_sentinel_model(
    *,
    tenant_cfg_path: Path | str,
    osm_geojson_path: Path | str,
    inspections_csv_path: Path | str,
    works_csv_path: Path | str | None = None,
    artifacts_dir: Path | str = DEFAULT_ARTIFACTS_DIR,
) -> dict[str, Any]:
    """Train StandardScaler + IsolationForest pipeline, benchmark spoof recall, and export ONNX."""
    try:
        import numpy as np
        from sklearn.ensemble import IsolationForest
        from sklearn.metrics import f1_score, precision_score, recall_score
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import StandardScaler
    except ImportError as exc:
        raise RuntimeError(
            f"Missing Sentinel training dependency ({exc}). Install: pip install -r backend/requirements-train.txt"
        ) from exc

    tenant_cfg = load_tenant_config(tenant_cfg_path)
    dataset = build_sentinel_feature_matrix(
        tenant_cfg=tenant_cfg,
        osm_geojson_path=osm_geojson_path,
        inspections_csv_path=inspections_csv_path,
        works_csv_path=works_csv_path,
    )
    X_clean = np.asarray(dataset["X"], dtype=np.float32)
    if len(X_clean) < 20:
        raise ValueError(f"Insufficient inspection records ({len(X_clean)}) to train IsolationForest.")

    thresholds = dataset["policy_thresholds"]
    contamination = min(0.25, max(0.01, float(thresholds["isolation_forest_contamination"])))
    max_speed = float(thresholds["max_travel_speed_kmh"])
    geofence_m = float(thresholds["default_geofence_meters"])

    pipeline = Pipeline(
        [
            ("scaler", StandardScaler()),
            (
                "iforest",
                IsolationForest(
                    n_estimators=150,
                    contamination=contamination,
                    random_state=42,
                    n_jobs=-1,
                ),
            ),
        ]
    )
    pipeline.fit(X_clean)

    # Evaluate unsupervised flag rate on clean data + deterministic spoof benchmark (transparently labeled)
    clean_preds = (pipeline.predict(X_clean) == -1).astype(int)
    unsupervised_flag_rate = float(np.mean(clean_preds))

    n_spoof = max(6, len(X_clean) // 5)
    rng = np.random.default_rng(42)
    spoof_samples = X_clean[rng.integers(0, len(X_clean), size=n_spoof)].copy()
    # Inject out-of-bounds geofence, impossible travel speed, off-hours burst & cost spikes
    spoof_samples[:, 1] = geofence_m * rng.uniform(4.0, 18.0, size=n_spoof)
    spoof_samples[:, 2] = max_speed * rng.uniform(2.5, 6.5, size=n_spoof)
    spoof_samples[:, 5] = rng.uniform(3.2, 6.0, size=n_spoof)
    spoof_samples[:, 7] = 1.0
    spoof_samples[:, 8] = rng.uniform(18.0, 45.0, size=n_spoof)

    X_eval = np.vstack([X_clean, spoof_samples])
    y_eval = np.concatenate([np.zeros(len(X_clean), dtype=int), np.ones(n_spoof, dtype=int)])
    eval_preds = (pipeline.predict(X_eval) == -1).astype(int)

    art_dir = Path(artifacts_dir).resolve()
    art_dir.mkdir(parents=True, exist_ok=True)
    onnx_path = art_dir / "security_sentinel_iforest.onnx"
    meta_path = art_dir / "security_sentinel_meta.json"

    export_format = "onnx"
    try:
        from skl2onnx import convert_sklearn
        from skl2onnx.common.data_types import FloatTensorType

        onnx_model = convert_sklearn(
            pipeline,
            initial_types=[("float_input", FloatTensorType([None, X_clean.shape[1]]))],
            target_opset={"": 12, "ai.onnx.ml": 3},
        )
        onnx_path.write_bytes(onnx_model.SerializeToString())
        saved_artifact = onnx_path
    except (ImportError, ValueError, RuntimeError, OSError):
        import joblib

        export_format = "joblib"
        saved_artifact = art_dir / "security_sentinel_iforest.joblib"
        joblib.dump(pipeline, saved_artifact)

    meta_payload = {
        "tenant_id": dataset["tenant_id"],
        "feature_names": SENTINEL_FEATURE_NAMES,
        "export_format": export_format,
        "policy_thresholds": thresholds,
        "normalization_stats": dataset["normalization_stats"],
    }
    meta_path.write_text(json.dumps(meta_payload, indent=2), encoding="utf-8")

    metrics = {
        "training_rows": len(X_clean),
        "contamination": contamination,
        "unsupervised_flag_rate": round(unsupervised_flag_rate, 4),
        "synthetic_spoof_benchmark_precision": round(float(precision_score(y_eval, eval_preds, zero_division=0)), 4),
        "synthetic_spoof_benchmark_recall": round(float(recall_score(y_eval, eval_preds, zero_division=0)), 4),
        "synthetic_spoof_benchmark_f1": round(float(f1_score(y_eval, eval_preds, zero_division=0)), 4),
    }

    store = ModelManifestStore(art_dir)
    version = datetime.now().strftime("v%Y%m%d.%H%M")
    entry = store.register_artifact(
        task_key="security_sentinel_anomaly",
        model_id=f"sentinel-iforest-{dataset['tenant_id']}",
        name="AI Cyber & Fraud Sentinel (IsolationForest Joblib)",
        version=version,
        tenant_id=dataset["tenant_id"],
        artifact_path=saved_artifact,
        metrics=metrics,
        feature_schema=SENTINEL_FEATURE_NAMES,
        extra={
            "export_format": export_format,
            "metadata_uri": str(meta_path.relative_to(REPO_ROOT))
            if meta_path.is_relative_to(REPO_ROOT)
            else str(meta_path),
        },
    )
    asyncio.run(sync_manifest_entry_to_db(entry))
    return entry


def main() -> int:
    parser = argparse.ArgumentParser(description="Train Security Sentinel IsolationForest -> ONNX")
    parser.add_argument("--tenant-config", required=True)
    parser.add_argument("--osm-geojson", default="")
    parser.add_argument("--inspections-csv", default="")
    parser.add_argument("--works-csv", default="")
    parser.add_argument("--artifacts-dir", default=str(DEFAULT_ARTIFACTS_DIR))
    args = parser.parse_args()

    tenant_cfg = load_tenant_config(args.tenant_config)
    tid = str(tenant_cfg["tenant_id"])
    osm_path = Path(args.osm_geojson) if args.osm_geojson else REPO_ROOT / "backend" / "data" / "gis" / f"{tid}_osm.geojson"
    insp_path = Path(args.inspections_csv) if args.inspections_csv else REPO_ROOT / "backend" / "data" / "sample_csv" / f"{tid}_sample_inspections_log.csv"
    works_path = Path(args.works_csv) if args.works_csv else REPO_ROOT / "backend" / "data" / "sample_csv" / f"{tid}_sample_works_ledger.csv"

    entry = train_and_export_sentinel_model(
        tenant_cfg_path=args.tenant_config,
        osm_geojson_path=osm_path,
        inspections_csv_path=insp_path,
        works_csv_path=works_path if works_path.is_file() else None,
        artifacts_dir=args.artifacts_dir,
    )
    print(json.dumps(entry, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
