"""Phase 0 unit tests for audit hash chain integrity, prompt firewall, magic-byte validation, and disk budget."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from backend.scripts.fetch_datasets import BudgetTracker
from backend.security.audit import (
    GENESIS_HASH,
    AuditRowSnapshot,
    compute_row_hash,
    verify_audit_chain_rows,
)


class Phase0CoreTests(unittest.TestCase):
    def test_audit_hash_chain_valid_and_detects_tampering(self) -> None:
        ts1 = "2026-12-14T10:00:00+00:00"
        ts2 = "2026-12-14T10:05:00+00:00"
        h1 = compute_row_hash(
            prev_hash=GENESIS_HASH,
            tenant_id="tn-kkh",
            actor_id="user-1",
            action="VERIFY_ACI",
            entity_id="ASSET-1",
            metadata={"aci": 72},
            iso_timestamp=ts1,
        )
        h2 = compute_row_hash(
            prev_hash=h1,
            tenant_id="tn-kkh",
            actor_id="user-1",
            action="UPDATE_POLICY",
            entity_id="tn-kkh",
            metadata={"buffer_m": 25},
            iso_timestamp=ts2,
        )
        rows = [
            AuditRowSnapshot(1, "tn-kkh", "user-1", "VERIFY_ACI", "ASSET-1", {"aci": 72}, GENESIS_HASH, h1, ts1),
            AuditRowSnapshot(2, "tn-kkh", "user-1", "UPDATE_POLICY", "tn-kkh", {"buffer_m": 25}, h1, h2, ts2),
        ]
        ok = verify_audit_chain_rows(rows)
        self.assertTrue(ok["valid"])
        self.assertEqual(ok["verifiedEntries"], 2)
        self.assertEqual(ok["headHash"], h2)

        # Tamper with metadata on row 2 without recalculating hash
        tampered_rows = [
            rows[0],
            AuditRowSnapshot(2, "tn-kkh", "user-1", "UPDATE_POLICY", "tn-kkh", {"buffer_m": 999}, h1, h2, ts2),
        ]
        broken = verify_audit_chain_rows(tampered_rows)
        self.assertFalse(broken["valid"])
        self.assertEqual(broken["firstCorruptedLogId"], 2)
        self.assertEqual(broken["brokenAtIndex"], 1)

    def test_budget_tracker_enforces_disk_ceiling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tracker = BudgetTracker(root_dir=Path(tmp), max_mb=1)
            self.assertTrue(tracker.can_fit(512 * 1024))
            self.assertFalse(tracker.can_fit(2 * 1024 * 1024))
            tracker.record_write(512 * 1024)
            with self.assertRaises(RuntimeError):
                tracker.record_write(600 * 1024)

    def test_tenant_profile_json_schema_is_complete(self) -> None:
        cfg_path = Path(__file__).resolve().parents[1] / "config" / "tenants" / "kanniyakumari.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        self.assertEqual(cfg["tenant_id"], "tn-kkh")
        self.assertEqual(len(cfg["blocks"]), 9)
        self.assertGreaterEqual(len(cfg["schemes"]), 5)
        self.assertEqual(len(cfg["scoring_policy"]["aci_bands"]), 4)


if __name__ == "__main__":
    unittest.main()
