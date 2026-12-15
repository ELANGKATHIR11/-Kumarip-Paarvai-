"""Civil Defect Computer Vision Trainer (YOLO26n -> ONNX INT8 Quantized).

Reads defect class names and civil severity weights strictly from external tenant JSON.
Never writes fake weights or fabricated mAP scores when dataset or ultralytics is absent.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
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
from backend.scripts.bootstrap_tenant import load_tenant_config


def inspect_yolo_dataset(cv_dir: Path | str, expected_classes: list[str]) -> dict[str, Any]:
    """Validate real YOLO image/label split structure without requiring torch/ultralytics."""
    root = Path(cv_dir).resolve()
    train_imgs = root / "images" / "train"
    val_imgs = root / "images" / "val"
    train_lbls = root / "labels" / "train"
    val_lbls = root / "labels" / "val"

    img_exts = {".jpg", ".jpeg", ".png", ".webp"}
    train_files = [p for p in train_imgs.glob("*") if p.suffix.lower() in img_exts] if train_imgs.is_dir() else []
    val_files = [p for p in val_imgs.glob("*") if p.suffix.lower() in img_exts] if val_imgs.is_dir() else []
    train_labels = list(train_lbls.glob("*.txt")) if train_lbls.is_dir() else []
    val_labels = list(val_lbls.glob("*.txt")) if val_lbls.is_dir() else []

    ready = len(train_files) >= 10 and len(train_labels) >= 10 and len(expected_classes) > 0
    return {
        "cv_dir": str(root),
        "ready": ready,
        "train_images": len(train_files),
        "val_images": len(val_files),
        "train_labels": len(train_labels),
        "val_labels": len(val_labels),
        "class_count": len(expected_classes),
        "class_names": expected_classes,
    }


def write_yolo_dataset_yaml(cv_dir: Path | str, class_names: list[str]) -> Path:
    """Emit standard YOLO dataset.yaml dynamically from tenant class list."""
    root = Path(cv_dir).resolve()
    yaml_path = root / "dataset.yaml"
    val_subdir = "images/val" if (root / "images" / "val").is_dir() and any((root / "images" / "val").iterdir()) else "images/train"
    lines = [
        f"path: {root}",
        "train: images/train",
        f"val: {val_subdir}",
        "names:",
    ]
    for idx, cname in enumerate(class_names):
        lines.append(f"  {idx}: {cname}")
    yaml_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return yaml_path


def compute_civil_aci_from_detections(
    detections: list[dict[str, Any]],
    defect_severity_weights: dict[str, float],
) -> float:
    """Compute explainable civil ACI score from detected defect bounding boxes and tenant weights.

    ACI = max(0, 100 - sum(w_k * confidence * area_severity_multiplier))
    All weights come strictly from tenant scoring policy (zero hardcoded weights).
    """
    penalty = 0.0
    for det in detections:
        cls_name = str(det.get("defect_class") or det.get("label") or "")
        weight = float(defect_severity_weights.get(cls_name, 0.0))
        if weight <= 0.0:
            continue
        conf = max(0.0, min(1.0, float(det.get("confidence", 0.0))))
        bbox_area_ratio = max(0.01, min(1.0, float(det.get("bbox_area_ratio", 0.08))))
        area_factor = min(1.6, 0.55 + (bbox_area_ratio ** 0.5) * 1.45)
        penalty += weight * conf * area_factor
    return round(max(0.0, min(100.0, 100.0 - penalty)), 1)


def train_and_export_cv_model(
    *,
    tenant_cfg_path: Path | str,
    cv_dir: Path | str,
    artifacts_dir: Path | str = DEFAULT_ARTIFACTS_DIR,
    base_weights: str = "yolo26n.pt",
    epochs: int = 12,
    imgsz: int = 416,
    batch: int = 16,
) -> dict[str, Any]:
    """Train YOLO26n on real streamed civil defect images, export ONNX, and apply INT8 quantization."""
    tenant_cfg = load_tenant_config(tenant_cfg_path)
    tenant_id = str(tenant_cfg["tenant_id"])
    class_names = list(tenant_cfg.get("data_sources", {}).get("cv_class_names") or [])

    ds_info = inspect_yolo_dataset(cv_dir, class_names)
    if not ds_info["ready"]:
        raise FileNotFoundError(
            f"CV dataset not ready at {ds_info['cv_dir']} "
            f"(train_images={ds_info['train_images']}, train_labels={ds_info['train_labels']}). "
            f"Run `python3 backend/scripts/fetch_datasets.py --tenant-config {tenant_cfg_path}` "
            f"with training deps installed first."
        )

    try:
        import numpy as np
        import onnxruntime as ort
        from onnxruntime.quantization import QuantType, quantize_dynamic
        from ultralytics import YOLO
    except ImportError as exc:
        raise RuntimeError(
            f"Missing CV training dependency ({exc}). Install: pip install -r backend/requirements-train.txt"
        ) from exc

    yaml_path = write_yolo_dataset_yaml(cv_dir, class_names)
    art_dir = Path(artifacts_dir).resolve()
    art_dir.mkdir(parents=True, exist_ok=True)

    model = YOLO(base_weights)
    train_results = model.train(
        data=str(yaml_path),
        epochs=max(1, epochs),
        imgsz=imgsz,
        batch=batch,
        workers=0,
        amp=False,
        mosaic=0.0,
        close_mosaic=0,
        plots=False,
        weight_decay=0.001,
        dropout=0.1,
        hsv_h=0.02,
        hsv_s=0.7,
        hsv_v=0.4,
        degrees=10.0,
        translate=0.1,
        scale=0.5,
        fliplr=0.5,
        project=str(art_dir / "cv_runs"),
        name=f"cv_defects_{tenant_id}",
        exist_ok=True,
        verbose=False,
    )

    best_pt = Path(train_results.save_dir) / "weights" / "best.pt"
    if not best_pt.is_file():
        best_pt = Path(train_results.save_dir) / "weights" / "last.pt"

    trained = YOLO(str(best_pt))
    val_metrics = trained.val(data=str(yaml_path), imgsz=imgsz, verbose=False)
    exported_onnx_str = trained.export(format="onnx", imgsz=imgsz, opset=12, simplify=True)
    fp32_onnx_path = Path(exported_onnx_str).resolve()

    int8_onnx_path = art_dir / "cv_defects_int8.onnx"
    quantize_dynamic(
        model_input=str(fp32_onnx_path),
        model_output=str(int8_onnx_path),
        weight_type=QuantType.QUInt8,
    )

    # Benchmark real CPU inference latency on quantized ONNX model
    sess = ort.InferenceSession(str(int8_onnx_path), providers=["CPUExecutionProvider"])
    input_name = sess.get_inputs()[0].name
    dummy = np.zeros((1, 3, imgsz, imgsz), dtype=np.float32)
    sess.run(None, {input_name: dummy})  # Warmup
    t0 = time.perf_counter()
    runs = 5
    for _ in range(runs):
        sess.run(None, {input_name: dummy})
    avg_latency_ms = round(((time.perf_counter() - t0) / runs) * 1000.0, 2)

    box_metrics = getattr(val_metrics, "box", None)
    metrics = {
        "mAP50": round(float(getattr(box_metrics, "map50", 0.0) or 0.0), 4),
        "mAP50_95": round(float(getattr(box_metrics, "map", 0.0) or 0.0), 4),
        "precision": round(float(getattr(box_metrics, "mp", 0.0) or 0.0), 4),
        "recall": round(float(getattr(box_metrics, "mr", 0.0) or 0.0), 4),
        "cpu_latency_ms": avg_latency_ms,
        "imgsz": imgsz,
        "epochs": epochs,
        "train_images": ds_info["train_images"],
        "val_images": ds_info["val_images"],
    }

    store = ModelManifestStore(art_dir)
    version = datetime.now().strftime("v%Y%m%d.%H%M")
    entry = store.register_artifact(
        task_key="cv_defect_detection",
        model_id=f"cv-yolo-int8-{tenant_id}",
        name="Civil Defect Detection (YOLO26n INT8 ONNX)",
        version=version,
        tenant_id=tenant_id,
        artifact_path=int8_onnx_path,
        metrics=metrics,
        feature_schema=class_names,
        extra={
            "imgsz": imgsz,
            "class_names": class_names,
            "quantization": "INT8_DYNAMIC_QUINT8",
        },
    )
    asyncio.run(sync_manifest_entry_to_db(entry))
    return entry


def main() -> int:
    parser = argparse.ArgumentParser(description="Train Civil Defect YOLO26n -> INT8 ONNX model")
    parser.add_argument("--tenant-config", required=True)
    parser.add_argument("--cv-dir", default=str(REPO_ROOT / "backend" / "data" / "cv"))
    parser.add_argument("--artifacts-dir", default=str(DEFAULT_ARTIFACTS_DIR))
    parser.add_argument("--base-weights", default="yolo26n.pt")
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--imgsz", type=int, default=416)
    parser.add_argument("--batch", type=int, default=16)
    args = parser.parse_args()

    entry = train_and_export_cv_model(
        tenant_cfg_path=args.tenant_config,
        cv_dir=args.cv_dir,
        artifacts_dir=args.artifacts_dir,
        base_weights=args.base_weights,
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
    )
    print(json.dumps(entry, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
