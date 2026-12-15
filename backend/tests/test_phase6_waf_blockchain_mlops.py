"""Phase 6 Tests — Native WAF, Permissioned Blockchain Merkle Proofs, AgentOps & MLOps."""

from __future__ import annotations

import unittest

from backend.agents.agentops import summarize_agentops_metrics
from backend.ml_training.mlops_pipeline import verify_incoming_assets_payload
from backend.security.blockchain import (
    build_merkle_inclusion_proof,
    compute_merkle_root,
    verify_merkle_inclusion_proof,
)
from backend.security.firewall import inspect_payload_for_waf


class TestPhase6GovTechHardening(unittest.TestCase):
    def test_waf_detects_sqli_xss_traversal_ssrf_and_allows_clean_tamil_text(self) -> None:
        self.assertEqual(inspect_payload_for_waf("?q=' OR 1=1--"), "SQL_INJECTION")
        self.assertEqual(inspect_payload_for_waf("<script>alert(1)</script>"), "XSS_PAYLOAD")
        self.assertEqual(inspect_payload_for_waf("../../etc/passwd"), "PATH_TRAVERSAL")
        self.assertEqual(inspect_payload_for_waf("http://169.254.169.254/latest/meta-data"), "SSRF_METADATA")
        self.assertIsNone(inspect_payload_for_waf("ராஜாக்கமங்கலம் மழைநீர் வடிகால் #43"))

    def test_permissioned_blockchain_merkle_tree_and_inclusion_proofs(self) -> None:
        leaves = [f"hash_{i:02d}" for i in range(7)]
        root = compute_merkle_root(leaves)
        for idx, leaf in enumerate(leaves):
            proof = build_merkle_inclusion_proof(leaves, idx)
            self.assertTrue(verify_merkle_inclusion_proof(leaf, proof, root))
            self.assertFalse(verify_merkle_inclusion_proof("tampered_hash", proof, root))

    def test_agentops_telemetry_summary(self) -> None:
        summary = summarize_agentops_metrics(
            [
                {"agentName": "MONSOON_BUDGET_AGENT", "status": "COMPLETED", "durationMs": 320},
                {"agentName": "SECURITY_SENTINEL_AGENT", "status": "COMPLETED", "durationMs": 850},
            ]
        )
        self.assertEqual(summary["totalRuns"], 2)
        self.assertEqual(summary["overallSuccessRate"], 1.0)
        self.assertEqual(len(summary["registeredAgents"]), 5)

    def test_mlops_incoming_data_verification_and_bbox_gate(self) -> None:
        cfg = {"map_bbox": [77.0, 8.0, 77.7, 8.6]}
        res = verify_incoming_assets_payload(
            [
                {"name": "Valid Road", "lat": 8.2, "lng": 77.3},
                {"name": "Out of bounds", "lat": 13.08, "lng": 80.27},
                {"name": "<script>xss</script>", "lat": 8.2, "lng": 77.3},
            ],
            cfg,
        )
        self.assertEqual(res["acceptedCount"], 1)
        self.assertEqual(res["rejectedCount"], 2)


if __name__ == "__main__":
    unittest.main()
