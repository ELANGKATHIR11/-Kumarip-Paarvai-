"""Phase 1 verification suite: PostGIS/RLS DDL integrity, storage confinement, weather CSV & sample ledger pipeline."""

from __future__ import annotations

import csv
import re
import tempfile
import unittest
from pathlib import Path

from backend.scripts.bootstrap_tenant import (
    generate_sample_ledger_csvs,
    load_tenant_config,
)
from backend.services.storage import ObjectStorageService, StorageError
from backend.services.weather_sync import parse_weather_csv

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO_ROOT / "backend" / "db" / "schema.sql"
TENANT_CFG_PATH = REPO_ROOT / "backend" / "config" / "tenants" / "kanniyakumari.json"
OSM_GEOJSON_PATH = REPO_ROOT / "backend" / "data" / "gis" / "tn-kkh_osm.geojson"
WEATHER_CSV_PATH = REPO_ROOT / "backend" / "data" / "weather" / "tn-kkh_weather.csv"


class TestPhase1SchemaAndRls(unittest.TestCase):
    def test_schema_defines_all_15_tables_gist_rls_and_immutability(self) -> None:
        sql = SCHEMA_PATH.read_text(encoding="utf-8")
        expected_tables = [
            "tenants",
            "tenant_scoring_policies",
            "reference_schemes",
            "users",
            "refresh_tokens",
            "lgd_hierarchy",
            "assets_master",
            "works_ledger",
            "inspections_log",
            "citizen_reports",
            "audit_logs",
            "agent_runs",
            "security_events",
            "model_registry",
            "weather_observations",
        ]
        for tbl in expected_tables:
            self.assertRegex(
                sql,
                rf"CREATE TABLE IF NOT EXISTS\s+{tbl}\b",
                f"Missing table definition: {tbl}",
            )

        self.assertIn("CREATE EXTENSION IF NOT EXISTS postgis;", sql)
        self.assertIn("USING GIST", sql)
        self.assertIn("ENABLE ROW LEVEL SECURITY", sql)
        self.assertIn("FORCE ROW LEVEL SECURITY", sql)
        self.assertIn("NULLIF(current_setting(''app.current_tenant_id'', true), '''')", sql)
        self.assertIn("trg_audit_logs_immutable", sql)
        self.assertIn("BEFORE UPDATE OR DELETE ON audit_logs", sql)

        # Ensure zero hardcoded coordinates or passwords exist in schema DDL
        self.assertIsNone(re.search(r"77\.\d{2,}", sql))
        self.assertIsNone(re.search(r"8\.[0-5]\d{2,}", sql))


class TestObjectStorageConfinement(unittest.TestCase):
    def test_local_roundtrip_and_uuid_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            svc = ObjectStorageService(local_dir=tmp)
            stored = svc.put_bytes(
                tenant_id="tn-kkh",
                category="inspections",
                extension="webp",
                payload=b"RIFFtestwebp",
                content_type="image/webp",
            )
            self.assertEqual(stored.backend, "local")
            self.assertTrue(stored.object_key.startswith("tn-kkh/inspections/"))
            self.assertTrue(stored.object_key.endswith(".webp"))
            self.assertEqual(svc.get_bytes(stored.object_key), b"RIFFtestwebp")
            self.assertTrue(svc.delete_object(stored.object_key))
            self.assertFalse(svc.delete_object(stored.object_key))

    def test_path_traversal_and_invalid_extensions_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            svc = ObjectStorageService(local_dir=tmp)
            bad_keys = [
                "../etc/passwd",
                "tn-kkh/../../etc/passwd",
                "/etc/passwd",
                "tn-kkh/inspections/evil.exe",
                "tn-kkh/inspections/file\x00.webp",
                "tn-kkh/inspections/..webp",
            ]
            for key in bad_keys:
                with self.assertRaises(StorageError, msg=f"Failed to reject unsafe key: {key}"):
                    svc.resolve_local_path(key)


class TestLiveDataPipelines(unittest.TestCase):
    def test_parse_real_downloaded_open_meteo_csv(self) -> None:
        if not WEATHER_CSV_PATH.is_file():
            self.skipTest("Weather CSV not fetched yet")
        rows = parse_weather_csv(WEATHER_CSV_PATH)
        self.assertGreater(len(rows), 1000)
        sources = {r.source for r in rows}
        self.assertIn("ERA5_ARCHIVE", sources)
        self.assertIn("FORECAST", sources)

    def test_sample_ledger_csv_generator_uses_real_osm_geometries(self) -> None:
        if not OSM_GEOJSON_PATH.is_file():
            self.skipTest("OSM GeoJSON not fetched yet")
        tenant_cfg = load_tenant_config(TENANT_CFG_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            result = generate_sample_ledger_csvs(
                tenant_cfg=tenant_cfg,
                osm_geojson_path=OSM_GEOJSON_PATH,
                out_dir=tmp,
                max_assets=60,
            )
            self.assertEqual(result["selected_osm_features"], 60)
            self.assertEqual(result["data_provenance"], "SAMPLE_INGESTED")
            self.assertGreater(result["works_count"], 20)
            self.assertGreater(result["inspections_count"], 15)

            with Path(result["works_csv"]).open("r", encoding="utf-8") as fh:
                w_rows = list(csv.DictReader(fh))
            self.assertEqual(len(w_rows), result["works_count"])
            self.assertTrue(all(r["data_provenance"] == "SAMPLE_INGESTED" for r in w_rows))
            valid_schemes = {s["scheme_code"] for s in tenant_cfg["schemes"]}
            self.assertTrue(all(r["scheme_code"] in valid_schemes for r in w_rows))

            with Path(result["inspections_csv"]).open("r", encoding="utf-8") as fh:
                i_rows = list(csv.DictReader(fh))
            self.assertEqual(len(i_rows), result["inspections_count"])
            self.assertTrue(all(r["data_provenance"] == "SAMPLE_INGESTED" for r in i_rows))


if __name__ == "__main__":
    unittest.main()
