"""Native GovTech Application Firewall (WAF) Middleware (CERT-In / OWASP API Top 10).

Inspects incoming URLs, query parameters, and text/JSON bodies for SQL injection,
XSS, path traversal, and SSRF attempts without external reverse-proxy dependencies.
"""

from __future__ import annotations

import re
from collections import deque
from datetime import UTC, datetime
from typing import Any
from urllib.parse import unquote

from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from backend.logging_config import get_logger

logger = get_logger("kkh25.waf")

WAF_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "SQL_INJECTION",
        re.compile(
            r"(?i)(\bunion\s+(all\s+)?select\b|\bor\s+1\s*=\s*1\b|;\s*drop\s+table\b|--\s*$|/\*.*\*/\s*or\b)"
        ),
    ),
    (
        "XSS_PAYLOAD",
        re.compile(r"(?i)(<\s*script\b|javascript\s*:|onerror\s*=|onload\s*=|<\s*iframe\b)"),
    ),
    (
        "PATH_TRAVERSAL",
        re.compile(r"(?i)(\.\./|\.\.\\|/etc/passwd|c:\\windows\\system32)"),
    ),
    (
        "SSRF_METADATA",
        re.compile(r"(?i)(169\.254\.169\.254|metadata\.google\.internal)"),
    ),
)

_WAF_STATE: dict[str, Any] = {
    "inspected_requests": 0,
    "blocked_requests": 0,
    "recent_blocks": deque(maxlen=50),
}


def inspect_payload_for_waf(raw_text: str) -> str | None:
    """Return matching WAF rule ID if suspicious signature is detected, else None.

    Uses the compiled Rust/PyO3 `kkh25_core` linear-time RegexSet (GIL released)
    when available, with pure-Python regex fallback for local non-Docker dev.
    """
    if not raw_text:
        return None
    decoded = unquote(raw_text)
    from backend.security import rust_bridge

    if rust_bridge.RUST_CORE_AVAILABLE:
        return rust_bridge.inspect_payload_waf(decoded) or rust_bridge.inspect_payload_waf(raw_text)
    for rule_id, pattern in WAF_RULES:
        if pattern.search(decoded) or pattern.search(raw_text):
            return rule_id
    return None


def get_waf_stats() -> dict[str, Any]:
    """Return live WAF telemetry snapshot."""
    return {
        "status": "ACTIVE",
        "rulesLoaded": len(WAF_RULES),
        "ruleCategories": [r[0] for r in WAF_RULES],
        "inspectedRequests": _WAF_STATE["inspected_requests"],
        "blockedRequests": _WAF_STATE["blocked_requests"],
        "recentBlocks": list(_WAF_STATE["recent_blocks"]),
    }


class NativeWafMiddleware(BaseHTTPMiddleware):
    """In-process application firewall blocking SQLi, XSS, traversal, and SSRF."""

    MAX_INSPECT_BODY_BYTES = 65536

    async def dispatch(self, request: Request, call_next):
        _WAF_STATE["inspected_requests"] += 1

        target_str = f"{request.url.path}?{request.url.query}" if request.url.query else request.url.path
        matched_rule = inspect_payload_for_waf(target_str)

        if matched_rule is None and request.method in ("POST", "PUT", "PATCH"):
            ctype = (request.headers.get("content-type") or "").lower()
            if "application/json" in ctype or "application/x-www-form-urlencoded" in ctype:
                body_bytes = await request.body()
                if len(body_bytes) <= self.MAX_INSPECT_BODY_BYTES:
                    matched_rule = inspect_payload_for_waf(body_bytes.decode("utf-8", errors="ignore"))

        if matched_rule is not None:
            _WAF_STATE["blocked_requests"] += 1
            client_ip = request.client.host if request.client else "unknown"
            event = {
                "timestamp": datetime.now(UTC).isoformat(),
                "rule": matched_rule,
                "method": request.method,
                "path": request.url.path,
                "clientIp": client_ip,
            }
            _WAF_STATE["recent_blocks"].appendleft(event)
            logger.warning("waf_request_blocked", **event)
            return JSONResponse(
                status_code=403,
                media_type="application/problem+json",
                content={
                    "type": "https://kkh25.tn.gov.in/problems/waf-blocked",
                    "title": "Blocked by GovTech Application Firewall",
                    "status": 403,
                    "detail": f"Request blocked by native firewall rule: {matched_rule}.",
                    "code": "WAF_BLOCKED",
                    "rule": matched_rule,
                },
            )

        return await call_next(request)
