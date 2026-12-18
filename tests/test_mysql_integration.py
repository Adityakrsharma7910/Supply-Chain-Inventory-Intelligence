"""Live MySQL 8.4 integration tests (auto-skipped if MySQL is unavailable).

Run locally after starting MySQL via docker-compose.yml:
    pip install -r requirements.txt -r requirements-mysql.txt
    docker compose up -d
    python -m unittest tests/test_mysql_integration.py -v
"""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"


def _mysql_available() -> tuple[bool, str]:
    try:
        from dotenv import load_dotenv

        load_dotenv(PROJECT_ROOT / ".env")
    except ImportError:
        pass

    try:
        from sqlalchemy import create_engine, text
        import pymysql  # noqa: F401
    except ImportError:
        return False, "sqlalchemy/pymysql not installed (install requirements-mysql.txt)"

    if not os.environ.get("MYSQL_USER") or not os.environ.get("MYSQL_PASSWORD"):
        return False, "MYSQL_USER / MYSQL_PASSWORD not configured"

    from src.load_to_mysql import build_connection_url

    url, _db = build_connection_url()
    engine = create_engine(url, pool_pre_ping=True, future=True)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, "ok"
    except Exception as exc:  # pragma: no cover - environment check
        return False, f"MySQL unreachable: {exc}"
    finally:
        engine.dispose()


_READY, _SKIP_REASON = _mysql_available()


@unittest.skipUnless(_READY, f"Skipping live MySQL integration tests: {_SKIP_REASON}")
class TestMySQLIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from sqlalchemy import create_engine
        from src.load_to_mysql import build_connection_url

        cls.conn_url, cls.database = build_connection_url()
        cls.engine = create_engine(cls.conn_url, pool_pre_ping=True, future=True)

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def test_load_is_idempotent_and_preserves_constraints(self):
        from sqlalchemy import inspect, text
        from src.load_to_mysql import get_load_order, load_all_to_mysql

        # Load twice and verify row counts are identical
        first_counts = load_all_to_mysql()
        second_counts = load_all_to_mysql()
        self.assertEqual(first_counts, second_counts)

        # Verify actual DB counts match loaded counts
        with self.engine.connect() as conn:
            for tbl in get_load_order():
                actual = conn.execute(text(f"SELECT COUNT(*) FROM `{tbl}`")).scalar_one()
                self.assertEqual(actual, second_counts[tbl], f"Row-count mismatch in {tbl}")

        # Verify primary keys and foreign keys survived loading intact
        inspector = inspect(self.engine)
        self.assertEqual(inspector.get_pk_constraint("fact_order_items")["constrained_columns"], ["order_item_id"])
        self.assertEqual(inspector.get_pk_constraint("fact_delivery")["constrained_columns"], ["order_id"])
        self.assertGreaterEqual(len(inspector.get_foreign_keys("fact_order_items")), 3)
        self.assertGreaterEqual(len(inspector.get_foreign_keys("sim_purchase_orders")), 3)

    def test_mysql_kpis_reconcile_with_python_outputs(self):
        from sqlalchemy import text

        with open(PROCESSED_DIR / "data_quality_summary.json", encoding="utf-8") as f:
            dq = json.load(f)
        with open(PROCESSED_DIR / "simulation_summary.json", encoding="utf-8") as f:
            sim = json.load(f)

        with self.engine.connect() as conn:
            row = conn.execute(
                text(
                    """
                    SELECT
                        (SELECT ROUND(SUM(sales), 2) FROM fact_order_items) AS total_sales,
                        (SELECT ROUND(SUM(profit), 2) FROM fact_order_items) AS total_profit,
                        (SELECT COUNT(DISTINCT order_id) FROM fact_delivery) AS total_orders,
                        (SELECT COUNT(DISTINCT CASE WHEN is_delivered = 1 THEN order_id END) FROM fact_delivery) AS delivered_orders,
                        (SELECT COUNT(DISTINCT CASE WHEN is_canceled = 1 THEN order_id END) FROM fact_delivery) AS canceled_orders,
                        (SELECT COUNT(DISTINCT CASE WHEN is_late = 1 THEN order_id END) FROM fact_delivery) AS late_orders,
                        (SELECT ROUND(100.0 * COUNT(DISTINCT CASE WHEN is_late = 1 THEN order_id END)
                            / NULLIF(COUNT(DISTINCT CASE WHEN is_delivered = 1 THEN order_id END), 0), 2) FROM fact_delivery) AS late_delivery_rate_pct,
                        (SELECT ROUND(100.0 * COUNT(DISTINCT CASE WHEN is_canceled = 1 THEN order_id END)
                            / NULLIF(COUNT(DISTINCT order_id), 0), 2) FROM fact_delivery) AS cancellation_rate_pct,
                        (SELECT ROUND(SUM(inventory_value_assumed), 2) FROM vw_sim_inventory_latest) AS sim_inv_val,
                        (SELECT COUNT(*) FROM vw_sim_inventory_latest WHERE closing_stock <= reorder_point) AS sim_below_rop
                    """
                )
            ).mappings().one()

        self.assertAlmostEqual(float(row["total_sales"]), dq["total_sales"], places=2)
        self.assertAlmostEqual(float(row["total_profit"]), dq["total_profit"], places=2)
        self.assertEqual(int(row["total_orders"]), dq["distinct_orders"])
        self.assertEqual(int(row["delivered_orders"]), dq["delivered_orders"])
        self.assertEqual(int(row["canceled_orders"]), dq["canceled_orders"])
        self.assertEqual(int(row["late_orders"]), dq["late_orders"])
        self.assertAlmostEqual(float(row["late_delivery_rate_pct"]), dq["late_delivery_rate_pct"], places=2)
        self.assertAlmostEqual(float(row["cancellation_rate_pct"]), dq["cancellation_rate_pct"], places=2)
        self.assertAlmostEqual(float(row["sim_inv_val"]), sim["total_inventory_value_assumed_latest"], places=2)
        self.assertEqual(int(row["sim_below_rop"]), sim["product_warehouse_below_rop"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
