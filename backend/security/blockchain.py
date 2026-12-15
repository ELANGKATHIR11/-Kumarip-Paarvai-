"""Permissioned Government Blockchain & Merkle Tree Anchoring.

Extends the SHA-256 hash-chained `audit_logs` ledger with deterministic SHA-256
Merkle roots, RS256 digital signatures (non-repudiation), and verifiable Merkle
inclusion proofs for SASTA social audits.
"""

from __future__ import annotations

import base64
import hashlib
from datetime import UTC, datetime
from typing import Any

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding


def _sha256_pair(left_hex: str, right_hex: str) -> str:
    combined = f"{left_hex}:{right_hex}".encode()
    return hashlib.sha256(combined).hexdigest()


def compute_merkle_root(leaf_hashes: list[str]) -> str:
    """Compute deterministic SHA-256 Merkle root over ordered audit row hashes."""
    if not leaf_hashes:
        return hashlib.sha256(b"GENESIS_EMPTY").hexdigest()
    level = list(leaf_hashes)
    while len(level) > 1:
        if len(level) % 2 == 1:
            level.append(level[-1])
        level = [_sha256_pair(level[i], level[i + 1]) for i in range(0, len(level), 2)]
    return level[0]


def build_merkle_inclusion_proof(leaf_hashes: list[str], target_index: int) -> list[dict[str, str]]:
    """Build a verifiable Merkle sibling path from leaf `target_index` to the root."""
    if not leaf_hashes or target_index < 0 or target_index >= len(leaf_hashes):
        raise ValueError("target_index out of range for Merkle tree")

    proof: list[dict[str, str]] = []
    idx = target_index
    level = list(leaf_hashes)

    while len(level) > 1:
        if len(level) % 2 == 1:
            level.append(level[-1])
        if idx % 2 == 0:
            proof.append({"position": "right", "hash": level[idx + 1]})
        else:
            proof.append({"position": "left", "hash": level[idx - 1]})
        level = [_sha256_pair(level[i], level[i + 1]) for i in range(0, len(level), 2)]
        idx //= 2

    return proof


def verify_merkle_inclusion_proof(leaf_hash: str, proof: list[dict[str, str]], expected_root: str) -> bool:
    """Independently verify a Merkle inclusion proof against `expected_root`."""
    current = leaf_hash
    for step in proof:
        if step["position"] == "right":
            current = _sha256_pair(current, step["hash"])
        else:
            current = _sha256_pair(step["hash"], current)
    return current == expected_root


def sign_merkle_root_rs256(merkle_root: str, private_key_pem: str) -> str | None:
    """Sign the Merkle root with the platform RS256 private key if configured."""
    pem = (private_key_pem or "").strip().replace("\\n", "\n")
    if not pem:
        return None
    try:
        key = serialization.load_pem_private_key(pem.encode("utf-8"), password=None)
        sig = key.sign(merkle_root.encode("utf-8"), padding.PKCS1v15(), hashes.SHA256())  # type: ignore[union-attr]
        return base64.b64encode(sig).decode("ascii")
    except (ValueError, TypeError, AttributeError):
        return None


def build_blockchain_anchor_summary(
    *,
    tenant_id: str,
    audit_rows: list[dict[str, Any]],
    chain_valid: bool,
    private_key_pem: str = "",
) -> dict[str, Any]:
    """Summarize permissioned blockchain state over tenant audit ledger rows."""
    leaf_hashes = [str(r["row_hash"]) for r in audit_rows]
    merkle_root = compute_merkle_root(leaf_hashes)
    signature = sign_merkle_root_rs256(merkle_root, private_key_pem)
    return {
        "tenantId": tenant_id,
        "ledgerType": "PERMISSIONED_SHA256_MERKLE_CHAIN",
        "blockHeight": len(leaf_hashes),
        "chainValid": chain_valid,
        "merkleRoot": merkle_root,
        "headRowHash": leaf_hashes[-1] if leaf_hashes else None,
        "rs256Signature": signature,
        "signatureAlgorithm": "RS256-PKCS1v15" if signature else "UNSIGNED",
        "anchoredAt": datetime.now(UTC).isoformat(),
    }
