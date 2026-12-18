"""Automated unit & reconciliation tests for the Supply Chain & Inventory Intelligence project."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"


class TestPipelineOutputs(unittest.TestCase):
    def test_required_processed_files_exist(self):
        required = [
            "orders_cleaned.csv",
            "dim_product.csv",
            "dim_customer.csv",
            "dim_date.csv",
            "fact_order_items.csv",
            "fact_delivery.csv",
            "sim_products.csv",
            "sim_suppliers.csv",
            "sim_warehouses.csv",
            "sim_inventory_daily.csv",
            "sim_inventory_latest_snapshot.csv",
            "sim_purchase_orders.csv",
            "data_quality_summary.json",
            "simulation_summary.json",
            "reconciliation_report.json",
        ]
        for fname in required:
            self.assertTrue((PROCESSED_DIR / fname).exists(), f"Missing {fname}")

    def test_primary_key_uniqueness(self):
        self.assertTrue(pd.read_csv(PROCESSED_DIR / "dim_product.csv")["product_id"].is_unique)
        self.assertTrue(pd.read_csv(PROCESSED_DIR / "dim_customer.csv")["customer_id"].is_unique)
        self.assertTrue(pd.read_csv(PROCESSED_DIR / "dim_date.csv")["date"].is_unique)
        self.assertTrue(pd.read_csv(PROCESSED_DIR / "fact_order_items.csv")["order_item_id"].is_unique)
        self.assertTrue(pd.read_csv(PROCESSED_DIR / "fact_delivery.csv")["order_id"].is_unique)
        latest = pd.read_csv(PROCESSED_DIR / "sim_inventory_latest_snapshot.csv")
        self.assertFalse(latest.duplicated(subset=["product_id", "warehouse_id"]).any())
        self.assertTrue(pd.read_csv(PROCESSED_DIR / "sim_purchase_orders.csv")["po_id"].is_unique)

    def test_simulation_balance_and_integrity(self):
        inv = pd.read_csv(PROCESSED_DIR / "sim_inventory_daily.csv")
        expected = inv["opening_stock"] + inv["receipts"] - inv["fulfilled_demand"]
        self.assertTrue((inv["closing_stock"] == expected).all())
        self.assertTrue((inv["closing_stock"] >= 0).all())
        self.assertTrue((inv["is_simulated"] == 1).all())

        po = pd.read_csv(PROCESSED_DIR / "sim_purchase_orders.csv")
        recv = po[po["status"] == "Received"]
        self.assertTrue((pd.to_datetime(recv["received_date"]) >= pd.to_datetime(recv["order_date"])).all())

    def test_reconciliation_and_repeatability(self):
        with open(PROCESSED_DIR / "simulation_summary.json", encoding="utf-8") as f:
            sim = json.load(f)
        self.assertTrue(sim["repeatability_verified"])
        self.assertEqual(sim["balance_equation_failures"], 0)
        self.assertEqual(sim["negative_stock_rows"], 0)

        with open(PROCESSED_DIR / "reconciliation_report.json", encoding="utf-8") as f:
            rec = json.load(f)
        self.assertTrue(rec["all_reconciled"])
        self.assertEqual(rec["mismatches"], {})

    def test_notebooks_are_valid_json(self):
        nb_dir = PROJECT_ROOT / "notebooks"
        expected_nbs = [
            "01_data_exploration.ipynb",
            "02_data_cleaning.ipynb",
            "03_sales_delivery_eda.ipynb",
            "04_inventory_simulation.ipynb",
        ]
        for nb_name in expected_nbs:
            path = nb_dir / nb_name
            self.assertTrue(path.exists(), f"Missing notebook {nb_name}")
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            self.assertEqual(data["nbformat"], 4)
            self.assertGreater(len(data["cells"]), 0)

    def test_visual_artifacts_exist(self):
        self.assertEqual(len(list((PROJECT_ROOT / "reports" / "figures").glob("*.png"))), 10)
        self.assertEqual(len(list((PROJECT_ROOT / "powerbi" / "screenshots").glob("*.png"))), 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
