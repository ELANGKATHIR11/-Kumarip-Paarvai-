"""Phase 3 verification suite: AI engines, PostGIS clearance rules, PuLP MILP optimizer & LangGraph agents."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from backend.agents.orchestrator import (
    run_monsoon_budget_agent,
    run_security_sentinel_agent,
)
from backend.ai.cv_engine import CivilCvEngine
from backend.ai.monsoon_engine import MonsoonRiskEngine, build_bilingual_shap_factors
from backend.ai.sentinel_engine import SecuritySentinelEngine
from backend.ai.voice_engine import TamilVoiceEngine
from backend.analytics.budget_optimizer import optimize_budget_plan
from backend.analytics.clearance import evaluate_clearance_rules
from backend.analytics.reports import (
    compute_contractor_durability,
    compute_habitation_gaps,
)
from backend.scripts.bootstrap_tenant import load_tenant_config
from backend.security.audit import GENESIS_HASH, AuditRowSnapshot, compute_row_hash

REPO_ROOT = Path(__file__).resolve().parents[2]
TENANT_CFG_PATH = REPO_ROOT / "backend" / "config" / "tenants" / "kanniyakumari.json"


def _sample_asset(
    uid: str,
    block_code: str,
    aci: float,
    risk: float,
    cost_lakhs: float,
    citizens: int,
    dlp_expiry: str | None = None,
) -> dict:
    works = []
    if dlp_expiry:
        works.append(
            {
                "id": f"WRK-{uid}",
                "scheme": "MGSMT",
                "year": 2025,
                "titleTa": "சாலை சீரமைப்பு",
                "titleEn": "Road Rehab",
                "costLakhs": cost_lakhs,
                "contractor": "Rural Works Contractor #01",
                "contractorId": "CTR-001",
                "dlpYears": 5,
                "dlpExpiryDate": dlp_expiry,
                "billStatus": "PAID",
                "completedDate": "2025-02-01",
            }
        )
    return {
        "uid": uid,
        "qrToken": f"QR-{uid}",
        "assetClass": "RURAL_ROAD",
        "nameTa": f"சாலை {uid}",
        "nameEn": f"Road {uid}",
        "blockCode": block_code,
        "blockTa": block_code,
        "blockEn": block_code,
        "panchayatTa": "VP",
        "panchayatEn": "VP",
        "habitationTa": "Hab",
        "habitationEn": "Hab",
        "geometry": {"type": "Point", "coordinates": [0.0, 0.0]},
        "centroid": [0.0, 0.0],
        "currentAci": aci,
        "monsoonFailureRisk": risk,
        "coastalExposure": True,
        "estimatedRepairLakhs": cost_lakhs,
        "citizensServed": citizens,
        "lengthOrCapacityTa": "1.2 கி.மீ",
        "lengthOrCapacityEn": "1.2 km",
        "photoUrl": None,
        "lastInspectedDate": "2026-01-10",
        "aciHistory": [],
        "shapFactors": [],
        "workHistory": works,
    }


class TestPhase3AiEnginesHonestFallbacks(unittest.TestCase):
    def test_cv_and_monsoon_engines_report_model_not_trained_without_fake_data(self) -> None:
        tenant_cfg = load_tenant_config(TENANT_CFG_PATH)
        weights = tenant_cfg["scoring_policy"]["defect_severity_weights"]

        with tempfile.TemporaryDirectory() as tmp:
            cv_res = CivilCvEngine(tmp).inspect_image_bytes(
                b"fakebytes", defect_severity_weights=weights
            )
            self.assertEqual(cv_res["status"], "MODEL_NOT_TRAINED")
            self.assertEqual(cv_res["defects"], [])
            self.assertIsNone(cv_res["suggestedAci"])
            self.assertTrue(cv_res["requiresHumanReview"])

            monsoon_res = MonsoonRiskEngine(tmp).predict_asset_risk(
                _sample_asset("A-1", "BLK1", 42.0, 0.8, 12.0, 1500),
                {"rain_30d_mm": 180.0, "forecast_rain_7d_mm": 45.0},
            )
            self.assertEqual(monsoon_res["status"], "MODEL_NOT_TRAINED")
            self.assertIsNone(monsoon_res["predictedFailureProb"])
            self.assertEqual(monsoon_res["shapFactors"], [])

    def test_voice_engine_reports_unconfigured_honestly_when_no_keys(self) -> None:
        engine = TamilVoiceEngine(bhashini_api_key="", bhashini_user_id="", groq_api_key="")
        res = asyncio.run(engine.transcribe_audio_bytes(b"audio"))
        self.assertEqual(res["status"], "UNCONFIGURED")
        self.assertEqual(res["transcriptTa"], "")

    def test_bilingual_shap_factor_builder(self) -> None:
        vec = [0.0, 35.0, 65.0, 500.0, 1.0, 2.0, 1.0, 6.0, 0.0, 1.0, 220.0, 610.0, 95.0, 12.0, 60.0, 38.0]
        ranking = [
            {"feature": "aci_deficit", "mean_abs_shap": 0.24},
            {"feature": "rain_90d_mm", "mean_abs_shap": 0.19},
            {"feature": "coastal_flag", "mean_abs_shap": 0.11},
        ]
        factors = build_bilingual_shap_factors(vec, ranking, top_k=3)
        self.assertEqual(len(factors), 3)
        self.assertTrue(all(f["labelTa"] and f["labelEn"] for f in factors))


class TestPhase3ClearanceBudgetAndReports(unittest.TestCase):
    def test_clearance_red_amber_green_verdicts(self) -> None:
        today = date(2026, 12, 14)

        red = evaluate_clearance_rules(
            asset_uid="AST-1",
            proposed_scheme="MGSMT",
            estimated_repair_lakhs=18.5,
            candidate_works=[
                {
                    "asset_uid": "AST-1",
                    "distance_meters": 0.0,
                    "work": {
                        "id": "W1",
                        "scheme": "PMGSY",
                        "year": 2024,
                        "titleTa": "சாலை",
                        "titleEn": "Road",
                        "costLakhs": 20.0,
                        "contractor": "CTR-A",
                        "contractorId": "CTR-A",
                        "dlpYears": 5,
                        "dlpExpiryDate": "2029-05-01",
                        "billStatus": "PAID",
                        "completedDate": "2024-05-01",
                    },
                }
            ],
            duplicate_lookback_months=36,
            as_of_date=today,
        )
        self.assertEqual(red["status"], "RED_DLP_LOCKOUT")
        self.assertGreater(red["remainingDlpDays"], 800)
        self.assertEqual(red["potentialSavingsLakhs"], 20.0)

        amber = evaluate_clearance_rules(
            asset_uid="AST-2",
            proposed_scheme="15TH_FC",
            estimated_repair_lakhs=9.0,
            candidate_works=[
                {
                    "asset_uid": "AST-2B",
                    "distance_meters": 14.5,
                    "work": {
                        "id": "W2",
                        "scheme": "MGNREGA",
                        "year": 2024,
                        "titleTa": "வடிகால்",
                        "titleEn": "Drain",
                        "costLakhs": 8.2,
                        "contractor": "CTR-B",
                        "contractorId": "CTR-B",
                        "dlpYears": 1,
                        "dlpExpiryDate": "2025-06-01",
                        "billStatus": "PAID",
                        "completedDate": "2024-06-01",
                    },
                }
            ],
            duplicate_lookback_months=36,
            as_of_date=today,
        )
        self.assertEqual(amber["status"], "AMBER_DUPLICATE_RISK")
        self.assertEqual(amber["overlapDistanceMeters"], 14.5)
        self.assertEqual(amber["conflictingAssetUid"], "AST-2B")

        green = evaluate_clearance_rules(
            asset_uid="AST-3",
            proposed_scheme="JJM",
            estimated_repair_lakhs=11.0,
            candidate_works=[],
            duplicate_lookback_months=36,
            as_of_date=today,
        )
        self.assertEqual(green["status"], "GREEN_CLEARED")
        self.assertEqual(green["potentialSavingsLakhs"], 0.0)

    def test_budget_optimizer_excludes_active_dlp_and_enforces_block_equity(self) -> None:
        tenant_cfg = load_tenant_config(TENANT_CFG_PATH)
        pulp_weights = tenant_cfg["scoring_policy"]["pulp_weights"]
        as_of = date(2026, 12, 14)

        assets = [
            _sample_asset("DLP-LOCKED", "BLK_A", 20.0, 0.95, 10.0, 5000, dlp_expiry="2028-01-01"),
            _sample_asset("A1", "BLK_A", 30.0, 0.90, 20.0, 4000),
            _sample_asset("A2", "BLK_A", 35.0, 0.85, 20.0, 3500),
            _sample_asset("A3", "BLK_A", 40.0, 0.80, 20.0, 3200),
            _sample_asset("B1", "BLK_B", 32.0, 0.88, 22.0, 3800),
            _sample_asset("B2", "BLK_B", 45.0, 0.72, 18.0, 2900),
            _sample_asset("C1", "BLK_C", 28.0, 0.91, 25.0, 4200),
        ]

        plan = optimize_budget_plan(
            assets=assets,
            budget_lakhs=80.0,
            pulp_weights=pulp_weights,
            block_equity_cap_ratio=0.45,  # max 36L per block
            as_of_date=as_of,
        )
        selected_uids = {item["asset"]["uid"] for item in plan["selectedItems"]}
        skipped_uids = {a["uid"] for a in plan["skippedDlpAssets"]}
        self.assertIn("DLP-LOCKED", skipped_uids)
        self.assertNotIn("DLP-LOCKED", selected_uids)
        self.assertLessEqual(plan["allocatedLakhs"], 80.0)

        # Verify block equity cap (<= 36L per block)
        spend_by_block: dict[str, float] = {}
        for item in plan["selectedItems"]:
            blk = item["asset"]["blockCode"]
            spend_by_block[blk] = spend_by_block.get(blk, 0.0) + item["costLakhs"]
        for blk, spend in spend_by_block.items():
            self.assertLessEqual(spend, 36.01, f"Block {blk} exceeded 45% equity cap: {spend}L")

    def test_contractor_durability_and_habitation_gaps(self) -> None:
        assets = [
            _sample_asset("R1", "BLK_A", 42.0, 0.8, 15.0, 2000, dlp_expiry="2028-01-01"),
            _sample_asset("R2", "BLK_B", 82.0, 0.2, 10.0, 1500, dlp_expiry="2024-01-01"),
        ]
        durability = compute_contractor_durability(assets, as_of_date=date(2026, 12, 14))
        self.assertEqual(len(durability), 1)
        self.assertEqual(durability[0]["dlpBreaches"], 1)

        gaps = compute_habitation_gaps(
            assets=assets,
            blocks=[{"code": "BLK_A", "nameTa": "அ", "nameEn": "Block A", "center": [1.0, 1.0], "population": 25000}],
            schemes=[{"code": "JJM"}, {"code": "15TH_FC"}],
        )
        self.assertGreaterEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["recommendedScheme"], "JJM")


class TestPhase3LangGraphAgentsAndSentinel(unittest.TestCase):
    def test_monsoon_budget_agent_and_security_sentinel_agent_end_to_end(self) -> None:
        tenant_cfg = load_tenant_config(TENANT_CFG_PATH)
        policy = tenant_cfg["scoring_policy"]

        with tempfile.TemporaryDirectory() as tmp:
            assets = [
                _sample_asset("AST-10", "BLK_A", 32.0, 0.88, 15.0, 3200),
                _sample_asset("AST-11", "BLK_B", 29.0, 0.91, 18.0, 4100),
                _sample_asset("AST-12", "BLK_A", 25.0, 0.93, 12.0, 2500, dlp_expiry="2029-01-01"),
            ]
            run = run_monsoon_budget_agent(
                tenant_id="tn-kkh",
                district_name_ta=tenant_cfg["district_name_ta"],
                district_name_en=tenant_cfg["district_name_en"],
                initiated_by="admin@test.gov.in",
                budget_cap_lakhs=40.0,
                assets=assets,
                weather_summary={"rain_30d_mm": 210.0, "forecast_rain_7d_mm": 64.5},
                policy=policy,
                monsoon_engine=MonsoonRiskEngine(tmp),
            )
            self.assertEqual(run["agentName"], "MONSOON_BUDGET_AGENT")
            self.assertEqual(run["status"], "COMPLETED")
            self.assertEqual(len(run["toolTraces"]), 4)
            self.assertTrue(run["summaryTa"] and run["summaryEn"])

            # Test Security Sentinel Agent detects BOTH pHash replay and GPS teleport
            t1 = datetime(2026, 12, 14, 10, 0, 0, tzinfo=UTC)
            t2 = t1 + timedelta(minutes=2)  # 2 minutes later, ~110 km away -> impossible travel speed
            inspections = [
                {
                    "asset_uid": "AST-10",
                    "actor_email": "field@test.gov.in",
                    "captured_at": t1,
                    "gps_lat": 10.0,
                    "gps_lon": 76.0,
                    "asset_centroid_lat": 10.0,
                    "asset_centroid_lon": 76.0,
                    "photo_phash": "abcdef0123456789",
                },
                {
                    "asset_uid": "AST-11",
                    "actor_email": "field@test.gov.in",
                    "captured_at": t2,
                    "gps_lat": 11.0,
                    "gps_lon": 76.0,
                    "asset_centroid_lat": 11.0,
                    "asset_centroid_lon": 76.0,
                    "photo_phash": "abcdef0123456788",  # 1-bit Hamming distance -> pHash replay!
                },
            ]
            ts_str = t1.isoformat()
            h1 = compute_row_hash(
                prev_hash=GENESIS_HASH,
                tenant_id="tn-kkh",
                actor_id="u1",
                action="BOOTSTRAP_TENANT",
                entity_id="tn-kkh",
                metadata={},
                iso_timestamp=ts_str,
            )
            audit_rows = [
                AuditRowSnapshot(
                    log_id=1,
                    tenant_id="tn-kkh",
                    actor_user_id="u1",
                    action="BOOTSTRAP_TENANT",
                    entity_id="tn-kkh",
                    metadata_json={},
                    prev_hash=GENESIS_HASH,
                    row_hash=h1,
                    created_at=ts_str,
                )
            ]

            sec_run = run_security_sentinel_agent(
                tenant_id="tn-kkh",
                district_name_ta=tenant_cfg["district_name_ta"],
                district_name_en=tenant_cfg["district_name_en"],
                initiated_by="scheduler",
                inspections=inspections,
                audit_rows=audit_rows,
                policy=policy,
                sentinel_engine=SecuritySentinelEngine(tmp),
            )
            self.assertEqual(sec_run["agentName"], "SECURITY_SENTINEL_AGENT")
            self.assertEqual(sec_run["status"], "COMPLETED")
            threat_types = {t["eventType"] for t in sec_run["output"]["threats"]}
            self.assertIn("PHASH_REPLAY", threat_types)
            self.assertIn("GPS_TELEPORT", threat_types)
            self.assertTrue(sec_run["output"]["auditVerification"]["valid"])


if __name__ == "__main__":
    unittest.main()
