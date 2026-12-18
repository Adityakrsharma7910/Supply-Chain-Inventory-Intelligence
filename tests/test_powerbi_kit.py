"""Automated tests for the PBIP/TMDL project and Power BI DAX verification kit."""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.compare_powerbi_results import compare_kpis

POWERBI_DIR = PROJECT_ROOT / "powerbi"
VERIF_DIR = POWERBI_DIR / "verification"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"


class TestPBIPAndTMDL(unittest.TestCase):
    def test_pbip_json_manifests_valid(self):
        pbip_path = POWERBI_DIR / "Supply_Chain_Dashboard.pbip"
        pbism_path = POWERBI_DIR / "Supply_Chain_Dashboard.SemanticModel" / "definition.pbism"
        pbir_path = POWERBI_DIR / "Supply_Chain_Dashboard.Report" / "definition.pbir"
        report_path = POWERBI_DIR / "Supply_Chain_Dashboard.Report" / "report.json"

        for p in (pbip_path, pbism_path, pbir_path, report_path):
            self.assertTrue(p.exists(), f"Missing PBIP artifact: {p}")
            json.loads(p.read_text(encoding="utf-8"))

        report_data = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(len(report_data["sections"]), 5)
        display_names = [s["displayName"] for s in report_data["sections"]]
        self.assertTrue(any("[SIMULATED]" in d for d in display_names))

    def test_tmdl_model_relationships_and_parameter(self):
        def_dir = POWERBI_DIR / "Supply_Chain_Dashboard.SemanticModel" / "definition"
        expr_text = (def_dir / "expressions.tmdl").read_text(encoding="utf-8")
        self.assertIn("expression DataFolderPath =", expr_text)
        self.assertIn("IsParameterQuery=true", expr_text)

        dim_date = (def_dir / "tables" / "DimDate.tmdl").read_text(encoding="utf-8")
        self.assertIn("dataCategory: Time", dim_date)
        self.assertIn("isKey", dim_date)

        rels = (def_dir / "relationships.tmdl").read_text(encoding="utf-8")
        self.assertEqual(rels.count("relationship "), 14)
        self.assertEqual(rels.count("crossFilteringBehavior: oneDirection"), 14)
        # Ensure zero fact-to-fact joins
        for m in re.finditer(r"fromColumn:\s*(\w+)\.\w+\s+toColumn:\s*(\w+)\.\w+", rels):
            self.assertTrue(m.group(1).startswith("Fact"), f"Expected Fact on many-side: {m.group(1)}")
            self.assertTrue(m.group(2).startswith("Dim"), f"Expected Dim on one-side: {m.group(2)}")

        measures_tmdl = (def_dir / "tables" / "_Measures.tmdl").read_text(encoding="utf-8")
        self.assertIn("displayFolder: 01 Sales & Profitability", measures_tmdl)
        self.assertIn("displayFolder: 02 Delivery Performance", measures_tmdl)
        self.assertIn("displayFolder: 03 [SIM] Inventory", measures_tmdl)
        self.assertIn("displayFolder: 04 [SIM] Supplier & Procurement", measures_tmdl)
        self.assertIn("formatString: 0.00%", measures_tmdl)
        self.assertIn("formatString: $#,0.00", measures_tmdl)


class TestPowerBIVerificationKit(unittest.TestCase):
    def test_expected_kpis_matches_validate_dax_query(self):
        exp_path = VERIF_DIR / "expected_kpis.csv"
        dax_path = VERIF_DIR / "validate_dax.dax"
        self.assertTrue(exp_path.exists())
        self.assertTrue(dax_path.exists())
        self.assertTrue((VERIF_DIR / "CHECKLIST.md").exists())

        exp_df = pd.read_csv(exp_path)
        self.assertGreaterEqual(len(exp_df), 15)
        self.assertEqual(list(exp_df.columns), ["measure", "filter_context", "expected_value"])

        # Reconcile key overall expected values with pipeline JSON summaries
        with open(PROCESSED_DIR / "data_quality_summary.json", encoding="utf-8") as f:
            dq = json.load(f)
        lookup = {
            (r["measure"], r["filter_context"]): float(r["expected_value"])
            for _, r in exp_df.iterrows()
        }
        self.assertAlmostEqual(lookup[("Total Revenue", "Overall")], dq["total_sales"], places=2)
        self.assertAlmostEqual(lookup[("Total Profit", "Overall")], dq["total_profit"], places=2)
        self.assertAlmostEqual(
            lookup[("Late Delivery Rate", "Overall")] * 100.0,
            dq["late_delivery_rate_pct"],
            places=2,
        )
        self.assertAlmostEqual(
            lookup[("Cancellation Rate", "Overall")] * 100.0,
            dq["cancellation_rate_pct"],
            places=2,
        )

        # Every (measure, filter_context) in expected_kpis.csv must appear in validate_dax.dax
        dax_text = dax_path.read_text(encoding="utf-8")
        dax_pairs = set(
            re.findall(
                r'ROW\("measure",\s*"([^"]+)",\s*"filter_context",\s*"([^"]+)"',
                dax_text,
            )
        )
        exp_pairs = set(zip(exp_df["measure"], exp_df["filter_context"]))
        self.assertEqual(exp_pairs - dax_pairs, set(), "Rows missing from validate_dax.dax")
        self.assertEqual(dax_pairs - exp_pairs, set(), "Extra rows in validate_dax.dax")

    def test_compare_powerbi_results_pass_fail_missing_and_brackets(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            exp_csv = tmp / "expected.csv"
            act_csv = tmp / "actual.csv"

            pd.DataFrame(
                [
                    {"measure": "Total Revenue", "filter_context": "Overall", "expected_value": 1000.00},
                    {"measure": "Late Delivery Rate", "filter_context": "Overall", "expected_value": 0.5501},
                    {"measure": "Total Profit", "filter_context": "Overall", "expected_value": 200.00},
                ]
            ).to_csv(exp_csv, index=False)

            # Simulate DAX Studio export with bracketed column headers
            pd.DataFrame(
                [
                    {"[measure]": "Total Revenue", "[filter_context]": "Overall", "[actual_value]": 1000.005},
                    {"[measure]": "Late Delivery Rate", "[filter_context]": "Overall", "[actual_value]": 0.5371},
                ]
            ).to_csv(act_csv, index=False)

            result, all_passed = compare_kpis(exp_csv, act_csv, tolerance=0.01)
            self.assertFalse(all_passed)
            status_map = dict(zip(result["measure"], result["status"]))
            self.assertEqual(status_map["Total Revenue"], "PASS")
            self.assertEqual(status_map["Late Delivery Rate"], "FAIL")
            self.assertEqual(status_map["Total Profit"], "MISSING")


if __name__ == "__main__":
    unittest.main(verbosity=2)
