"""Phase 2 verification suite: ML feature engineering, manifest integrity, civil ACI weights & Tamil ASR metrics."""

from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

from backend.ml_training.eval_tamil_asr import (
    compute_cer,
    compute_wer,
    evaluate_tamil_asr,
    extract_civil_entities_from_tamil,
)
from backend.ml_training.manifest import ModelManifestStore
from backend.ml_training.train_cv_defects import (
    compute_civil_aci_from_detections,
    inspect_yolo_dataset,
    write_yolo_dataset_yaml,
)
from backend.ml_training.train_monsoon_risk import (
    FEATURE_NAMES,
    build_monsoon_feature_matrix,
)
from backend.ml_training.train_security_sentinel import (
    SENTINEL_FEATURE_NAMES,
    build_sentinel_feature_matrix,
)
from backend.scripts.bootstrap_tenant import load_tenant_config

REPO_ROOT = Path(__file__).resolve().parents[2]
TENANT_CFG_PATH = REPO_ROOT / "backend" / "config" / "tenants" / "kanniyakumari.json"
OSM_GEOJSON_PATH = REPO_ROOT / "backend" / "data" / "gis" / "tn-kkh_osm.geojson"
WEATHER_CSV_PATH = REPO_ROOT / "backend" / "data" / "weather" / "tn-kkh_weather.csv"
WORKS_CSV_PATH = REPO_ROOT / "backend" / "data" / "sample_csv" / "tn-kkh_sample_works_ledger.csv"
INSP_CSV_PATH = REPO_ROOT / "backend" / "data" / "sample_csv" / "tn-kkh_sample_inspections_log.csv"


class TestModelManifestIntegrity(unittest.TestCase):
    def test_atomic_manifest_register_and_tamper_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            art_dir = Path(tmp)
            model_file = art_dir / "dummy_model.onnx"
            model_file.write_bytes(b"ONNX_BINARY_PAYLOAD_V1")

            store = ModelManifestStore(art_dir)
            entry = store.register_artifact(
                task_key="monsoon_failure_risk",
                model_id="monsoon-test",
                name="Test Model",
                version="v1",
                tenant_id="tn-kkh",
                artifact_path=model_file,
                metrics={"roc_auc": 0.87},
                feature_schema=FEATURE_NAMES,
            )
            self.assertEqual(entry["status"], "ACTIVE")

            ok, msg = store.verify_artifact_integrity("monsoon_failure_risk")
            self.assertTrue(ok, msg)

            # Mutate 1 byte and verify SHA-256 tamper detection triggers
            model_file.write_bytes(b"ONNX_BINARY_PAYLOAD_V2")
            ok_after, msg_after = store.verify_artifact_integrity("monsoon_failure_risk")
            self.assertFalse(ok_after)
            self.assertIn("SHA-256 mismatch", msg_after)


class TestLiveFeatureEngineeringPipelines(unittest.TestCase):
    def test_monsoon_feature_matrix_from_live_osm_and_era5(self) -> None:
        if not (OSM_GEOJSON_PATH.is_file() and WEATHER_CSV_PATH.is_file()):
            self.skipTest("Phase 0 live OSM/weather datasets not present")

        tenant_cfg = load_tenant_config(TENANT_CFG_PATH)
        ds = build_monsoon_feature_matrix(
            tenant_cfg=tenant_cfg,
            osm_geojson_path=OSM_GEOJSON_PATH,
            weather_csv_path=WEATHER_CSV_PATH,
            works_csv_path=WORKS_CSV_PATH if WORKS_CSV_PATH.is_file() else None,
            inspections_csv_path=INSP_CSV_PATH if INSP_CSV_PATH.is_file() else None,
            max_assets=180,
        )
        self.assertEqual(ds["row_count"], 180)
        self.assertEqual(ds["feature_names"], FEATURE_NAMES)
        self.assertGreater(ds["positive_count"], 0)
        self.assertLess(ds["positive_count"], 180)
        for row in ds["X"]:
            self.assertEqual(len(row), len(FEATURE_NAMES))
            self.assertTrue(all(math.isfinite(v) for v in row))

    def test_sentinel_feature_matrix_from_live_sample_csv(self) -> None:
        if not (OSM_GEOJSON_PATH.is_file() and INSP_CSV_PATH.is_file()):
            self.skipTest("Sample inspections CSV not present")

        tenant_cfg = load_tenant_config(TENANT_CFG_PATH)
        ds = build_sentinel_feature_matrix(
            tenant_cfg=tenant_cfg,
            osm_geojson_path=OSM_GEOJSON_PATH,
            inspections_csv_path=INSP_CSV_PATH,
            works_csv_path=WORKS_CSV_PATH if WORKS_CSV_PATH.is_file() else None,
        )
        self.assertGreater(ds["row_count"], 20)
        self.assertEqual(ds["feature_names"], SENTINEL_FEATURE_NAMES)
        self.assertEqual(
            ds["policy_thresholds"]["isolation_forest_contamination"],
            tenant_cfg["scoring_policy"]["isolation_forest_contamination"],
        )
        for row in ds["X"]:
            self.assertEqual(len(row), len(SENTINEL_FEATURE_NAMES))
            self.assertTrue(all(math.isfinite(v) for v in row))


