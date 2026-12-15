"""Phase 7 Tests — 3-Tier Permissioned Panchayat Governance Blockchain & PBFT Consensus."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.security.panchayat_chain import PanchayatGovernanceNetwork


class TestPhase7PanchayatBlockchain(unittest.TestCase):
    def test_pbft_consensus_replication_anchoring_and_public_proof(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            net = PanchayatGovernanceNetwork("tn-kkh", anchor_dir=Path(tmp))
            tx = net.create_panchayat_tx(
                tx_type="EXPENDITURE",
                asset_uid="TN-KKH-RD-001",
                block_code="BLK_AGA",
                panchayat_code="VP_PARAKKAI",
                amount_inr=425000.0,
                payload={"scheme": "MGNREGA", "billStage": "PAID"},
            )
            block = net.sync_and_commit_pbft_block()
            self.assertIsNotNone(block)
            assert block is not None
            self.assertEqual(block.index, 1)
            self.assertEqual(len(block.pbft_votes), 4)

            # Verify external Merkle-root anchor file was created
            anchor_file = Path(tmp) / "tn-kkh_block_1_anchor.json"
            self.assertTrue(anchor_file.is_file())

            # Verify all 4 peer nodes replicated identically
            status = net.verify_network_consensus()
            self.assertTrue(status["consensusHealthy"])
            self.assertEqual(status["blockHeight"], 2)

            # Verify PII-free public Merkle inclusion proof
            proof = net.get_public_audit_proof(tx.tx_id)
            self.assertIsNotNone(proof)
            assert proof is not None
            self.assertTrue(proof["verified"])
            self.assertEqual(proof["publicRecord"]["assetUid"], "TN-KKH-RD-001")

            # Verify tamper detection across peers
            net.nodes["tn-kkh-panchayat-01"].ledger[-1].block_hash = "tampered"
            tampered_status = net.verify_network_consensus()
            self.assertFalse(tampered_status["consensusHealthy"])


if __name__ == "__main__":
    unittest.main()
