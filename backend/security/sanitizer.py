"""Media magic-byte & EXIF sanitizer, prompt-injection/XSS firewall, DPDP phone hashing, and HTTP security middleware."""

from __future__ import annotations

import hashlib
import io
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

try:
    from starlette.middleware.base import BaseHTTPMiddleware as _BaseHTTPMiddleware
except ImportError:  # pragma: no cover - optional when importing pure helpers outside ASGI
    _BaseHTTPMiddleware = object  # type: ignore[misc, assignment]

if TYPE_CHECKING:
    from fastapi import Request, Response
    from slowapi import Limiter

    from backend.config import Settings


ALLOWED_IMAGE_MAGIC: dict[str, tuple[bytes, ...]] = {
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/webp": (b"RIFF",),
}

ALLOWED_AUDIO_MAGIC: dict[str, tuple[bytes, ...]] = {
    "audio/ogg": (b"OggS",),
    "audio/webm": (b"\x1a\x45\xdf\xa3",),
}

DEFAULT_PROMPT_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("PROMPT_OVERRIDE", re.compile(r"(?i)\b(ignore|disregard|forget)\s+(all\s+)?(previous|prior|above)\s+(instructions?|prompts?|rules?)\b")),
    ("ROLE_HIJACK", re.compile(r"(?i)\b(you\s+are\s+now|act\s+as\s+system|system\s*:\s*|assistant\s*:\s*|developer\s+mode)\b")),
    ("TOOL_EXFIL", re.compile(r"(?i)\b(dump\s+all\s+tables|select\s+\*\s+from|reveal\s+(system\s+prompt|api\s+key|secret))\b")),
    ("XSS_SCRIPT", re.compile(r"(?i)(<\s*script\b|javascript\s*:|on\w+\s*=\s*['\"]|eval\s*\()")),
    ("TEMPLATE_INJECTION", re.compile(r"(\{\{.*?\}\}|\$\{.*?\})")),
)


@dataclass(frozen=True)
class SanitizedImageResult:
    webp_bytes: bytes
    sha256: str
    phash: str
    width: int
    height: int
    exif_lat: float | None
    exif_lon: float | None
    exif_timestamp: str | None


@dataclass(frozen=True)
class TextScanResult:
    safe: bool
    sanitized_text: str
    matched_rules: tuple[str, ...]


def detect_image_mime(raw_bytes: bytes) -> str | None:
    if len(raw_bytes) < 12:
        return None
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw_bytes.startswith(b"RIFF") and raw_bytes[8:12] == b"WEBP":
        return "image/webp"
    return None


def detect_audio_mime(raw_bytes: bytes) -> str | None:
    if len(raw_bytes) < 4:
        return None
    if raw_bytes.startswith(b"OggS"):
        return "audio/ogg"
    if raw_bytes.startswith(b"\x1a\x45\xdf\xa3"):
        return "audio/webm"
    return None


def _dms_to_decimal(dms: Any, ref: str) -> float | None:
    try:
        deg = float(dms[0])
        minutes = float(dms[1])
        seconds = float(dms[2])
        decimal = deg + minutes / 60.0 + seconds / 3600.0
        if ref in ("S", "W"):
            decimal = -decimal
        return round(decimal, 7)
    except Exception:
        return None


def _extract_exif_metadata(img: Any) -> tuple[float | None, float | None, str | None]:
    from PIL import ExifTags

    lat: float | None = None
    lon: float | None = None
    timestamp: str | None = None

    try:
        exif = img.getexif()
        if not exif:
            return None, None, None
        tag_map = {ExifTags.TAGS.get(k, str(k)): v for k, v in exif.items()}
        raw_ts = tag_map.get("DateTimeOriginal") or tag_map.get("DateTime")
        if isinstance(raw_ts, str):
            timestamp = raw_ts.strip()

        gps_ifd = exif.get_ifd(0x8825) if hasattr(exif, "get_ifd") else None
        if isinstance(gps_ifd, dict):
            gps_tags = {ExifTags.GPSTAGS.get(k, str(k)): v for k, v in gps_ifd.items()}
            if "GPSLatitude" in gps_tags and "GPSLatitudeRef" in gps_tags:
                lat = _dms_to_decimal(gps_tags["GPSLatitude"], str(gps_tags["GPSLatitudeRef"]))
            if "GPSLongitude" in gps_tags and "GPSLongitudeRef" in gps_tags:
                lon = _dms_to_decimal(gps_tags["GPSLongitude"], str(gps_tags["GPSLongitudeRef"]))
    except Exception:
        return None, None, None

    return lat, lon, timestamp