class TestCivilCvScoringAndTamilAsr(unittest.TestCase):
    def test_dynamic_civil_aci_weights_and_dataset_yaml(self) -> None:
        tenant_cfg = load_tenant_config(TENANT_CFG_PATH)
        weights = tenant_cfg["scoring_policy"]["defect_severity_weights"]
        classes = tenant_cfg["data_sources"]["cv_class_names"]

        clean_aci = compute_civil_aci_from_detections([], weights)
        self.assertEqual(clean_aci, 100.0)

        damaged_aci = compute_civil_aci_from_detections(
            [
                {"defect_class": "road_pothole", "confidence": 0.9, "bbox_area_ratio": 0.12},
                {"defect_class": "concrete_crack", "confidence": 0.8, "bbox_area_ratio": 0.05},
            ],
            weights,
        )
        self.assertLess(damaged_aci, 75.0)
        self.assertGreater(damaged_aci, 20.0)

        with tempfile.TemporaryDirectory() as tmp:
            info = inspect_yolo_dataset(tmp, classes)
            self.assertFalse(info["ready"])
            yaml_path = write_yolo_dataset_yaml(tmp, classes)
            content = yaml_path.read_text(encoding="utf-8")
            for idx, cname in enumerate(classes):
                self.assertIn(f"  {idx}: {cname}", content)

    def test_tamil_wer_cer_and_entity_extraction_accuracy(self) -> None:
        self.assertEqual(compute_wer("கிராம சாலை குழி", "கிராம சாலை குழி"), 0.0)
        self.assertGreater(compute_wer("கிராம சாலை குழி", "கிராம சாலை"), 0.0)
        self.assertEqual(compute_cer("வடிகால்", "வடிகால்"), 0.0)
        self.assertGreater(compute_cer("வடிகால்", "வடிகால"), 0.0)

        prompts_doc = json.loads(
            (REPO_ROOT / "backend" / "config" / "eval" / "prompts_ta.json").read_text(encoding="utf-8")
        )
        for p in prompts_doc["prompts"]:
            extracted = extract_civil_entities_from_tamil(p["text_ta"])
            self.assertEqual(
                extracted["detected_defect"],
                p["expected_defect"],
                f"Failed defect extraction on {p['id']}: {extracted}",
            )

        # Verify evaluator honestly reports MISSING_AUDIO when no clips exist
        with tempfile.TemporaryDirectory() as tmp:
            report = evaluate_tamil_asr(
                tenant_cfg_path=TENANT_CFG_PATH,
                audio_dir=Path(tmp) / "empty_audio",
                artifacts_dir=Path(tmp) / "artifacts",
            )
            self.assertEqual(report["status"], "MISSING_AUDIO")
            self.assertEqual(report["reference_entity_extraction_accuracy"], 1.0)
            self.assertIsNone(report["wer"])


if __name__ == "__main__":
    unittest.main()
