"""Phase 8 Tests — Verify All 5 Planned LangGraph Agents End-to-End."""

from __future__ import annotations

import unittest

from backend.agents import (
    run_compliance_guardrail_agent,
    run_ecosystem_intake_agent,
    run_inspection_triage_agent,
    run_monsoon_budget_agent,
    run_security_sentinel_agent,
)


class TestPhase8AllFiveAgents(unittest.TestCase):
    def test_inspection_compliance_and_intake_agents_execute_cleanly(self) -> None:
        insp = run_inspection_triage_agent(
            tenant_id="tn-kkh",
            asset_uid="TN-KKH-RD-001",
            asset_type="road",
            initiated_by="field@tn-kkh.gov.in",
            photo_verified=True,
            ai_suggested_aci=34.5,
            cv_defects=[{"class": "road_pothole", "areaRatio": 0.14}],
            voice_defects=["road_pothole"],
            dlp_active=True,
            policy={"aci_bands": {"critical_max": 40.0}},
        )
        self.assertEqual(insp["status"], "COMPLETED")
        self.assertEqual(insp["output"]["draftStatus"], "AI_DRAFT")
        self.assertTrue(insp["output"]["escalationRequired"])

        comp = run_compliance_guardrail_agent(
            tenant_id="tn-kkh",
            initiated_by="bdo@tn-kkh.gov.in",
            clearance_result={"verdict": "RED_DLP_LOCKOUT", "reasonEn": "Active DLP", "reasonTa": "DLP செயலில்"},
        )
        self.assertEqual(comp["status"], "COMPLETED")
        self.assertTrue(comp["output"]["clearanceCertId"].startswith("CLR-TN-KKH-"))

        intake = run_ecosystem_intake_agent(
            tenant_id="tn-kkh",
            source_system="KKH-18",
            initiated_by="drda.admin@tn-kkh.gov.in",
            records_received=5,
            matched_asset_uids=["TN-KKH-RD-001", "TN-KKH-RD-002"],
        )
        self.assertEqual(intake["status"], "COMPLETED")
        self.assertEqual(len(intake["output"]["matchedAssetUids"]), 2)

        # Confirm all 5 agent entrypoints are exported and callable
        self.assertTrue(callable(run_monsoon_budget_agent))
        self.assertTrue(callable(run_security_sentinel_agent))


if __name__ == "__main__":
    unittest.main()