def validate_and_sanitize_image(
    raw_bytes: bytes, settings: Settings | None = None
) -> SanitizedImageResult:
    """Validate image magic bytes & size cap, extract EXIF GPS/timestamp, strip unsafe EXIF via Pillow re-encode."""
    import imagehash
    from PIL import Image, UnidentifiedImageError

    from backend.config import get_settings
    from backend.logging_config import ProblemException

    cfg = settings or get_settings()
    if not raw_bytes or len(raw_bytes) > cfg.MAX_PHOTO_BYTES:
        raise ProblemException(
            status=413,
            title="Photo Payload Too Large",
            detail=f"Uploaded photo must be non-empty and <= {cfg.MAX_PHOTO_BYTES} bytes.",
            code="PHOTO_SIZE_EXCEEDED",
        )

    mime = detect_image_mime(raw_bytes)
    if mime is None:
        raise ProblemException(
            status=415,
            title="Unsupported Image Media Type",
            detail="Only verified JPEG, PNG, and WebP image files are accepted.",
            code="UNSUPPORTED_IMAGE_MAGIC",
        )

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.load()
            exif_lat, exif_lon, exif_ts = _extract_exif_metadata(img)
            rgb = img.convert("RGB")
            rgb.thumbnail((1280, 1280))
            phash_val = str(imagehash.phash(rgb))
            width, height = rgb.size

            out = io.BytesIO()
            # Re-encoding without exif= strips all untrusted EXIF/XMP/IPTC/polyglot chunks
            rgb.save(out, format="WEBP", quality=78, method=4)
            clean_bytes = out.getvalue()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ProblemException(
            status=400,
            title="Corrupted Image Payload",
            detail="Image bytes could not be safely decoded.",
            code="INVALID_IMAGE_BYTES",
        ) from exc

    return SanitizedImageResult(
        webp_bytes=clean_bytes,
        sha256=hashlib.sha256(clean_bytes).hexdigest(),
        phash=phash_val,
        width=width,
        height=height,
        exif_lat=exif_lat,
        exif_lon=exif_lon,
        exif_timestamp=exif_ts,
    )


def validate_audio_bytes(raw_bytes: bytes, settings: Settings | None = None) -> str:
    """Validate audio magic bytes (Opus/Ogg or WebM) and enforce configured byte ceiling."""
    from backend.config import get_settings
    from backend.logging_config import ProblemException

    cfg = settings or get_settings()
    if not raw_bytes or len(raw_bytes) > cfg.MAX_AUDIO_BYTES:
        raise ProblemException(
            status=413,
            title="Audio Payload Too Large",
            detail=f"Uploaded audio must be non-empty and <= {cfg.MAX_AUDIO_BYTES} bytes.",
            code="AUDIO_SIZE_EXCEEDED",
        )
    mime = detect_audio_mime(raw_bytes)
    if mime is None:
        raise ProblemException(
            status=415,
            title="Unsupported Audio Media Type",
            detail="Only verified Ogg/Opus or WebM audio payloads are accepted.",
            code="UNSUPPORTED_AUDIO_MAGIC",
        )
    return mime


def scan_untrusted_text(
    text_value: str,
    extra_rules: tuple[tuple[str, re.Pattern[str]], ...] = (),
) -> TextScanResult:
    """Scan user/WhatsApp/voice text for prompt-injection and XSS patterns before agent execution."""
    raw = (text_value or "").strip()
    matched: list[str] = []
    for name, pattern in (*DEFAULT_PROMPT_INJECTION_PATTERNS, *extra_rules):
        if pattern.search(raw):
            matched.append(name)

    # Strip ASCII control characters (except newline/tab) and angle-bracket tags
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", raw)
    cleaned = re.sub(r"<[^>]+>", "", cleaned).strip()

    return TextScanResult(
        safe=len(matched) == 0,
        sanitized_text=cleaned,
        matched_rules=tuple(matched),
    )


def scan_for_prompt_injection(text_value: str) -> tuple[bool, str | None]:
    """Return `(is_safe, first_matched_rule)` for untrusted transcripts and webhook inputs."""
    result = scan_untrusted_text(text_value)
    return result.safe, (result.matched_rules[0] if result.matched_rules else None)


def hash_phone_number(phone: str, settings: Settings | None = None) -> str:
    """DPDP Act 2023 data minimization: salted SHA-256 hash of normalized phone digits."""
    from backend.config import get_settings

    cfg = settings or get_settings()
    salt = cfg.PHONE_HASH_SALT.strip()
    if cfg.ENV == "production" and len(salt) < 16:
        raise RuntimeError("PHONE_HASH_SALT must be configured (>=16 chars) in production.")
    digits = re.sub(r"\D+", "", phone or "")
    return hashlib.sha256(f"{salt}:{digits}".encode()).hexdigest()


def create_rate_limiter(settings: Settings | None = None) -> Limiter:
    from slowapi import Limiter
    from slowapi.util import get_remote_address

    from backend.config import get_settings

    cfg = settings or get_settings()
    return Limiter(key_func=get_remote_address, default_limits=[cfg.RATE_LIMIT_DEFAULT])


class RequestIdAndSecurityHeadersMiddleware(_BaseHTTPMiddleware):
    """Attach X-Request-ID correlation header and CERT-In/OWASP hardened security response headers."""

    def __init__(self, app: Any, settings: Settings | None = None) -> None:
        from backend.config import get_settings

        super().__init__(app)
        self.settings = settings or get_settings()

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Any]
    ) -> Response:
        from backend.logging_config import request_id_ctx

        incoming_id = request.headers.get("X-Request-ID", "").strip()
        req_id = incoming_id[:64] if incoming_id else str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        try:
            response: Response = await call_next(request)
        finally:
            request_id_ctx.reset(token)

        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "geolocation=(self), camera=(self), microphone=(self)"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none';"
        )
        if self.settings.ENV == "production":
            response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains; preload"
        return response
