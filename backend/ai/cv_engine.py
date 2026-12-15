"""CPU ONNX INT8 Civil Defect Detection Engine.

Loads the active YOLOv8n INT8 ONNX model declared in `backend/artifacts/model_manifest.json`
after verifying its SHA-256 digest. Computes explainable ACI penalties strictly using
tenant-configured `defect_severity_weights`. Never emits fabricated detections.
"""

from __future__ import annotations

import io
import time
from pathlib import Path
from typing import Any

from backend.ml_training.manifest import (
    DEFAULT_ARTIFACTS_DIR,
    REPO_ROOT,
    ModelManifestStore,
)
from backend.ml_training.train_cv_defects import compute_civil_aci_from_detections


def _iou(box_a: list[float], box_b: list[float]) -> float:
    x1 = max(box_a[0], box_b[0])
    y1 = max(box_a[1], box_b[1])
    x2 = min(box_a[2], box_b[2])
    y2 = min(box_a[3], box_b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, box_a[2] - box_a[0]) * max(0.0, box_a[3] - box_a[1])
    area_b = max(0.0, box_b[2] - box_b[0]) * max(0.0, box_b[3] - box_b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0.0 else 0.0


def _nms(detections: list[dict[str, Any]], iou_threshold: float = 0.45) -> list[dict[str, Any]]:
    ordered = sorted(detections, key=lambda d: float(d["confidence"]), reverse=True)
    kept: list[dict[str, Any]] = []
    for det in ordered:
        if all(
            det["defectClass"] != prev["defectClass"] or _iou(det["bbox"], prev["bbox"]) < iou_threshold
            for prev in kept
        ):
            kept.append(det)
    return kept


class CivilCvEngine:
    """Lazy-loading, SHA-256-verified CPU ONNX civil defect detector."""

    def __init__(self, artifacts_dir: Path | str = DEFAULT_ARTIFACTS_DIR) -> None:
        self.store = ModelManifestStore(artifacts_dir)
        self._session: Any = None
        self._meta: dict[str, Any] | None = None
        self._loaded_sha: str | None = None

    def _ensure_loaded(self) -> tuple[bool, str]:
        ok, msg = self.store.verify_artifact_integrity("cv_defect_detection")
        if not ok:
            return False, msg

        manifest = self.store.load()
        entry = manifest["models"]["cv_defect_detection"]
        sha = str(entry.get("sha256") or "")
        if self._session is not None and self._loaded_sha == sha:
            return True, "OK"

        try:
            import onnxruntime as ort
        except ImportError:
            return False, "onnxruntime is not installed in runtime environment."

        raw_uri = str(entry["artifact_uri"])
        art_path = Path(raw_uri)
        if not art_path.is_absolute():
            art_path = (REPO_ROOT / raw_uri).resolve()

        self._session = ort.InferenceSession(str(art_path), providers=["CPUExecutionProvider"])
        self._meta = entry
        self._loaded_sha = sha
        return True, "OK"

    def inspect_image_bytes(
        self,
        image_bytes: bytes,
        *,
        defect_severity_weights: dict[str, float],
        conf_threshold: float = 0.25,
    ) -> dict[str, Any]:
        """Run real ONNX defect detection on sanitized image bytes or return honest unavailable status."""
        t0 = time.perf_counter()
        ready, reason = self._ensure_loaded()
        if not ready or self._session is None or self._meta is None:
            return {
                "status": "MODEL_NOT_TRAINED",
                "requiresHumanReview": True,
                "modelVersion": None,
                "defects": [],
                "suggestedAci": None,
                "latencyMs": round((time.perf_counter() - t0) * 1000.0, 2),
                "messageTa": "கணினிப் பார்வை மாதிரி இன்னும் பயிற்சி அளிக்கப்படவில்லை; களப் பொறியாளர் நேரடி ஆய்வு தேவை.",
                "messageEn": f"CV defect model unavailable ({reason}); manual field engineer review required.",
            }

        try:
            import numpy as np
            from PIL import Image
        except ImportError as exc:
            return {
                "status": "MANUAL_REVIEW_REQUIRED",
                "requiresHumanReview": True,
                "modelVersion": str(self._meta.get("version")),
                "defects": [],
                "suggestedAci": None,
                "latencyMs": round((time.perf_counter() - t0) * 1000.0, 2),
                "messageTa": "படம் செயலாக்க நூலகம் கிடைக்கவில்லை; நேரடி ஆய்வு தேவை.",
                "messageEn": f"Image preprocessing runtime unavailable ({exc}).",
            }

        imgsz = int(self._meta.get("imgsz") or 416)
        class_names: list[str] = list(
            self._meta.get("class_names") or self._meta.get("feature_schema") or []
        )

        img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        orig_w, orig_h = img.size
        resized = img.resize((imgsz, imgsz))
        arr = np.asarray(resized, dtype=np.float32) / 255.0
        tensor = np.transpose(arr, (2, 0, 1))[None, ...]

        input_name = self._session.get_inputs()[0].name
        outputs = self._session.run(None, {input_name: tensor})
        raw = outputs[0]

        # Parse standard YOLOv8 ONNX output shape: [1, 4 + num_classes, num_anchors]
        preds = raw[0]
        if preds.ndim == 2 and preds.shape[0] < preds.shape[1]:
            preds = preds.T  # -> [num_anchors, 4 + num_classes]

        candidates: list[dict[str, Any]] = []
        img_area = float(max(1, imgsz * imgsz))
        for row in preds:
            if len(row) <= 4:
                continue
            cx, cy, bw, bh = float(row[0]), float(row[1]), float(row[2]), float(row[3])
            cls_scores = row[4:]
            cls_idx = int(np.argmax(cls_scores))
            conf = float(cls_scores[cls_idx])
            if conf < conf_threshold:
                continue
            cls_label = class_names[cls_idx] if cls_idx < len(class_names) else f"class_{cls_idx}"
            x1 = max(0.0, cx - bw / 2.0)
            y1 = max(0.0, cy - bh / 2.0)
            x2 = min(float(imgsz), cx + bw / 2.0)
            y2 = min(float(imgsz), cy + bh / 2.0)
            area_ratio = max(0.005, ((x2 - x1) * (y2 - y1)) / img_area)
            candidates.append(
                {
                    "defectClass": cls_label,
                    "defect_class": cls_label,
                    "confidence": round(conf, 4),
                    "bbox": [
                        round(x1 / imgsz * orig_w, 1),
                        round(y1 / imgsz * orig_h, 1),
                        round(x2 / imgsz * orig_w, 1),
                        round(y2 / imgsz * orig_h, 1),
                    ],
                    "bbox_area_ratio": round(area_ratio, 4),
                }
            )

        final_dets = _nms(candidates, iou_threshold=0.45)[:15]
        suggested_aci = compute_civil_aci_from_detections(final_dets, defect_severity_weights)

        return {
            "status": "INFERRED",
            "requiresHumanReview": True,
            "modelVersion": str(self._meta.get("version")),
            "defects": [
                {
                    "defectClass": d["defectClass"],
                    "confidence": d["confidence"],
                    "bbox": d["bbox"],
                    "bboxAreaRatio": d["bbox_area_ratio"],
                }
                for d in final_dets
            ],
            "suggestedAci": suggested_aci,
            "latencyMs": round((time.perf_counter() - t0) * 1000.0, 2),
            "messageTa": f"{len(final_dets)} சேதங்கள் கண்டறியப்பட்டன (பரிந்துரை ACI: {suggested_aci}).",
            "messageEn": f"Detected {len(final_dets)} civil defect(s) (suggested ACI: {suggested_aci}).",
        }
