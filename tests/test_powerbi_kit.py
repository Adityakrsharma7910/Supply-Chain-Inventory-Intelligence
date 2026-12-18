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
        self.assertEqual(
            display_names,
            [
                "Executive Overview [DEMO DATA]",
                "Sales Analysis [DEMO DATA]",
                "Delivery Performance [DEMO DATA]",
                "Inventory Intelligence [SIMULATED]",
                "Supplier & Procurement [SIMULATED]",
            ],
        )

    def test_no_personal_machine_paths_in_powerbi_project(self):
        for path in POWERBI_DIR.rglob("*"):
            if path.is_file() and path.suffix in (".tmdl", ".pbip", ".pbism", ".pbir", ".json", ".dax", ".md"):
                content = path.read_text(encoding="utf-8")
                self.assertNotIn("C:\\Users\\", content, f"Hard-coded user path found in {path}")
                self.assertNotIn("Lenovo", content, f"Personal machine username found in {path}")

    def test_tmdl_model_relationships_and_parameter(self):
        def_dir = POWERBI_DIR / "Supply_Chain_Dashboard.SemanticModel" / "definition"
        expr_text = (def_dir / "expressions.tmdl").read_text(encoding="utf-8")
        self.assertIn("expression DataFolderPath =", expr_text)
        self.assertIn("IsParameterQuery=true", expr_text)
        self.assertIn("C:\\path\\to\\Supply-Chain-Inventory-Intelligence\\data\\processed", expr_text)

        # Every CSV-backed table partition must reference DataFolderPath
        tables_dir = def_dir / "tables"
        for tmdl_path in tables_dir.glob("*.tmdl"):
            if tmdl_path.name == "_Measures.tmdl":
                continue
            self.assertIn(
                "DataFolderPath &",
                tmdl_path.read_text(encoding="utf-8"),
                f"{tmdl_path.name} does not use DataFolderPath parameter",
            )

        dim_date = (tables_dir / "DimDate.tmdl").read_text(encoding="utf-8")
        self.assertIn("dataCategory: Time", dim_date)
        self.assertIn("isKey", dim_date)
        self.assertIn("sortByColumn: month", dim_date)

        rels = (def_dir / "relationships.tmdl").read_text(encoding="utf-8")
        self.assertEqual(rels.count("relationship "), 14)
        self.assertEqual(rels.count("crossFilteringBehavior: oneDirection"), 14)
        # Ensure zero fact-to-fact joins AND every referenced column exists in its .tmdl table
        table_cols = {}
        for tmdl_path in tables_dir.glob("*.tmdl"):
            cols = set(re.findall(r"^\tcolumn\s+'?([^'\r\n]+)'?$", tmdl_path.read_text(encoding="utf-8"), re.M))
            table_cols[tmdl_path.stem] = {c.strip() for c in cols}
        for m in re.finditer(r"fromColumn:\s*(\w+)\.(\w+)\s+toColumn:\s*(\w+)\.(\w+)", rels):
            ft, fc, tt, tc = m.groups()
            self.assertTrue(ft.startswith("Fact"), f"Expected Fact on many-side: {ft}")
            self.assertTrue(tt.startswith("Dim"), f"Expected Dim on one-side: {tt}")
            self.assertIn(fc, table_cols[ft], f"Missing {ft}.{fc} in TMDL")
            self.assertIn(tc, table_cols[tt], f"Missing {tt}.{tc} in TMDL")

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

    def test_export_expected_kpis_dynamic_breakdowns_and_missing_data(self):
        from src.export_expected_kpis import compute_expected_kpis

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            # Missing files must fail cleanly
            with self.assertRaises(FileNotFoundError):
                compute_expected_kpis(tmp)

            # Build minimal synthetic CSVs with arbitrary custom region/category/mode/month names
            pd.DataFrame(
                [
                    {"order_item_id": 1, "order_id": 10, "product_id": 100, "order_date_only": "2026-01-15", "order_region": "Nordics", "sales": 200.0, "profit": 50.0, "order_item_discount": 0.0},
                    {"order_item_id": 2, "order_id": 11, "product_id": 101, "order_date_only": "2026-02-10", "order_region": "Baltics", "sales": 100.0, "profit": 10.0, "order_item_discount": 5.0},
                ]
            ).to_csv(tmp / "fact_order_items.csv", index=False)
            pd.DataFrame(
                [
                    {"order_id": 10, "order_date": "2026-01-15", "order_region": "Nordics", "shipping_mode": "Drone", "is_delivered": 1, "is_canceled": 0, "is_late": 1, "is_on_time_or_advance": 0},
                    {"order_id": 11, "order_date": "2026-02-10", "order_region": "Baltics", "shipping_mode": "Rail", "is_delivered": 1, "is_canceled": 0, "is_late": 0, "is_on_time_or_advance": 1},
                ]
            ).to_csv(tmp / "fact_delivery.csv", index=False)
            pd.DataFrame(
                [
                    {"product_id": 100, "category_name": "Alpha"},
                    {"product_id": 101, "category_name": "Omega"},
                ]
            ).to_csv(tmp / "dim_product.csv", index=False)
            pd.DataFrame(
                [
                    {"date": "2026-01-15", "year_month": "2026-01"},
                    {"date": "2026-02-10", "year_month": "2026-02"},
                ]
            ).to_csv(tmp / "dim_date.csv", index=False)
            pd.DataFrame(
                [
                    {"date": "2026-02-10", "product_id": 100, "warehouse_id": "WH-1", "closing_stock": 5, "reorder_point": 8, "unit_cost_assumption": 20.0},
                ]
            ).to_csv(tmp / "sim_inventory_latest_snapshot.csv", index=False)
            pd.DataFrame(
                [
                    {"po_id": "PO-1", "supplier_id": "SUP-X", "status": "Received", "is_late_receipt": 0, "purchase_value_assumed": 100.0},
                ]
            ).to_csv(tmp / "sim_purchase_orders.csv", index=False)
            pd.DataFrame(
                [
                    {"supplier_id": "SUP-X", "assumed_lead_time_days": 4},
                ]
            ).to_csv(tmp / "sim_suppliers.csv", index=False)

            df_out, dax_out = compute_expected_kpis(tmp)
            ctxs = set(df_out["filter_context"])
            for expected_ctx in (
                "order_region=Nordics",
                "order_region=Baltics",
                "category_name=Alpha",
                "category_name=Omega",
                "shipping_mode=Drone",
                "shipping_mode=Rail",
                "year_month=2026-01",
                "year_month=2026-02",
                "supplier_id=SUP-X",
            ):
                self.assertIn(expected_ctx, ctxs)
                self.assertIn(expected_ctx, dax_out)

            # Empty CSV must fail cleanly with ValueError
            pd.DataFrame(columns=["supplier_id", "assumed_lead_time_days"]).to_csv(tmp / "sim_suppliers.csv", index=False)
            with self.assertRaises(ValueError):
                compute_expected_kpis(tmp)

    def test_export_expected_kpis_rejects_null_contexts_dups_and_multi_snapshot(self):
        from src.export_expected_kpis import compute_expected_kpis

        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            pd.DataFrame(
                [
                    {"order_item_id": 1, "order_id": 10, "product_id": 100, "order_date_only": "2026-01-15", "order_region": None, "sales": 100.0, "profit": 20.0, "order_item_discount": 0.0},
                    {"order_item_id": 2, "order_id": 11, "product_id": 100, "order_date_only": "2026-01-16", "order_region": "ValidRegion", "sales": 50.0, "profit": 10.0, "order_item_discount": 0.0},
                ]
            ).to_csv(tmp / "fact_order_items.csv", index=False)
            pd.DataFrame(
                [
                    {"order_id": 10, "order_date": "2026-01-15", "order_region": None, "shipping_mode": None, "is_delivered": 1, "is_canceled": 0, "is_late": 0, "is_on_time_or_advance": 1},
                    {"order_id": 11, "order_date": "2026-01-16", "order_region": "ValidRegion", "shipping_mode": "Ground", "is_delivered": 1, "is_canceled": 0, "is_late": 1, "is_on_time_or_advance": 0},
                ]
            ).to_csv(tmp / "fact_delivery.csv", index=False)
            pd.DataFrame([{"product_id": 100, "category_name": None}]).to_csv(tmp / "dim_product.csv", index=False)
            pd.DataFrame([{"date": "2026-01-15", "year_month": "2026-01"}, {"date": "2026-01-16", "year_month": None}]).to_csv(tmp / "dim_date.csv", index=False)
            pd.DataFrame(
                [{"date": "2026-01-16", "product_id": 100, "warehouse_id": "WH-1", "closing_stock": 10, "reorder_point": 5, "unit_cost_assumption": 5.0}]
            ).to_csv(tmp / "sim_inventory_latest_snapshot.csv", index=False)
            # Include one Open PO — must be excluded from Supplier On-Time Rate denominator!
            pd.DataFrame(
                [
                    {"po_id": "PO-1", "supplier_id": "SUP-A", "status": "Received", "is_late_receipt": 0, "purchase_value_assumed": 50.0},
                    {"po_id": "PO-2", "supplier_id": "SUP-A", "status": "Received", "is_late_receipt": 1, "purchase_value_assumed": 50.0},
                    {"po_id": "PO-3", "supplier_id": "SUP-A", "status": "Open", "is_late_receipt": None, "purchase_value_assumed": 50.0},
                ]
            ).to_csv(tmp / "sim_purchase_orders.csv", index=False)
            pd.DataFrame([{"supplier_id": "SUP-A", "assumed_lead_time_days": 6}]).to_csv(tmp / "sim_suppliers.csv", index=False)

            df_out, _ = compute_expected_kpis(tmp)
            # Missing/null labels must NOT produce "=nan" or "=None" filter contexts
            self.assertFalse(df_out["filter_context"].str.lower().str.contains("=nan|=none").any())
            # Supplier On-Time Rate = 1 on-time / 2 received = 0.5 (Open PO excluded!)
            lookup = dict(zip(zip(df_out["measure"], df_out["filter_context"]), df_out["expected_value"]))
            self.assertEqual(lookup[("[SIM] Received POs", "supplier_id=SUP-A")], 2.0)
            self.assertEqual(lookup[("[SIM] Supplier On-Time Rate", "supplier_id=SUP-A")], 0.5)

            # Multi-date latest snapshot MUST raise ValueError
            pd.DataFrame(
                [
                    {"date": "2026-01-15", "product_id": 100, "warehouse_id": "WH-1", "closing_stock": 10, "reorder_point": 5, "unit_cost_assumption": 5.0},
                    {"date": "2026-01-16", "product_id": 101, "warehouse_id": "WH-1", "closing_stock": 10, "reorder_point": 5, "unit_cost_assumption": 5.0},
                ]
            ).to_csv(tmp / "sim_inventory_latest_snapshot.csv", index=False)
            with self.assertRaises(ValueError):
                compute_expected_kpis(tmp)

            # Restore single snapshot date, then inject duplicate key in dim_product -> ValueError
            pd.DataFrame(
                [{"date": "2026-01-16", "product_id": 100, "warehouse_id": "WH-1", "closing_stock": 10, "reorder_point": 5, "unit_cost_assumption": 5.0}]
            ).to_csv(tmp / "sim_inventory_latest_snapshot.csv", index=False)
            pd.DataFrame(
                [{"product_id": 100, "category_name": "A"}, {"product_id": 100, "category_name": "B"}]
            ).to_csv(tmp / "dim_product.csv", index=False)
            with self.assertRaises(ValueError):
                compute_expected_kpis(tmp)

    def test_compare_powerbi_results_pass_fail_missing_and_brackets(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            exp_csv = tmp / "expected.csv"
            act_csv = tmp / "actual.csv"

            # Simulate DAX Studio export with bracketed column headers,
            # extra unexpected row, invalid non-numeric value, and missing row.
            pd.DataFrame(
                [
                    {"measure": "Total Revenue", "filter_context": "Overall", "expected_value": 1000.00},
                    {"measure": "Late Delivery Rate", "filter_context": "Overall", "expected_value": 0.5501},
                    {"measure": "Total Profit", "filter_context": "Overall", "expected_value": 200.00},
                    {"measure": "Cancellation Rate", "filter_context": "Overall", "expected_value": 0.0238},
                ]
            ).to_csv(exp_csv, index=False)

            pd.DataFrame(
                [
                    {"[measure]": "Total Revenue", "[filter_context]": "Overall", "[actual_value]": 1000.005},
                    {"[measure]": "Late Delivery Rate", "[filter_context]": "Overall", "[actual_value]": 0.5371},
                    {"[measure]": "Cancellation Rate", "[filter_context]": "Overall", "[actual_value]": "not_a_number"},
                    {"[measure]": "Unexpected Measure", "[filter_context]": "Overall", "[actual_value]": 42.0},
                ]
            ).to_csv(act_csv, index=False)

            result, all_passed = compare_kpis(exp_csv, act_csv, tolerance=0.01)
            self.assertFalse(all_passed)
            status_map = dict(zip(result["measure"], result["status"]))
            self.assertEqual(status_map["Total Revenue"], "PASS")
            self.assertEqual(status_map["Late Delivery Rate"], "FAIL")
            self.assertEqual(status_map["Total Profit"], "MISSING")
            self.assertEqual(status_map["Cancellation Rate"], "INVALID")
            self.assertEqual(status_map["Unexpected Measure"], "UNEXPECTED")

    def test_compare_powerbi_results_rejects_duplicates_and_exits_nonzero(self):
        import subprocess

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            exp_csv = tmp / "expected.csv"
            act_csv = tmp / "actual.csv"

            pd.DataFrame(
                [{"measure": "Total Revenue", "filter_context": "Overall", "expected_value": 100.0}]
            ).to_csv(exp_csv, index=False)
            pd.DataFrame(
                [
                    {"measure": "Total Revenue", "filter_context": "Overall", "actual_value": 100.0},
                    {"measure": "Total Revenue", "filter_context": "Overall", "actual_value": 100.0},
                ]
            ).to_csv(act_csv, index=False)

            res, passed = compare_kpis(exp_csv, act_csv)
            self.assertFalse(passed)
            self.assertEqual(res.iloc[0]["status"], "DUPLICATE")

            proc = subprocess.run(
                [
                    sys.executable,
                    str(PROJECT_ROOT / "src" / "compare_powerbi_results.py"),
                    "--expected",
                    str(exp_csv),
                    "--actual",
                    str(act_csv),
                ],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
