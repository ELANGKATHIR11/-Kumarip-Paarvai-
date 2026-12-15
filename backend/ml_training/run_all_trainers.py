"""End-to-End CPU ML Training & Evaluation Orchestrator.

Runs Monsoon Failure Risk (LightGBM -> ONNX), Security Sentinel (IsolationForest -> ONNX),
Civil Defect CV (YOLOv8n -> INT8 ONNX), and Tamil ASR Evaluation sequentially.
Reports honest per-stage status (`TRAINED`, `EVALUATED`, `SKIPPED`, `MISSING_DEPENDENCY`,
or `MISSING_DATA`) without fabricating metrics.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.ml_training.eval_tamil_asr import evaluate_tamil_asr
from backend.ml_training.manifest import DEFAULT_ARTIFACTS_DIR
from backend.ml_training.train_cv_defects import train_and_export_cv_model
from backend.ml_training.train_monsoon_risk import train_and_export_monsoon_model
from backend.ml_training.train_security_sentinel import train_and_export_sentinel_model
from backend.scripts.bootstrap_tenant import load_tenant_config


def run_all(
    *,
    tenant_cfg_path: Path | str,
    artifacts_dir: Path | str = DEFAULT_ARTIFACTS_DIR,
    trials: int = 12,
    cv_epochs: int = 12,
    skip_cv: bool = False,
) -> dict[str, Any]:
    tenant_cfg = load_tenant_config(tenant_cfg_path)
    tid = str(tenant_cfg["tenant_id"])

    osm_path = REPO_ROOT / "backend" / "data" / "gis" / f"{tid}_osm.geojson"
    weather_path = REPO_ROOT / "backend" / "data" / "weather" / f"{tid}_weather.csv"
    works_path = REPO_ROOT / "backend" / "data" / "sample_csv" / f"{tid}_sample_works_ledger.csv"
    insp_path = REPO_ROOT / "backend" / "data" / "sample_csv" / f"{tid}_sample_inspections_log.csv"
    cv_dir = REPO_ROOT / "backend" / "data" / "cv"
    audio_dir = REPO_ROOT / "backend" / "data" / "audio_eval"

    results: dict[str, Any] = {"tenant_id": tid, "stages": {}}

    # 1. Monsoon Failure Risk (LightGBM -> ONNX)
    try:
        res = train_and_export_monsoon_model(
            tenant_cfg_path=tenant_cfg_path,
            osm_geojson_path=osm_path,
            weather_csv_path=weather_path,
            works_csv_path=works_path if works_path.is_file() else None,
            inspections_csv_path=insp_path if insp_path.is_file() else None,
            artifacts_dir=artifacts_dir,
            trials=trials,
        )
        results["stages"]["monsoon_failure_risk"] = {"status": "TRAINED", "entry": res}
    except FileNotFoundError as exc:
        results["stages"]["monsoon_failure_risk"] = {"status": "MISSING_DATA", "detail": str(exc)}
    except RuntimeError as exc:
        results["stages"]["monsoon_failure_risk"] = {"status": "MISSING_DEPENDENCY", "detail": str(exc)}

    # 2. Security Sentinel (IsolationForest -> ONNX)
    try:
        res = train_and_export_sentinel_model(
            tenant_cfg_path=tenant_cfg_path,
            osm_geojson_path=osm_path,
            inspections_csv_path=insp_path,
            works_csv_path=works_path if works_path.is_file() else None,
            artifacts_dir=artifacts_dir,
        )
        results["stages"]["security_sentinel_anomaly"] = {"status": "TRAINED", "entry": res}
    except FileNotFoundError as exc:
        results["stages"]["security_sentinel_anomaly"] = {"status": "MISSING_DATA", "detail": str(exc)}
    except RuntimeError as exc:
        results["stages"]["security_sentinel_anomaly"] = {"status": "MISSING_DEPENDENCY", "detail": str(exc)}

    # 3. CV Defect Detection (YOLOv8n -> INT8 ONNX)
    if skip_cv:
        results["stages"]["cv_defect_detection"] = {"status": "SKIPPED", "detail": "--skip-cv enabled"}
    else:
        try:
            res = train_and_export_cv_model(
                tenant_cfg_path=tenant_cfg_path,
                cv_dir=cv_dir,
                artifacts_dir=artifacts_dir,
                epochs=cv_epochs,
            )
            results["stages"]["cv_defect_detection"] = {"status": "TRAINED", "entry": res}
        except FileNotFoundError as exc:
            results["stages"]["cv_defect_detection"] = {"status": "MISSING_DATA", "detail": str(exc)}
        except RuntimeError as exc:
            results["stages"]["cv_defect_detection"] = {"status": "MISSING_DEPENDENCY", "detail": str(exc)}

    # 4. Tamil ASR & Entity Extraction Evaluation
    try:
        eval_report = evaluate_tamil_asr(
            tenant_cfg_path=tenant_cfg_path,
            audio_dir=audio_dir,
            artifacts_dir=artifacts_dir,
        )
        results["stages"]["tamil_asr_eval"] = eval_report
    except Exception as exc:
        results["stages"]["tamil_asr_eval"] = {"status": "ERROR", "detail": str(exc)}

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Run all KKH-25 CPU ML training & evaluation pipelines")
    parser.add_argument("--tenant-config", required=True)
    parser.add_argument("--artifacts-dir", default=str(DEFAULT_ARTIFACTS_DIR))
    parser.add_argument("--trials", type=int, default=12)
    parser.add_argument("--cv-epochs", type=int, default=12)
    parser.add_argument("--skip-cv", action="store_true")
    args = parser.parse_args()

    summary = run_all(
        tenant_cfg_path=args.tenant_config,
        artifacts_dir=args.artifacts_dir,
        trials=args.trials,
        cv_epochs=args.cv_epochs,
        skip_cv=args.skip_cv,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
