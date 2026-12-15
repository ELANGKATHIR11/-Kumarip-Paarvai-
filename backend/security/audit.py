"""Cryptographically hash-chained immutable audit ledger & genesis-to-head verifier."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


GENESIS_HASH = "0" * 64


def canonical_json(metadata: dict[str, Any] | None) -> str:
    """Deterministic canonical JSON serialization for tamper-evident hashing."""
    return json.dumps(metadata or {}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def normalize_iso_timestamp(ts: datetime | str) -> str:
    if isinstance(ts, str):
        return ts
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    return ts.astimezone(UTC).isoformat()


def compute_row_hash(
    *,
    prev_hash: str,
    tenant_id: str,
    actor_id: str,
    action: str,
    entity_id: str,
    metadata: dict[str, Any] | None,
    iso_timestamp: str,
) -> str:
    """Compute SHA-256 ledger block hash:
    SHA256(prev_row_hash || tenant_id || actor_id || action || entity_id || canonical_json(metadata) || iso_timestamp)
    """
    payload = "||".join(
        [
            prev_hash,
            tenant_id,
            actor_id,
            action,
            entity_id,
            canonical_json(metadata),
            iso_timestamp,
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class AuditRowSnapshot:
    log_id: int
    tenant_id: str
    actor_user_id: str
    action: str
    entity_id: str
    metadata_json: dict[str, Any]
    prev_hash: str
    row_hash: str
    created_at: datetime | str


def verify_audit_chain_rows(rows: Sequence[AuditRowSnapshot]) -> dict[str, Any]:
    """Recompute cryptographic SHA-256 chain from genesis and return frontend-compatible proof."""
    checked_at = datetime.now(UTC).isoformat()
    if not rows:
        return {
            "valid": True,
            "verifiedEntries": 0,
            "totalBlocks": 0,
            "headHash": GENESIS_HASH,
            "checkedAt": checked_at,
            "brokenAtIndex": None,
            "firstCorruptedLogId": None,
            "messageTa": "தணிக்கை சங்கிலியில் பதிவுகள் எதுவும் இல்லை (ஆரம்ப நிலை சரிபார்க்கப்பட்டது).",
            "messageEn": "Audit chain is empty (genesis state verified).",
        }

    expected_prev = GENESIS_HASH
    head_hash = GENESIS_HASH

    for idx, row in enumerate(rows):
        if row.prev_hash != expected_prev:
            return {
                "valid": False,
                "verifiedEntries": idx,
                "totalBlocks": len(rows),
                "headHash": head_hash,
                "checkedAt": checked_at,
                "brokenAtIndex": idx,
                "firstCorruptedLogId": row.log_id,
                "messageTa": f"தணிக்கை சங்கிலி முறிவு: பதிவு எண் #{row.log_id} முந்தைய ஹாஷ் பொருந்தவில்லை.",
                "messageEn": f"Audit chain broken at log #{row.log_id}: previous hash mismatch.",
            }

        expected_hash = compute_row_hash(
            prev_hash=row.prev_hash,
            tenant_id=row.tenant_id,
            actor_id=row.actor_user_id,
            action=row.action,
            entity_id=row.entity_id,
            metadata=row.metadata_json,
            iso_timestamp=normalize_iso_timestamp(row.created_at),
        )
        if row.row_hash != expected_hash:
            return {
                "valid": False,
                "verifiedEntries": idx,
                "totalBlocks": len(rows),
                "headHash": head_hash,
                "checkedAt": checked_at,
                "brokenAtIndex": idx,
                "firstCorruptedLogId": row.log_id,
                "messageTa": f"தணிக்கை மாற்றம் கண்டறியப்பட்டது: பதிவு எண் #{row.log_id} ஹாஷ் செல்லுபடியாகவில்லை.",
                "messageEn": f"Audit tamper detected at log #{row.log_id}: row hash digest mismatch.",
            }

        expected_prev = row.row_hash
        head_hash = row.row_hash

    return {
        "valid": True,
        "verifiedEntries": len(rows),
        "totalBlocks": len(rows),
        "headHash": head_hash,
        "checkedAt": checked_at,
        "brokenAtIndex": None,
        "firstCorruptedLogId": None,
        "messageTa": f"{len(rows)} தணிக்கை பதிவுகளும் ஆரம்ப ஹாஷ் முதல் முழுமையாக சரிபார்க்கப்பட்டன.",
        "messageEn": f"All {len(rows)} audit ledger blocks cryptographically verified from genesis.",
    }


async def append_audit_log(
    session: AsyncSession,
    *,
    tenant_id: str,
    actor_user_id: str,
    actor_role: str,
    action: str,
    entity_type: str,
    entity_id: str,
    metadata: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> dict[str, Any]:
    """Append an immutable hash-chained record inside a tenant-serialized PostgreSQL transaction."""
    from sqlalchemy import text

    # Serialize concurrent chain appends per tenant using transaction-scoped advisory lock
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
        {"lock_key": f"audit_chain:{tenant_id}"},
    )

    prev_row = (
        await session.execute(
            text(
                """
                SELECT row_hash
                FROM audit_logs
                WHERE tenant_id = :tenant_id
                ORDER BY log_id DESC
                LIMIT 1
                """
            ),
            {"tenant_id": tenant_id},
        )
    ).first()

    prev_hash = str(prev_row[0]) if prev_row else GENESIS_HASH
    created_at = datetime.now(UTC)
    iso_ts = created_at.isoformat()
    meta_dict = metadata or {}

    row_hash = compute_row_hash(
        prev_hash=prev_hash,
        tenant_id=tenant_id,
        actor_id=actor_user_id,
        action=action,
        entity_id=entity_id,
        metadata=meta_dict,
        iso_timestamp=iso_ts,
    )

    inserted = (
        await session.execute(
            text(
                """
                INSERT INTO audit_logs (
                    tenant_id, actor_user_id, actor_role, action,
                    entity_type, entity_id, metadata_json, ip_address,
                    prev_hash, row_hash, created_at
                )
                VALUES (
                    :tenant_id, :actor_user_id, :actor_role, :action,
                    :entity_type, :entity_id, CAST(:metadata_json AS jsonb), :ip_address,
                    :prev_hash, :row_hash, :created_at
                )
                RETURNING log_id, row_hash, prev_hash, created_at
                """
            ),
            {
                "tenant_id": tenant_id,
                "actor_user_id": actor_user_id,
                "actor_role": actor_role,
                "action": action,
                "entity_type": entity_type,
                "entity_id": entity_id,
                "metadata_json": canonical_json(meta_dict),
                "ip_address": ip_address or "",
                "prev_hash": prev_hash,
                "row_hash": row_hash,
                "created_at": created_at,
            },
        )
    ).first()

    return {
        "log_id": int(inserted[0]) if inserted else 0,
        "row_hash": row_hash,
        "prev_hash": prev_hash,
        "created_at": iso_ts,
    }
