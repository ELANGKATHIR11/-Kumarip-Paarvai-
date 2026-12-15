"""Cloudflare R2 / S3 object storage with path-confined local filesystem dev adapter.

Enforces strict UUID object keys and Path.resolve() confinement to prevent path traversal.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
ALLOWED_EXTENSIONS = frozenset(
    {
        "webp",
        "jpg",
        "jpeg",
        "png",
        "webm",
        "wav",
        "ogg",
        "mp3",
        "m4a",
        "json",
        "geojson",
        "csv",
    }
)


class StorageError(ValueError):
    """Raised when an object key, extension, or storage path fails validation."""


@dataclass(frozen=True)
class StoredObject:
    object_key: str
    url: str
    content_type: str
    size_bytes: int
    backend: str


def _validate_segment(value: str, field_name: str) -> str:
    cleaned = (value or "").strip()
    if not SAFE_SEGMENT_RE.match(cleaned):
        raise StorageError(
            f"Invalid {field_name}: must match [A-Za-z0-9_-] (1-64 chars) without path separators."
        )
    return cleaned


def _validate_extension(ext: str) -> str:
    cleaned = (ext or "").strip().lower().lstrip(".")
    if cleaned not in ALLOWED_EXTENSIONS:
        raise StorageError(f"Unsupported file extension '.{cleaned}'.")
    return cleaned


def _validate_object_key(object_key: str) -> Path:
    """Validate a relative storage key has no traversal segments, drive prefixes, or null bytes."""
    if not object_key or "\x00" in object_key:
        raise StorageError("Object key is empty or contains null bytes.")
    if object_key.startswith("/") or object_key.startswith("\\") or ":" in object_key:
        raise StorageError("Absolute paths and drive prefixes are forbidden in object keys.")

    parts = object_key.split("/")
    if len(parts) != 3:
        raise StorageError("Object key must follow '{tenant_id}/{category}/{filename}'.")

    tenant_seg = _validate_segment(parts[0], "tenant_id")
    cat_seg = _validate_segment(parts[1], "category")
    filename = parts[2]
    if ".." in filename or "/" in filename or "\\" in filename or "." not in filename:
        raise StorageError("Invalid filename segment in object key.")
    stem, ext = filename.rsplit(".", 1)
    _validate_segment(stem, "filename_stem")
    _validate_extension(ext)
    return Path(tenant_seg) / cat_seg / f"{stem}.{ext.lower()}"


class ObjectStorageService:
    """Unified S3/Cloudflare R2 + path-confined local filesystem adapter."""

    def __init__(
        self,
        *,
        local_dir: Path | str,
        s3_endpoint_url: str = "",
        s3_region: str = "auto",
        s3_bucket: str = "kkh25-media",
        s3_access_key: str = "",
        s3_secret_key: str = "",
        public_base_url: str = "/api/v1/media",
    ) -> None:
        self.base_dir = Path(local_dir).resolve()
        self.s3_endpoint_url = s3_endpoint_url.strip()
        self.s3_region = s3_region.strip() or "auto"
        self.s3_bucket = s3_bucket.strip() or "kkh25-media"
        self.s3_access_key = s3_access_key.strip()
        self.s3_secret_key = s3_secret_key.strip()
        self.public_base_url = public_base_url.rstrip("/")
        self._s3_client: Any = None

    @property
    def use_s3(self) -> bool:
        return bool(self.s3_endpoint_url and self.s3_access_key and self.s3_secret_key)

    def _get_s3_client(self) -> Any:
        if self._s3_client is None:
            import boto3  # Lazy import so local dev/tests run without boto3 if unconfigured

            self._s3_client = boto3.client(
                "s3",
                endpoint_url=self.s3_endpoint_url,
                region_name=self.s3_region,
                aws_access_key_id=self.s3_access_key,
                aws_secret_access_key=self.s3_secret_key,
            )
        return self._s3_client

    def build_uuid_key(self, tenant_id: str, category: str, extension: str) -> str:
        t_seg = _validate_segment(tenant_id, "tenant_id")
        c_seg = _validate_segment(category, "category")
        ext = _validate_extension(extension)
        return f"{t_seg}/{c_seg}/{uuid.uuid4().hex}.{ext}"

    def resolve_local_path(self, object_key: str) -> Path:
        """Resolve an object key inside base_dir, raising StorageError on any escape attempt."""
        rel_path = _validate_object_key(object_key)
        candidate = (self.base_dir / rel_path).resolve()
        if not candidate.is_relative_to(self.base_dir):
            raise StorageError("Path traversal blocked: resolved path escapes storage root.")
        return candidate

    def put_bytes(
        self,
        *,
        tenant_id: str,
        category: str,
        extension: str,
        payload: bytes,
        content_type: str,
    ) -> StoredObject:
        object_key = self.build_uuid_key(tenant_id, category, extension)

        if self.use_s3:
            client = self._get_s3_client()
            client.put_object(
                Bucket=self.s3_bucket,
                Key=object_key,
                Body=payload,
                ContentType=content_type,
            )
            url = f"{self.s3_endpoint_url.rstrip('/')}/{self.s3_bucket}/{object_key}"
            return StoredObject(
                object_key=object_key,
                url=url,
                content_type=content_type,
                size_bytes=len(payload),
                backend="s3",
            )

        target_path = self.resolve_local_path(object_key)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(payload)
        return StoredObject(
            object_key=object_key,
            url=f"{self.public_base_url}/{object_key}",
            content_type=content_type,
            size_bytes=len(payload),
            backend="local",
        )

    def get_bytes(self, object_key: str) -> bytes:
        _validate_object_key(object_key)
        if self.use_s3:
            client = self._get_s3_client()
            resp = client.get_object(Bucket=self.s3_bucket, Key=object_key)
            return bytes(resp["Body"].read())

        target_path = self.resolve_local_path(object_key)
        if not target_path.is_file():
            raise FileNotFoundError(f"Stored object not found: {object_key}")
        return target_path.read_bytes()

    def delete_object(self, object_key: str) -> bool:
        _validate_object_key(object_key)
        if self.use_s3:
            client = self._get_s3_client()
            client.delete_object(Bucket=self.s3_bucket, Key=object_key)
            return True

        target_path = self.resolve_local_path(object_key)
        if target_path.is_file():
            target_path.unlink()
            return True
        return False


def build_storage_service_from_settings() -> ObjectStorageService:
    from backend.config import get_settings

    settings = get_settings()
    return ObjectStorageService(
        local_dir=settings.local_storage_path,
        s3_endpoint_url=settings.S3_ENDPOINT_URL,
        s3_region=settings.S3_REGION,
        s3_bucket=settings.S3_BUCKET,
        s3_access_key=settings.S3_ACCESS_KEY,
        s3_secret_key=settings.S3_SECRET_KEY,
    )
