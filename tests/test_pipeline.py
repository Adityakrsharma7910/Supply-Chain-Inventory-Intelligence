"""Automated unit, data-integrity, loader-safety, and KPI reconciliation tests."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.clean_data import (
    aggregate_fact_delivery,
    build_delivery_conflict_report,
    calculate_delivery_kpis,
)
from src.load_to_mysql import (
    LOAD_PLAN,
    TableLoadSpec,
    build_upsert_sql,
    dataframe_to_records,
    get_load_order,
    prepare_dataframe_for_sql,
)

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
            "delivery_status_conflicts.csv",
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
        self.assertEqual(sum(rec["fk_orphans"].values()), 0)
        self.assertEqual(
            rec["staging_reconciliation"]["stg_rows"],
            rec["staging_reconciliation"]["fact_oi_rows"],
        )
        self.assertEqual(
            rec["staging_reconciliation"]["stg_distinct_orders"],
            rec["staging_reconciliation"]["fact_del_rows"],
        )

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


class TestDeliveryKPIs(unittest.TestCase):
    def test_cancelled_orders_excluded_from_late_rate_denominator(self):
        sample = pd.DataFrame(
            {
                "order_id": [1, 2, 3, 4, 5],
                "delivery_status": [
                    "Late delivery",
                    "Late delivery",
                    "Shipping on time",
                    "Advance shipping",
                    "Shipping canceled",
                ],
            }
        )
        kpis = calculate_delivery_kpis(sample)
        self.assertEqual(kpis["total_orders"], 5)
        self.assertEqual(kpis["delivered_orders"], 4)
        self.assertEqual(kpis["canceled_orders"], 1)
        self.assertEqual(kpis["late_orders"], 2)
        self.assertEqual(kpis["on_time_orders"], 1)
        self.assertEqual(kpis["advance_orders"], 1)
        self.assertEqual(kpis["on_time_or_advance_orders"], 2)
        # 2 late / 4 delivered = 50.0% (NOT 2/5 = 40.0%!)
        self.assertEqual(kpis["late_delivery_rate_pct"], 50.0)
        # 1 canceled / 5 total = 20.0%
        self.assertEqual(kpis["cancellation_rate_pct"], 20.0)
        # 2 on-time-or-advance / 4 delivered = 50.0%
        self.assertEqual(kpis["on_time_or_advance_share_pct"], 50.0)

    def test_division_by_zero_safe_when_empty_or_all_canceled(self):
        empty = pd.DataFrame({"order_id": [], "delivery_status": []})
        self.assertEqual(calculate_delivery_kpis(empty)["late_delivery_rate_pct"], 0.0)
        self.assertEqual(calculate_delivery_kpis(empty)["cancellation_rate_pct"], 0.0)

        all_canceled = pd.DataFrame(
            {
                "order_id": [10, 11],
                "delivery_status": ["Shipping canceled", "Shipping canceled"],
            }
        )
        kpis = calculate_delivery_kpis(all_canceled)
        self.assertEqual(kpis["delivered_orders"], 0)
        self.assertEqual(kpis["late_delivery_rate_pct"], 0.0)
        self.assertEqual(kpis["on_time_or_advance_share_pct"], 0.0)
        self.assertEqual(kpis["cancellation_rate_pct"], 100.0)

    def test_processed_fact_delivery_flags_are_mutually_consistent(self):
        fd = pd.read_csv(PROCESSED_DIR / "fact_delivery.csv")
        self.assertTrue((fd["is_delivered"] + fd["is_canceled"] == 1).all())
        self.assertTrue((fd["is_late"] + fd["is_on_time_or_advance"] == fd["is_delivered"]).all())
        kpis = calculate_delivery_kpis(fd)
        with open(PROCESSED_DIR / "data_quality_summary.json", encoding="utf-8") as f:
            dq = json.load(f)
        self.assertEqual(kpis["late_delivery_rate_pct"], dq["late_delivery_rate_pct"])
        self.assertEqual(kpis["cancellation_rate_pct"], dq["cancellation_rate_pct"])
        self.assertEqual(kpis["on_time_or_advance_share_pct"], dq["on_time_or_advance_share_pct"])

    def test_conflicting_order_delivery_statuses_resolved_deterministically(self):
        # Test order-item conflicts in varying row orders:
        #   Order 101: On-Time + Late          -> Late delivery
        #   Order 102: Advance + On-Time       -> Shipping on time
        #   Order 103: Canceled + Advance      -> Advance shipping
        #   Order 104: Canceled + Canceled     -> Shipping canceled
        df = pd.DataFrame(
            {
                "order_id": [101, 101, 102, 102, 103, 103, 104, 104],
                "order_date_only": pd.to_datetime(["2025-01-01"] * 8),
                "delivery_status": [
                    "Shipping on time",
                    "Late delivery",
                    "Advance shipping",
                    "Shipping on time",
                    "Shipping canceled",
                    "Advance shipping",
                    "Shipping canceled",
                    "Shipping canceled",
                ],
                "days_for_shipping_real": [2, 5, 1, 3, 0, 1, 0, 0],
                "days_for_shipment_scheduled": [2, 2, 2, 2, 2, 2, 2, 2],
                "shipping_delay_days": [0, 3, -1, 1, -2, -1, -2, -2],
            }
        )
        fd, conflicts = aggregate_fact_delivery(df)
        self.assertEqual(conflicts, 3)  # orders 101, 102, 103 conflicted
        status_map = dict(zip(fd["order_id"], fd["delivery_status"]))
        self.assertEqual(status_map[101], "Late delivery")
        self.assertEqual(status_map[102], "Shipping on time")
        self.assertEqual(status_map[103], "Advance shipping")
        self.assertEqual(status_map[104], "Shipping canceled")

        # Verify flag consistency across every resolved order row
        self.assertTrue((fd["is_delivered"] + fd["is_canceled"] == 1).all())
        self.assertTrue((fd["is_late"] + fd["is_on_time_or_advance"] == fd["is_delivered"]).all())
        self.assertTrue(((fd["delivery_status"] == "Late delivery").astype(int) == fd["is_late"]).all())

        # Reversing input row order produces the exact same resolved statuses
        fd_rev, conflicts_rev = aggregate_fact_delivery(df.iloc[::-1].reset_index(drop=True))
        self.assertEqual(conflicts_rev, 3)
        self.assertEqual(dict(zip(fd_rev["order_id"], fd_rev["delivery_status"])), status_map)

        # Verify conflict report lists exactly the 3 mixed-status orders
        report = build_delivery_conflict_report(df)
        self.assertEqual(list(report["order_id"]), [101, 102, 103])
        self.assertEqual(
            dict(zip(report["order_id"], report["resolved_delivery_status"])),
            {101: "Late delivery", 102: "Shipping on time", 103: "Advance shipping"},
        )

        # Verify calculate_delivery_kpis matches resolved order-level statuses exactly
        kpis = calculate_delivery_kpis(fd)
        self.assertEqual(kpis["total_orders"], 4)
        self.assertEqual(kpis["delivered_orders"], 3)
        self.assertEqual(kpis["canceled_orders"], 1)
        self.assertEqual(kpis["late_orders"], 1)
        self.assertEqual(kpis["on_time_orders"], 1)
        self.assertEqual(kpis["advance_orders"], 1)
        self.assertEqual(kpis["late_delivery_rate_pct"], 33.33)
        self.assertEqual(kpis["on_time_or_advance_share_pct"], 66.67)
        self.assertEqual(kpis["cancellation_rate_pct"], 25.0)

    def test_real_dataco_latin1_fixture_cleaning(self):
        """Mimic real Kaggle DataCo CSV: latin-1 bytes, odd columns, mixed dates, non-ASCII."""
        import tempfile
        from src.clean_data import clean_dataset

        fixture_path = PROJECT_ROOT / "tests" / "fixtures" / "dataco_latin1_fixture.csv"
        self.assertTrue(fixture_path.exists())

        with tempfile.TemporaryDirectory() as tmpdir:
            summary = clean_dataset(input_path=fixture_path, output_dir=Path(tmpdir))
            self.assertEqual(summary["encoding_used"], "latin1")
            self.assertFalse(summary["is_demo_data"])
            self.assertEqual(summary["rows_before_cleaning"], 3)
            self.assertEqual(summary["rows_after_cleaning"], 3)
            # Both US (1/31/2018 22:56) and ISO (2018-02-02 09:15:00) parsed cleanly!
            self.assertEqual(summary["invalid_dates_coerced_to_nat"]["order_date"], 0)
            self.assertEqual(summary["invalid_dates_coerced_to_nat"]["shipping_date"], 1)  # BAD_DATE
            # Category casing/whitespace normalised ("Camping & Hiking  " + "camping & hiking")
            self.assertEqual(summary["category_unique_after_std"], 2)
            # Late rate excludes the 1 Shipping canceled order: 1 late / 2 delivered = 50.0%
            self.assertEqual(summary["distinct_orders"], 3)
            self.assertEqual(summary["delivered_orders"], 2)
            self.assertEqual(summary["canceled_orders"], 1)
            self.assertEqual(summary["late_delivery_rate_pct"], 50.0)
            self.assertEqual(summary["cancellation_rate_pct"], 33.33)
            self.assertEqual(summary["on_time_or_advance_share_pct"], 50.0)
            # Non-ASCII text preserved cleanly
            cleaned = pd.read_csv(Path(tmpdir) / "orders_cleaned.csv")
            self.assertIn("São Paulo", cleaned["customer_city"].tolist())
            self.assertIn("España", cleaned["customer_country"].tolist())
            self.assertIn("Café Insulated Mug", cleaned["product_name"].tolist())

    def test_powerbi_build_guide_measures_match_dax_library(self):
        import re

        dax_text = (PROJECT_ROOT / "powerbi" / "dax_measures.dax").read_text(encoding="utf-8")
        guide_text = (PROJECT_ROOT / "powerbi" / "POWER_BI_BUILD_GUIDE.md").read_text(encoding="utf-8")

        defined_measures = set()
        for line in dax_text.splitlines():
            m = re.match(r"^((?:\[SIM\]\s+)?[A-Za-z][A-Za-z0-9\s\-()/]+?)\s*=$", line.strip())
            if m and not m.group(1).startswith("VAR "):
                defined_measures.add(m.group(1).strip())

        # Extract every backticked `[Measure Name]` (including `[SIM] ...`) in the build guide
        # Exclude column references like DimDate[year_month]
        referenced_measures = {
            m.strip()
            for m in re.findall(r"(?<![A-Za-z0-9_])`(\[(?:SIM\]\s+)?[^`\]]+(?:\][^`]+)?)`", guide_text)
        }
        # Strip surrounding brackets from non-[SIM] measure names to match DAX definitions
        normalized_refs = set()
        for ref in referenced_measures:
            if ref.startswith("[SIM] "):
                normalized_refs.add(ref)
            else:
                normalized_refs.add(ref.strip("[]"))

        missing = sorted(normalized_refs - defined_measures)
        self.assertEqual(missing, [], f"Build guide references missing DAX measure(s): {missing}")


class TestMySQLLoaderSafety(unittest.TestCase):
    def test_loader_source_does_not_use_destructive_replace(self):
        import ast

        source = (PROJECT_ROOT / "src" / "load_to_mysql.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword) and node.arg == "if_exists":
                val = node.value.value if isinstance(node.value, ast.Constant) else None
                self.assertNotEqual(val, "replace", "Destructive if_exists='replace' found in code!")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                self.assertNotEqual(node.func.attr, "to_sql", "pandas to_sql() should not be used in loader!")

    def test_load_order_respects_foreign_key_dependencies(self):
        order = get_load_order()
        self.assertEqual(order[0], "stg_orders")
        # Dimensions before facts
        for dim in ("dim_product", "dim_customer", "dim_date"):
            self.assertLess(order.index(dim), order.index("fact_order_items"))
        self.assertLess(order.index("dim_customer"), order.index("fact_delivery"))
        self.assertLess(order.index("dim_date"), order.index("fact_delivery"))
        # Simulated dims before simulated facts
        self.assertLess(order.index("sim_suppliers"), order.index("sim_products"))
        self.assertLess(order.index("sim_products"), order.index("sim_inventory_daily"))
        self.assertLess(order.index("sim_warehouses"), order.index("sim_inventory_daily"))
        self.assertLess(order.index("sim_products"), order.index("sim_inventory_latest_snapshot"))
        self.assertLess(order.index("sim_suppliers"), order.index("sim_purchase_orders"))
        self.assertLess(order.index("sim_products"), order.index("sim_purchase_orders"))
        self.assertLess(order.index("sim_warehouses"), order.index("sim_purchase_orders"))
        self.assertIn("sim_inventory_latest_snapshot", order)

    def test_upsert_sql_uses_mysql84_row_alias_syntax(self):
        sql = build_upsert_sql(
            "dim_product",
            ["product_id", "product_name", "category_name"],
            ["product_id"],
        )
        self.assertIn("INSERT INTO `dim_product`", sql)
        self.assertIn("AS new_row", sql)
        self.assertIn("ON DUPLICATE KEY UPDATE", sql)
        self.assertNotIn("`product_id` = new_row.`product_id`", sql)
        self.assertIn("`product_name` = new_row.`product_name`", sql)

    def test_prepare_dataframe_deduplicates_pks_and_converts_nans(self):
        spec = TableLoadSpec(
            table_name="sim_products",
            csv_filename="sim_products.csv",
            primary_keys=("product_id",),
        )
        df = pd.DataFrame(
            {
                "product_id": [1, 1, None, 2],
                "product_name": ["Old", "New", "Bad", "Good"],
                "unit_cost_assumption": [10.0, 12.0, 5.0, np.nan],
                "extra_col": ["x", "y", "z", "w"],
            }
        )
        aligned = prepare_dataframe_for_sql(
            df,
            spec,
            target_columns=["product_id", "product_name", "unit_cost_assumption"],
        )
        self.assertEqual(len(aligned), 2)
        self.assertEqual(list(aligned.columns), ["product_id", "product_name", "unit_cost_assumption"])
        self.assertEqual(aligned.loc[aligned["product_id"] == 1, "product_name"].iloc[0], "New")

        records = dataframe_to_records(aligned)
        cost_for_2 = [r["unit_cost_assumption"] for r in records if r["product_id"] == 2][0]
        self.assertIsNone(cost_for_2)

    def test_mysql_schema_contains_all_loader_tables(self):
        schema_sql = (PROJECT_ROOT / "sql" / "01_schema.sql").read_text(encoding="utf-8")
        for spec in LOAD_PLAN:
            self.assertIn(f"CREATE TABLE IF NOT EXISTS {spec.table_name}", schema_sql)

    def test_validate_required_tables_raises_on_missing_schema_tables(self):
        from unittest.mock import MagicMock, patch
        import types
        from src.load_to_mysql import validate_required_tables

        fake_inspector = MagicMock()
        fake_inspector.has_table.side_effect = lambda name: name != "sim_purchase_orders"
        fake_sa = types.ModuleType("sqlalchemy")
        fake_sa.inspect = lambda _engine: fake_inspector

        with patch.dict(sys.modules, {"sqlalchemy": fake_sa}):
            with self.assertRaises(RuntimeError) as ctx:
                validate_required_tables(MagicMock())
            self.assertIn("sim_purchase_orders", str(ctx.exception))

    def test_reorder_point_and_dax_dq_completeness(self):
        latest = pd.read_csv(PROCESSED_DIR / "sim_inventory_latest_snapshot.csv")
        self.assertTrue((latest["reorder_point"] >= 1).all())
        with open(PROCESSED_DIR / "simulation_summary.json", encoding="utf-8") as f:
            sim = json.load(f)
        self.assertEqual(
            int((latest["closing_stock"] <= latest["reorder_point"]).sum()),
            sim["product_warehouse_below_rop"],
        )

        dax_text = (PROJECT_ROOT / "powerbi" / "dax_measures.dax").read_text(encoding="utf-8")
        for measure in (
            "Delivered Orders =",
            "Late Orders =",
            "On-Time Orders =",
            "Advance Orders =",
            "Cancelled Orders =",
            "Late Delivery Rate =",
            "Cancellation Rate =",
            "On-Time or Advance Share =",
        ):
            self.assertIn(measure, dax_text)

        dq_sql = (PROJECT_ROOT / "sql" / "02_data_quality.sql").read_text(encoding="utf-8")
        for token in (
            "status_stg_vs_fact_order_items",
            "status_stg_vs_fact_delivery",
            "fact_order_items_invalid_ids",
            "sim_purchase_orders -> sim_products",
            "non_positive_qty",
            "received_missing_date",
        ):
            self.assertIn(token, dq_sql)

        nb03 = (PROJECT_ROOT / "notebooks" / "03_sales_delivery_eda.ipynb").read_text(encoding="utf-8")
        self.assertIn("delivered_orders", nb03)
        self.assertNotIn("d['late_orders'] / d['total_orders']", nb03)

    def test_sql_schema_columns_match_exported_csv_columns(self):
        """Catch any schema-vs-CSV column mismatch (unknown-column errors in MySQL)."""
        import re

        schema_sql = (PROJECT_ROOT / "sql" / "01_schema.sql").read_text(encoding="utf-8")
        table_blocks = re.findall(
            r"CREATE TABLE IF NOT EXISTS\s+(\w+)\s*\((.*?)\n\);",
            schema_sql,
            flags=re.S,
        )
        schema_cols = {}
        skip_prefixes = ("PRIMARY", "CONSTRAINT", "INDEX", "UNIQUE", "FOREIGN", "KEY")
        for tbl, body in table_blocks:
            cols = set()
            for line in body.splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("--") or stripped.upper().startswith(skip_prefixes):
                    continue
                col_name = stripped.split()[0].strip("`")
                cols.add(col_name)
            schema_cols[tbl] = cols

        for spec in LOAD_PLAN:
            self.assertIn(spec.table_name, schema_cols)
            csv_cols = set(pd.read_csv(PROCESSED_DIR / spec.csv_filename, nrows=1).columns)
            # Every declared PK must exist in its exported CSV
            for pk in spec.primary_keys:
                self.assertIn(pk, csv_cols, f"{spec.csv_filename} missing PK '{pk}'")
                self.assertIn(pk, schema_cols[spec.table_name], f"{spec.table_name} missing PK '{pk}'")
            # Every non-staging CSV column must exist in sql/01_schema.sql
            if not spec.is_staging:
                extra = csv_cols - schema_cols[spec.table_name]
                self.assertEqual(extra, set(), f"Unmapped CSV cols for {spec.table_name}: {extra}")
                missing = schema_cols[spec.table_name] - csv_cols
                self.assertEqual(missing, set(), f"Schema cols missing from {spec.csv_filename}: {missing}")

        # Verify delivery flag columns referenced by SQL scripts exist in fact_delivery schema & CSV
        for flag in ("is_late", "is_delivered", "is_on_time_or_advance", "is_canceled"):
            self.assertIn(flag, schema_cols["fact_delivery"])
            self.assertIn(flag, schema_cols["stg_orders"])

    def test_mysql_loader_disposes_engine_on_failure(self):
        """Verify engine.dispose() always runs even when DB connection fails."""
        from unittest.mock import MagicMock, patch
        import types
        from src.load_to_mysql import load_all_to_mysql

        class FakeSQLAlchemyError(Exception):
            pass

        fake_engine = MagicMock()
        fake_engine.connect.side_effect = FakeSQLAlchemyError("simulated connection failure")

        fake_sa = types.ModuleType("sqlalchemy")
        fake_sa.create_engine = lambda *a, **kw: fake_engine
        fake_sa.text = lambda s: s

        fake_exc = types.ModuleType("sqlalchemy.exc")
        fake_exc.SQLAlchemyError = FakeSQLAlchemyError

        env = {"MYSQL_USER": "test_user", "MYSQL_PASSWORD": "test_password"}
        with patch.dict("os.environ", env, clear=False):
            with patch.dict(sys.modules, {"sqlalchemy": fake_sa, "sqlalchemy.exc": fake_exc}):
                with self.assertRaises(FakeSQLAlchemyError):
                    load_all_to_mysql()

        fake_engine.dispose.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
