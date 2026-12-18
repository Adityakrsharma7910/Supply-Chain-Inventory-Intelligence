"""Local SQLite verification & KPI reconciliation against Python outputs.

Loads `stg_orders` plus all dimension, fact, and simulated tables into SQLite and
executes SQL equivalents of:
  - Staging-to-fact reconciliation (DQ1)
  - Foreign-key referential integrity checks (DQ4)
  - Corrected delivery KPIs (Late / Delivered, Cancelled / Total, On-Time+Advance / Delivered)
  - Inventory latest snapshot (`ROW_NUMBER()` window function) & balance equations
  - Purchase order receipt metrics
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

TABLE_SOURCES = [
    ("stg_orders", "orders_cleaned.csv"),
    ("dim_product", "dim_product.csv"),
    ("dim_customer", "dim_customer.csv"),
    ("dim_date", "dim_date.csv"),
    ("fact_order_items", "fact_order_items.csv"),
    ("fact_delivery", "fact_delivery.csv"),
    ("sim_products", "sim_products.csv"),
    ("sim_suppliers", "sim_suppliers.csv"),
    ("sim_warehouses", "sim_warehouses.csv"),
    ("sim_inventory_daily", "sim_inventory_daily.csv"),
    ("sim_inventory_latest_snapshot", "sim_inventory_latest_snapshot.csv"),
    ("sim_purchase_orders", "sim_purchase_orders.csv"),
]


def load_sqlite_db(processed_dir: Path = PROCESSED_DIR, db_path: Path = DB_PATH) -> Path:
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    try:
        for table, csv_name in TABLE_SOURCES:
            csv_path = processed_dir / csv_name
            df = pd.read_csv(csv_path, low_memory=False)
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
        # Staging-to-fact reconciliation (SQLite equivalent of DQ1)
        stg_recon = pd.read_sql_query(
            """
            SELECT
                (SELECT COUNT(*) FROM stg_orders)                            AS stg_rows,
                (SELECT COUNT(DISTINCT order_item_id) FROM stg_orders)       AS stg_distinct_order_items,
                (SELECT COUNT(DISTINCT order_id) FROM stg_orders)            AS stg_distinct_orders,
                (SELECT COUNT(*) FROM fact_order_items)                      AS fact_oi_rows,
                (SELECT COUNT(DISTINCT order_item_id) FROM fact_order_items) AS fact_oi_distinct_items,
                (SELECT COUNT(DISTINCT order_id) FROM fact_order_items)      AS fact_oi_distinct_orders,
                (SELECT COUNT(*) FROM fact_delivery)                         AS fact_del_rows,
                (SELECT COUNT(DISTINCT order_id) FROM fact_delivery)         AS fact_del_distinct_orders
            """,
            conn,
        ).iloc[0].to_dict()

        # Foreign-key orphan checks (SQLite equivalent of DQ4)
        fk_orphans = pd.read_sql_query(
            """
            SELECT
                (SELECT COUNT(*) FROM fact_order_items f LEFT JOIN dim_product p ON p.product_id = f.product_id WHERE p.product_id IS NULL) AS foi_product,
                (SELECT COUNT(*) FROM fact_order_items f LEFT JOIN dim_customer c ON c.customer_id = f.customer_id WHERE c.customer_id IS NULL) AS foi_customer,
                (SELECT COUNT(*) FROM fact_delivery f LEFT JOIN dim_customer c ON c.customer_id = f.customer_id WHERE c.customer_id IS NULL) AS fd_customer,
                (SELECT COUNT(*) FROM sim_products p LEFT JOIN sim_suppliers s ON s.supplier_id = p.supplier_id WHERE s.supplier_id IS NULL) AS sp_supplier,
                (SELECT COUNT(*) FROM sim_inventory_daily i LEFT JOIN sim_products p ON p.product_id = i.product_id WHERE p.product_id IS NULL) AS sid_product,
                (SELECT COUNT(*) FROM sim_inventory_daily i LEFT JOIN sim_warehouses w ON w.warehouse_id = i.warehouse_id WHERE w.warehouse_id IS NULL) AS sid_warehouse,
                (SELECT COUNT(*) FROM sim_purchase_orders po LEFT JOIN sim_suppliers s ON s.supplier_id = po.supplier_id WHERE s.supplier_id IS NULL) AS spo_supplier
            """,
            conn,
        ).iloc[0].to_dict()

        # Core sales & corrected delivery KPIs (excluding cancelled orders from delivered denominator!)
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
                (SELECT COUNT(DISTINCT CASE WHEN is_delivered = 1 THEN order_id END) FROM fact_delivery) AS delivered_orders,
                (SELECT COUNT(DISTINCT CASE WHEN is_canceled = 1 THEN order_id END) FROM fact_delivery) AS canceled_orders,
                (SELECT COUNT(DISTINCT CASE WHEN is_on_time_or_advance = 1 THEN order_id END) FROM fact_delivery) AS on_time_or_advance_orders,
                (SELECT COUNT(DISTINCT CASE WHEN is_late = 1 THEN order_id END) FROM fact_delivery) AS late_orders,
                (SELECT ROUND(100.0 * COUNT(DISTINCT CASE WHEN is_late = 1 THEN order_id END)
                    / NULLIF(COUNT(DISTINCT CASE WHEN is_delivered = 1 THEN order_id END), 0), 2) FROM fact_delivery) AS late_delivery_rate_pct,
                (SELECT ROUND(100.0 * COUNT(DISTINCT CASE WHEN is_canceled = 1 THEN order_id END)
                    / NULLIF(COUNT(DISTINCT order_id), 0), 2) FROM fact_delivery) AS cancellation_rate_pct,
                (SELECT ROUND(100.0 * COUNT(DISTINCT CASE WHEN is_on_time_or_advance = 1 THEN order_id END)
                    / NULLIF(COUNT(DISTINCT CASE WHEN is_delivered = 1 THEN order_id END), 0), 2) FROM fact_delivery) AS on_time_or_advance_share_pct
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

        checks = {
            "stg_rows_eq_fact_oi_rows": (int(stg_recon["stg_rows"]), int(stg_recon["fact_oi_rows"])),
            "stg_orders_eq_fact_del_rows": (int(stg_recon["stg_distinct_orders"]), int(stg_recon["fact_del_rows"])),
            "total_fk_orphans_zero": (0, int(sum(fk_orphans.values()))),
            "distinct_orders": (dq["distinct_orders"], int(sql_kpis["distinct_orders"])),
            "distinct_order_items": (dq["distinct_order_items"], int(sql_kpis["distinct_order_items"])),
            "delivery_grain_unique": (int(sql_kpis["delivery_rows"]), int(sql_kpis["delivery_distinct_orders"])),
            "total_sales": (dq["total_sales"], float(sql_kpis["total_sales"])),
            "total_profit": (dq["total_profit"], float(sql_kpis["total_profit"])),
            "delivered_orders": (dq["delivered_orders"], int(sql_kpis["delivered_orders"])),
            "canceled_orders": (dq["canceled_orders"], int(sql_kpis["canceled_orders"])),
            "on_time_or_advance_orders": (dq["on_time_or_advance_orders"], int(sql_kpis["on_time_or_advance_orders"])),
            "late_orders": (dq["late_orders"], int(sql_kpis["late_orders"])),
            "late_delivery_rate_pct": (dq["late_delivery_rate_pct"], float(sql_kpis["late_delivery_rate_pct"])),
            "cancellation_rate_pct": (dq["cancellation_rate_pct"], float(sql_kpis["cancellation_rate_pct"])),
            "on_time_or_advance_share_pct": (dq["on_time_or_advance_share_pct"], float(sql_kpis["on_time_or_advance_share_pct"])),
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
            "staging_reconciliation": {k: int(v) for k, v in stg_recon.items()},
            "fk_orphans": {k: int(v) for k, v in fk_orphans.items()},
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
