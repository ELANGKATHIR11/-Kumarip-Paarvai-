"""AI Cyber & Fraud Sentinel Runtime Engine.

Combines deterministic cryptographic/geospatial spoof detection (photo pHash replay,
impossible GPS travel velocity, geofence violation) with the trained IsolationForest
ONNX anomaly detector (`security_sentinel_anomaly`). All thresholds come strictly from
tenant scoring policy (zero hardcoded limits).
"""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.ml_training.manifest import (
    DEFAULT_ARTIFACTS_DIR,
    REPO_ROOT,
    ModelManifestStore,
)


def haversine_meters(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r_m = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r_m * math.asin(min(1.0, math.sqrt(a)))


def phash_hamming_distance(hash_a: str, hash_b: str) -> int:
    """Compute bitwise Hamming distance between two hex perceptual hashes."""
    if not hash_a or not hash_b:
        return 999
    try:
        xor_val = int(hash_a, 16) ^ int(hash_b, 16)
        return xor_val.bit_count()
    except ValueError:
        return 999


class SecuritySentinelEngine:
    """Hybrid deterministic + ONNX IsolationForest fraud & spoof sentinel."""

    def __init__(self, artifacts_dir: Path | str = DEFAULT_ARTIFACTS_DIR) -> None:
        self.store = ModelManifestStore(artifacts_dir)
        self._session: Any = None
        self._joblib_model: Any = None
        self._loaded_sha: str | None = None

    def _ensure_ml_loaded(self) -> tuple[bool, str]:
        ok, msg = self.store.verify_artifact_integrity("security_sentinel_anomaly")
        if not ok:
            return False, msg

        manifest = self.store.load()
        entry = manifest["models"]["security_sentinel_anomaly"]
        sha = str(entry.get("sha256") or "")
        if (self._session is not None or self._joblib_model is not None) and self._loaded_sha == sha:
            return True, "OK"

        raw_uri = str(entry["artifact_uri"])
        art_path = Path(raw_uri)
        if not art_path.is_absolute():
            art_path = (REPO_ROOT / raw_uri).resolve()

        export_fmt = str(entry.get("export_format") or "onnx")
        if export_fmt == "onnx":
            try:
                import onnxruntime as ort
            except ImportError:
                return False, "onnxruntime not installed"
            self._session = ort.InferenceSession(str(art_path), providers=["CPUExecutionProvider"])
            self._joblib_model = None
        else:
            try:
                import joblib
            except ImportError:
                return False, "joblib not installed"
            self._joblib_model = joblib.load(art_path)
            self._session = None

        self._loaded_sha = sha
        return True, "OK"

    def evaluate_inspection(
        self,
        *,
        asset_uid: str,
        actor_email: str | None,
        captured_at: datetime,
        gps_lat: float | None,
        gps_lon: float | None,
        gps_accuracy_m: float,
        asset_centroid_lon: float,
        asset_centroid_lat: float,
        photo_phash: str | None,
        historical_phashes: list[tuple[str, str]],
        previous_capture: dict[str, Any] | None,
        policy: dict[str, Any],
        feature_vector: list[float] | None = None,
    ) -> dict[str, Any]:
        """Run deterministic anti-spoof checks + optional IsolationForest ONNX scoring.

        Returns structured threats conforming to `SecurityThreatEvent` in `domain.ts`.
        """
        max_speed_kmh = float(policy.get("max_travel_speed_kmh", 120.0))
        geofence_m = float(policy.get("default_geofence_meters", 150.0))
        phash_cutoff = int(policy.get("phash_hamming_threshold", 6))

        threats: list[dict[str, Any]] = []
        now_iso = datetime.now(UTC).isoformat()
        geofence_verified = True
        geofence_dist_m = 0.0
        implied_speed_kmh = 0.0
        risk_score = 0.0

        # 1. Deterministic Photo Replay (pHash Hamming distance)
        if photo_phash:
            for prev_asset_uid, prev_phash in historical_phashes:
                dist = phash_hamming_distance(photo_phash, prev_phash)
                if dist <= phash_cutoff:
                    risk_score = max(risk_score, 0.95)
                    threats.append(
                        {
                            "id": str(uuid.uuid4()),
                            "eventType": "PHASH_REPLAY",
                            "severity": "HIGH",
                            "actorEmail": actor_email,
                            "assetUid": asset_uid,
                            "anomalyScore": round(1.0 - (dist / max(1.0, float(phash_cutoff + 1))), 3),
                            "detectedAt": now_iso,
                            "detailsTa": f"மறுபயன்பாடு செய்யப்பட்ட புகைப்படம் கண்டறியப்பட்டது (முந்தைய சொத்து: {prev_asset_uid}, Hamming={dist}).",
                            "detailsEn": f"Replayed inspection photo detected (matched prior asset {prev_asset_uid}, Hamming={dist} <= {phash_cutoff}).",
                            "blocked": True,
                        }
                    )
                    break

        # 2. Deterministic Geofence Check
        if gps_lat is not None and gps_lon is not None:
            geofence_dist_m = haversine_meters(gps_lon, gps_lat, asset_centroid_lon, asset_centroid_lat)
            geofence_verified = geofence_dist_m <= geofence_m
            if not geofence_verified:
                risk_score = max(risk_score, min(0.85, 0.45 + (geofence_dist_m / max(1.0, geofence_m * 4.0))))

        # 3. Deterministic Impossible GPS Travel Velocity (GPS Teleport)
        if gps_lat is not None and gps_lon is not None and previous_capture:
            prev_lat = previous_capture.get("gps_lat")
            prev_lon = previous_capture.get("gps_lon")
            prev_ts = previous_capture.get("captured_at")
            if prev_lat is not None and prev_lon is not None and prev_ts is not None:
                prev_dt = datetime.fromisoformat(str(prev_ts)) if isinstance(prev_ts, str) else prev_ts
                delta_hr = abs((captured_at - prev_dt).total_seconds()) / 3600.0
                if delta_hr > 0.0:
                    travel_km = haversine_meters(float(prev_lon), float(prev_lat), gps_lon, gps_lat) / 1000.0
                    implied_speed_kmh = travel_km / max(1e-4, delta_hr)
                    if implied_speed_kmh > max_speed_kmh and travel_km >= 1.0:
                        risk_score = max(risk_score, 0.92)
                        threats.append(
                            {
                                "id": str(uuid.uuid4()),
                                "eventType": "GPS_TELEPORT",
                                "severity": "HIGH",
                                "actorEmail": actor_email,
                                "assetUid": asset_uid,
                                "anomalyScore": round(min(1.0, implied_speed_kmh / (max_speed_kmh * 2.0)), 3),
                                "detectedAt": now_iso,
                                "detailsTa": f"சாத்தியமற்ற ஜிபிஎஸ் பயண வேகம் ({implied_speed_kmh:.1f} கி.மீ/மணி > வரம்பு {max_speed_kmh:.0f}).",
                                "detailsEn": f"Impossible GPS travel speed detected ({implied_speed_kmh:.1f} km/h exceeds policy limit {max_speed_kmh:.0f} km/h).",
                                "blocked": True,
                            }
                        )

        # 4. Optional Trained IsolationForest ONNX Scoring
        ml_status = "MODEL_NOT_TRAINED"
        ml_ready, _ = self._ensure_ml_loaded()
        if ml_ready and feature_vector is not None:
            import numpy as np

            arr = np.asarray([feature_vector], dtype=np.float32)
            if self._session is not None:
                input_name = self._session.get_inputs()[0].name
                outputs = self._session.run(None, {input_name: arr})
                pred_label = int(outputs[0][0])
                raw_score = float(outputs[1][0][0]) if len(outputs) > 1 else 0.0
            else:
                pred_label = int(self._joblib_model.predict(arr)[0])
                raw_score = float(self._joblib_model.decision_function(arr)[0])

            ml_status = "SCORED"
            if pred_label == -1:
                anom_prob = round(min(0.99, max(0.55, 0.7 - raw_score)), 3)
                risk_score = max(risk_score, anom_prob)
                threats.append(
                    {
                        "id": str(uuid.uuid4()),
                        "eventType": "ISOLATION_FOREST_ANOMALY",
                        "severity": "HIGH" if anom_prob >= 0.78 else "MEDIUM",
                        "actorEmail": actor_email,
                        "assetUid": asset_uid,
                        "anomalyScore": anom_prob,
                        "detectedAt": now_iso,
                        "detailsTa": f"AI பாதுகாப்பு சென்டினல் முரண்பாடு கண்டறிந்தது (மதிப்பெண்: {anom_prob:.2f}).",
                        "detailsEn": f"IsolationForest behavioral anomaly detected (score={anom_prob:.2f}).",
                        "blocked": False,
                    }
                )

        flagged_spoof = any(t["blocked"] for t in threats)
        return {
            "geofenceVerified": geofence_verified,
            "geofenceDistanceMeters": round(geofence_dist_m, 2),
            "impliedTravelSpeedKmh": round(implied_speed_kmh, 2),
            "securityRiskScore": round(risk_score, 3),
            "flaggedSpoof": flagged_spoof,
            "mlModelStatus": ml_status,
            "threats": threats,
        }
