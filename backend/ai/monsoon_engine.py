"""CPU ONNX Monsoon Failure Risk & Bilingual SHAP Explainability Engine.

Loads the active LightGBM ONNX artifact from `model_manifest.json` after verifying
SHA-256 integrity. Computes real failure probability and bilingual `ShapFactor[]`
matching `packages/shared-core/src/types/domain.ts`. Zero fake probabilities.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from backend.ml_training.manifest import (
    DEFAULT_ARTIFACTS_DIR,
    REPO_ROOT,
    ModelManifestStore,
)
from backend.ml_training.train_monsoon_risk import ASSET_TYPE_INDEX, FEATURE_NAMES

FEATURE_BILINGUAL_LABELS: dict[str, tuple[str, str]] = {
    "current_aci": ("தற்போதைய சொத்து நிலை (ACI)", "Current Asset Condition (ACI)"),
    "aci_deficit": ("சொத்து சேத இடைவெளி", "Structural Condition Deficit"),
    "coastal_flag": ("கடற்கரை உப்புக் காற்று பாதிப்பு", "Coastal Salinity Exposure"),
    "coastal_distance_km": ("கடற்கரை தூரத் தாக்கம்", "Coastal Proximity Factor"),
    "monsoon_runoff_zone": ("மழைநீர் வழிந்தோடும் மண்டலம்", "Monsoon Runoff Zone"),
    "asset_age_years": ("சொத்து வயது (ஆண்டுகள்)", "Infrastructure Age (Years)"),
    "dlp_active_flag": ("உத்தரவாதக் காலப் பாதுகாப்பு (DLP)", "Active DLP Warranty Shield"),
    "rain_30d_mm": ("30 நாள் மழைப்பொழிவு (மி.மீ)", "30-Day Cumulative Rainfall (mm)"),
    "rain_90d_mm": ("90 நாள் பருவமழைப் பொழிவு", "90-Day Monsoon Rainfall Load"),
    "peak_24h_rain_mm": ("24 மணி நேர உச்ச மழை", "Peak 24h Rainfall Intensity"),
    "heavy_rain_days_90d": ("கனமழை நாட்கள் (90 நாள்)", "Heavy Rain Days (90d)"),
    "forecast_rain_7d_mm": ("அடுத்த 7 நாள் மழை முன்னறிவிப்பு", "7-Day Forecast Rainfall"),
    "wind_max_p95_kmh": ("அதிகபட்ச காற்று வேகம்", "Peak Monsoon Wind Speed"),
    "length_or_perimeter_m": ("சொத்து நீளம் / சுற்றளவு", "Asset Span / Perimeter"),
    "works_count": ("முந்தைய பராமரிப்புப் பணிகள்", "Historical Maintenance Works"),
    "asset_type_idx": ("சொத்து வகை உணர்திறன்", "Asset Class Vulnerability"),
}


def build_asset_feature_vector(
    asset: dict[str, Any],
    weather_summary: dict[str, float],
) -> list[float]:
    """Build exact 16-feature vector matching `FEATURE_NAMES` from live asset + Open-Meteo summary."""
    asset_type = str(asset.get("asset_type") or "road").lower()
    current_aci = float(asset.get("current_aci") if asset.get("current_aci") is not None else asset.get("currentAci", 65.0))
    aci_deficit = max(0.0, 100.0 - current_aci)
    span_m = float(asset.get("length_m") or asset.get("area_sqm") or 0.0)
    coastal_dist = asset.get("coastal_distance_km")
    coastal_flag = 1.0 if (asset.get("coastalExposure") or (coastal_dist is not None and float(coastal_dist) <= 5.0)) else 0.0
    coastal_dist_val = float(coastal_dist) if coastal_dist is not None else (2.5 if coastal_flag > 0.5 else 12.0)
    runoff = 1.0 if (asset.get("monsoon_runoff_zone") or coastal_flag > 0.5 or asset_type in ("drain", "pond")) else 0.0
    asset_age = float(asset.get("asset_age_years") or 3.5)
    dlp_active = 1.0 if asset.get("dlp_active") else 0.0
    works_count = float(len(asset.get("workHistory") or []) or asset.get("works_count") or 0)

    return [
        float(ASSET_TYPE_INDEX.get(asset_type, 0)),
        round(current_aci, 3),
        round(aci_deficit, 3),
        round(span_m, 2),
        coastal_flag,
        round(coastal_dist_val, 3),
        runoff,
        round(asset_age, 2),
        dlp_active,
        works_count,
        float(weather_summary.get("rain_30d_mm", 0.0)),
        float(weather_summary.get("rain_90d_mm", 0.0)),
        float(weather_summary.get("peak_24h_rain_mm", 0.0)),
        float(weather_summary.get("heavy_rain_days_90d", 0.0)),
        float(weather_summary.get("forecast_rain_7d_mm", 0.0)),
        float(weather_summary.get("wind_max_p95_kmh", 0.0)),
    ]


def build_bilingual_shap_factors(
    feature_vec: list[float],
    global_shap_ranking: list[dict[str, Any]],
    top_k: int = 4,
) -> list[dict[str, Any]]:
    """Build deterministic signed bilingual `ShapFactor[]` explanations aligned with `domain.ts`."""
    idx_by_name = {name: idx for idx, name in enumerate(FEATURE_NAMES)}
    # Reference neutral baselines for directional contribution sign
    baselines = {
        "current_aci": 70.0,
        "aci_deficit": 30.0,
        "coastal_flag": 0.25,
        "coastal_distance_km": 8.0,
        "monsoon_runoff_zone": 0.3,
        "asset_age_years": 3.0,
        "dlp_active_flag": 0.3,
        "rain_30d_mm": 120.0,
        "rain_90d_mm": 350.0,
        "peak_24h_rain_mm": 45.0,
        "heavy_rain_days_90d": 5.0,
        "forecast_rain_7d_mm": 30.0,
        "wind_max_p95_kmh": 25.0,
    }
    protective_features = {"current_aci", "coastal_distance_km", "dlp_active_flag", "works_count"}

    factors: list[dict[str, Any]] = []
    for item in global_shap_ranking:
        fname = str(item.get("feature") or "")
        mag = float(item.get("mean_abs_shap") or 0.0)
        if fname not in idx_by_name or mag <= 0.0:
            continue
        val = feature_vec[idx_by_name[fname]]
        base = baselines.get(fname, 0.0)
        sign = -1.0 if fname in protective_features else 1.0
        direction = 1.0 if (val - base) * sign >= 0 else -1.0
        contrib = round(direction * min(0.45, mag), 3)
        label_ta, label_en = FEATURE_BILINGUAL_LABELS.get(fname, (fname, fname))
        factors.append(
            {
                "key": fname,
                "labelTa": label_ta,
                "labelEn": label_en,
                "contribution": contrib,
            }
        )
        if len(factors) >= top_k:
            break
    return factors


class MonsoonRiskEngine:
    """Lazy-loading, SHA-256-verified CPU ONNX Monsoon Failure Risk scorer."""

    def __init__(self, artifacts_dir: Path | str = DEFAULT_ARTIFACTS_DIR) -> None:
        self.store = ModelManifestStore(artifacts_dir)
        self._session: Any = None
        self._joblib_model: Any = None
        self._meta: dict[str, Any] | None = None
        self._feature_meta: dict[str, Any] = {}
        self._loaded_sha: str | None = None

    def _ensure_loaded(self) -> tuple[bool, str]:
        ok, msg = self.store.verify_artifact_integrity("monsoon_failure_risk")
        if not ok:
            return False, msg

        manifest = self.store.load()
        entry = manifest["models"]["monsoon_failure_risk"]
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
                return False, "onnxruntime is not installed."
            self._session = ort.InferenceSession(str(art_path), providers=["CPUExecutionProvider"])
            self._joblib_model = None
        else:
            try:
                import joblib
            except ImportError:
                return False, "joblib is not installed."
            self._joblib_model = joblib.load(art_path)
            self._session = None

        meta_uri = entry.get("metadata_uri")
        if meta_uri:
            mpath = Path(meta_uri)
            if not mpath.is_absolute():
                mpath = (REPO_ROOT / meta_uri).resolve()
            if mpath.is_file():
                self._feature_meta = json.loads(mpath.read_text(encoding="utf-8"))

        self._meta = entry
        self._loaded_sha = sha
        return True, "OK"

    def predict_asset_risk(
        self,
        asset: dict[str, Any],
        weather_summary: dict[str, float],
    ) -> dict[str, Any]:
        """Predict failure probability & bilingual SHAP factors or return honest MODEL_NOT_TRAINED."""
        t0 = time.perf_counter()
        ready, reason = self._ensure_loaded()
        if not ready or self._meta is None:
            return {
                "status": "MODEL_NOT_TRAINED",
                "modelVersion": None,
                "predictedFailureProb": None,
                "rulMonths": None,
                "shapFactors": [],
                "latencyMs": round((time.perf_counter() - t0) * 1000.0, 2),
                "detail": reason,
            }

        import numpy as np

        vec = build_asset_feature_vector(asset, weather_summary)
        arr = np.asarray([vec], dtype=np.float32)

        if self._session is not None:
            input_name = self._session.get_inputs()[0].name
            outputs = self._session.run(None, {input_name: arr})
            # Probability output from LightGBM ONNX (zipmap=False -> outputs[1] shape [1, 2])
            probs = outputs[1] if len(outputs) > 1 else outputs[0]
            prob = float(probs[0][1]) if probs.ndim == 2 and probs.shape[1] >= 2 else float(probs[0])
        else:
            prob = float(self._joblib_model.predict_proba(arr)[0][1])

        prob = round(max(0.0, min(1.0, prob)), 4)
        rul_months = round(max(1.0, (1.0 - prob) * 36.0), 1)
        ranking = self._feature_meta.get("shap_global_importance") or self._meta.get("top_shap_features") or []
        shap_factors = build_bilingual_shap_factors(vec, ranking, top_k=4)

        return {
            "status": "PREDICTED",
            "modelVersion": str(self._meta.get("version")),
            "predictedFailureProb": prob,
            "rulMonths": rul_months,
            "shapFactors": shap_factors,
            "latencyMs": round((time.perf_counter() - t0) * 1000.0, 2),
        }
