"""Optional Rust/PyO3 native bridge (`kkh25_core`) with graceful pure-Python fallback.

When running inside Docker (or after `maturin develop`), security-critical crypto,
TOTP MFA, RBAC/block-scope checks, and ReDoS-safe WAF scanning run in compiled Rust
with the Python GIL released.
"""

from __future__ import annotations

import hashlib
from typing import Sequence

try:
    import kkh25_core as _rust  # type: ignore[import-not-found]

    RUST_CORE_AVAILABLE = True
except ImportError:
    _rust = None
    RUST_CORE_AVAILABLE = False


def sha256_hex(data: str) -> str:
    if RUST_CORE_AVAILABLE:
        return str(_rust.sha256_hex(data))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def inspect_payload_waf(raw_text: str) -> str | None:
    if not raw_text:
        return None
    if RUST_CORE_AVAILABLE:
        return _rust.inspect_payload_waf(raw_text)
    from backend.security.firewall import inspect_payload_for_waf

    return inspect_payload_for_waf(raw_text)


def verify_totp_code(secret_base32: str, code: str, skew_steps: int = 1) -> bool:
    if not RUST_CORE_AVAILABLE:
        raise RuntimeError(
            "Rust PyO3 module 'kkh25_core' is required for TOTP MFA verification. "
            "Build via Docker or 'maturin develop --release' in rust-core/."
        )
    return bool(_rust.verify_totp_code(secret_base32, code, skew_steps))


def generate_totp_secret() -> str:
    if not RUST_CORE_AVAILABLE:
        raise RuntimeError(
            "Rust PyO3 module 'kkh25_core' is required for TOTP MFA secret generation."
        )
    return str(_rust.generate_totp_secret())


def generate_recovery_codes(count: int = 10) -> list[str]:
    if not RUST_CORE_AVAILABLE:
        raise RuntimeError(
            "Rust PyO3 module 'kkh25_core' is required for recovery code generation."
        )
    return list(_rust.generate_recovery_codes(count))


def check_rbac_and_block_scope(
    role: str,
    allowed_roles: Sequence[str],
    assigned_block: str | None = None,
    target_block: str | None = None,
) -> bool:
    if RUST_CORE_AVAILABLE:
        return bool(
            _rust.check_rbac_and_block_scope(
                role, list(allowed_roles), assigned_block, target_block
            )
        )
    role_up = role.strip().upper()
    if role_up == "SAAS_SUPER_ADMIN":
        return True
    if role_up not in {r.strip().upper() for r in allowed_roles}:
        return False
    if role_up == "DRDA_ADMIN":
        return True
    if role_up == "PUBLIC_CITIZEN":
        return False
    if role_up in ("BLOCK_ENGINEER", "FIELD_STAFF") and target_block:
        return bool(
            assigned_block
            and assigned_block.strip().upper() == target_block.strip().upper()
        )
    return True
