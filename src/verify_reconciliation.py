"""Local SQLite verification & KPI reconciliation against Python outputs.

This lets you execute and reconcile every core SQL KPI without needing a running
MySQL server. The MySQL 8.4 scripts live in sql/01_schema.sql .. sql/06_supplier_analysis.sql.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Dict

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
DB_PATH = PROCESSED_DIR / "supply_chain_verify.db"

TABLES = [
    "dim_product",
    "dim_customer",
    "dim_date",
    "fact_order_items",
    "fact_delivery",
    "sim_products",
    "sim_suppliers",
    "sim_warehouses",
    "sim_inventory_daily",
    "sim_inventory_latest_snapshot",
    "sim_purchase_orders",
]


def load_sqlite_db(processed_dir: Path = PROCESSED_DIR, db_path: Path = DB_PATH) -> Path:
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    try:
        for table in TABLES:
            csv_path = processed_dir / f"{table}.csv"
            df = pd.read_csv(csv_path)
            df.to_sql(table, conn, if_exists="replace", index=False)
    finally:
        conn.close()
    return db_path


def run_reconciliation(processed_dir: Path = PROCESSED_DIR, db_path: Path = DB_PATH) -> Dict:
    load_sqlite_db(processed_dir, db_path)

    with open(processed_dir / "data_quality_summary.json", encoding="utf-8") as f:
        dq = json.load(f)
    with open(processed_dir / "simulation_summary.json", encoding="utf-8") as f:
        sim = json.load(f)

    conn = sqlite3.connect(db_path)
    try:
        sql_kpis = pd.read_sql_query(
            """
            SELECT
                (SELECT COUNT(*) FROM fact_order_items) AS order_items,
                (SELECT COUNT(DISTINCT order_item_id) FROM fact_order_items) AS distinct_order_items,
                (SELECT COUNT(DISTINCT order_id) FROM fact_order_items) AS distinct_orders,
                (SELECT ROUND(SUM(sales), 2) FROM fact_order_items) AS total_sales,
                (SELECT ROUND(SUM(profit), 2) FROM fact_order_items) AS total_profit,
                (SELECT COUNT(*) FROM fact_delivery) AS delivery_rows,
                (SELECT COUNT(DISTINCT order_id) FROM fact_delivery) AS delivery_distinct_orders,
                (SELECT COUNT(DISTINCT CASE WHEN is_late = 1 THEN order_id END) FROM fact_delivery) AS late_orders,
                (SELECT ROUND(100.0 * COUNT(DISTINCT CASE WHEN is_late = 1 THEN order_id END)
                    / NULLIF(COUNT(DISTINCT order_id), 0), 2) FROM fact_delivery) AS late_delivery_rate_pct
            """,
            conn,
        ).iloc[0].to_dict()

        # Latest inventory snapshot computed purely via SQL ROW_NUMBER() window function
        sql_inv = pd.read_sql_query(
            """
            WITH ranked AS (
                SELECT
                    product_id,
                    warehouse_id,
                    date,
                    closing_stock,
                    reorder_point,
                    unit_cost_assumption,
                    ROW_NUMBER() OVER (
                        PARTITION BY product_id, warehouse_id
                        ORDER BY date DESC
                    ) AS rn
                FROM sim_inventory_daily
            )
            SELECT
                COUNT(*) AS latest_rows,
                SUM(closing_stock) AS total_closing_stock,
                ROUND(SUM(closing_stock * unit_cost_assumption), 2) AS inventory_value_assumed,
                SUM(CASE WHEN closing_stock <= reorder_point THEN 1 ELSE 0 END) AS pw_below_rop,
                COUNT(DISTINCT CASE WHEN closing_stock <= reorder_point THEN product_id END) AS distinct_products_below_rop
            FROM ranked
            WHERE rn = 1
            """,
            conn,
        ).iloc[0].to_dict()

        sql_po = pd.read_sql_query(
            """
            SELECT
                COUNT(*) AS total_pos,
                SUM(CASE WHEN status = 'Received' THEN 1 ELSE 0 END) AS received_pos,
                SUM(CASE WHEN status = 'Received' AND is_late_receipt = 1 THEN 1 ELSE 0 END) AS late_received_pos,
                ROUND(SUM(purchase_value_assumed), 2) AS total_po_value_assumed
            FROM sim_purchase_orders
            """,
            conn,
        ).iloc[0].to_dict()

        # Verify SQLite window query results match Python summaries within floating rounding
        checks = {
            "distinct_orders": (dq["distinct_orders"], int(sql_kpis["distinct_orders"])),
            "distinct_order_items": (dq["distinct_order_items"], int(sql_kpis["distinct_order_items"])),
            "delivery_grain_unique": (int(sql_kpis["delivery_rows"]), int(sql_kpis["delivery_distinct_orders"])),
            "total_sales": (dq["total_sales"], float(sql_kpis["total_sales"])),
            "total_profit": (dq["total_profit"], float(sql_kpis["total_profit"])),
            "late_orders": (dq["late_orders"], int(sql_kpis["late_orders"])),
            "late_delivery_rate_pct": (dq["late_delivery_rate_pct"], float(sql_kpis["late_delivery_rate_pct"])),
            "sim_latest_rows": (sim["latest_snapshot_rows"], int(sql_inv["latest_rows"])),
            "sim_total_closing_stock": (sim["total_closing_stock_latest"], int(sql_inv["total_closing_stock"])),
            "sim_inventory_value_assumed": (sim["total_inventory_value_assumed_latest"], float(sql_inv["inventory_value_assumed"])),
            "sim_pw_below_rop": (sim["product_warehouse_below_rop"], int(sql_inv["pw_below_rop"])),
            "sim_distinct_products_below_rop": (sim["distinct_products_below_rop"], int(sql_inv["distinct_products_below_rop"])),
            "sim_total_pos": (sim["total_simulated_pos"], int(sql_po["total_pos"])),
            "sim_received_pos": (sim["received_simulated_pos"], int(sql_po["received_pos"])),
            "sim_late_received_pos": (sim["late_received_pos"], int(sql_po["late_received_pos"])),
            "sim_total_po_value_assumed": (sim["total_po_value_assumed"], float(sql_po["total_po_value_assumed"])),
        }

        mismatches = {}
        for k, (py_val, sql_val) in checks.items():
            if abs(float(py_val) - float(sql_val)) > 0.02:
                mismatches[k] = {"python": py_val, "sql": sql_val}

        result = {
            "all_reconciled": len(mismatches) == 0,
            "checks_run": len(checks),
            "mismatches": mismatches,
            "sql_kpis": sql_kpis,
            "sql_inventory_latest": sql_inv,
            "sql_purchase_orders": sql_po,
        }

        with open(processed_dir / "reconciliation_report.json", "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)

        assert len(mismatches) == 0, f"Reconciliation mismatches found: {mismatches}"
        return result
    finally:
        conn.close()


if __name__ == "__main__":
    res = run_reconciliation()
    print(json.dumps(res, indent=2))
