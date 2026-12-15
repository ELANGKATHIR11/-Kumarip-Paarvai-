"""Atomic Model Artifact Manifest & PostgreSQL model_registry Sync.

Tracks real trained ONNX/model artifacts with SHA-256 integrity digests,
training provenance, evaluation metrics, and schema versions.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ARTIFACTS_DIR = REPO_ROOT / "backend" / "artifacts"
MANIFEST_FILENAME = "model_manifest.json"


def sha256_file(path: Path | str) -> str:
    p = Path(path)
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class ModelManifestStore:
    """Thread/crash-safe atomic JSON manifest for trained ML/CV/Sentinel models."""

    def __init__(self, artifacts_dir: Path | str = DEFAULT_ARTIFACTS_DIR) -> None:
        self.artifacts_dir = Path(artifacts_dir).resolve()
        self.manifest_path = self.artifacts_dir / MANIFEST_FILENAME

    def load(self) -> dict[str, Any]:
        if not self.manifest_path.is_file():
            return {
                "schema_version": "1.0",
                "updated_at": None,
                "models": {},
                "evaluations": {},
            }
        data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        data.setdefault("schema_version", "1.0")
        data.setdefault("models", {})
        data.setdefault("evaluations", {})
        return data

    def save(self, data: dict[str, Any]) -> Path:
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        payload = dict(data)
        payload["updated_at"] = datetime.now(UTC).isoformat()
        encoded = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")

        fd, tmp_name = tempfile.mkstemp(dir=str(self.artifacts_dir), suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(encoded)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, self.manifest_path)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        return self.manifest_path

    def register_artifact(
        self,
        *,
        task_key: str,
        model_id: str,
        name: str,
        version: str,
        tenant_id: str | None,
        artifact_path: Path | str,
        metrics: dict[str, Any],
        feature_schema: list[str] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        art_path = Path(artifact_path).resolve()
        if not art_path.is_file():
            raise FileNotFoundError(f"Cannot register missing model artifact: {art_path}")

        try:
            rel_uri = str(art_path.relative_to(REPO_ROOT))
        except ValueError:
            rel_uri = str(art_path)

        entry: dict[str, Any] = {
            "model_id": model_id,
            "name": name,
            "version": version,
            "task": task_key,
            "tenant_id": tenant_id,
            "artifact_uri": rel_uri,
            "sha256": sha256_file(art_path),
            "size_bytes": art_path.stat().st_size,
            "metrics": metrics,
            "feature_schema": feature_schema or [],
            "status": "ACTIVE",
            "trained_at": datetime.now(UTC).isoformat(),
            **(extra or {}),
        }

        manifest = self.load()
        manifest["models"][task_key] = entry
        self.save(manifest)
        return entry

    def record_evaluation(self, eval_key: str, report: dict[str, Any]) -> dict[str, Any]:
        manifest = self.load()
        entry = {
            **report,
            "evaluated_at": datetime.now(UTC).isoformat(),
        }
        manifest["evaluations"][eval_key] = entry
        self.save(manifest)
        return entry

    def verify_artifact_integrity(self, task_key: str) -> tuple[bool, str]:
        manifest = self.load()
        entry = manifest.get("models", {}).get(task_key)
        if not entry:
            return False, f"Model '{task_key}' is not registered in manifest."
        raw_uri = entry.get("artifact_uri") or ""
        art_path = Path(raw_uri)
        if not art_path.is_absolute():
            art_path = (REPO_ROOT / raw_uri).resolve()
        if not art_path.is_file():
            return False, f"Artifact file missing on disk: {raw_uri}"
        actual = sha256_file(art_path)
        expected = str(entry.get("sha256") or "")
        if actual != expected:
            return False, f"SHA-256 mismatch for {task_key}: expected {expected[:12]}..., got {actual[:12]}..."
        return True, "OK"


async def sync_manifest_entry_to_db(entry: dict[str, Any]) -> bool:
    """Optionally register a trained model entry in PostgreSQL `model_registry` when DATABASE_URL is set."""
    if not os.environ.get("DATABASE_URL", "").strip():
        return False

    from sqlalchemy import text

    from backend.db.session import get_session_factory

    metrics = entry.get("metrics") or {}
    roc_auc = float(metrics.get("roc_auc") or metrics.get("mAP50") or 0.0)
    f1_val = metrics.get("f1_score") or metrics.get("synthetic_spoof_benchmark_f1")

    session_factory = get_session_factory()
    async with session_factory() as session:
        async with session.begin():
            await session.execute(
                text(
                    """
                    INSERT INTO model_registry (
                        model_id, tenant_id, name, version, task,
                        artifact_uri, roc_auc, f1_score, metrics_json, status, trained_at
                    )
                    VALUES (
                        :model_id, :tenant_id, :name, :version, :task,
                        :artifact_uri, :roc_auc, :f1_score, CAST(:metrics_json AS jsonb),
                        :status, NOW()
                    )
                    ON CONFLICT (model_id) DO UPDATE SET
                        version = EXCLUDED.version,
                        artifact_uri = EXCLUDED.artifact_uri,
                        roc_auc = EXCLUDED.roc_auc,
                        f1_score = EXCLUDED.f1_score,
                        metrics_json = EXCLUDED.metrics_json,
                        status = EXCLUDED.status,
                        trained_at = NOW()
                    """
                ),
                {
                    "model_id": str(entry["model_id"]),
                    "tenant_id": entry.get("tenant_id"),
                    "name": str(entry["name"]),
                    "version": str(entry["version"]),
                    "task": str(entry["task"]),
                    "artifact_uri": str(entry["artifact_uri"]),
                    "roc_auc": roc_auc,
                    "f1_score": float(f1_val) if f1_val is not None else None,
                    "metrics_json": json.dumps(metrics),
                    "status": str(entry.get("status", "ACTIVE")),
                },
            )
    return True
