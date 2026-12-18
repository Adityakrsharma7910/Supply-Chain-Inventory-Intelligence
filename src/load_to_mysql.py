"""Optional MySQL 8.4 loader using environment variables (NO hardcoded passwords).

Prerequisites:
    pip install sqlalchemy pymysql python-dotenv
    Copy .env.example to .env and configure your local MySQL credentials.
    Run sql/01_schema.sql first (or let pandas populate stg_orders & core tables).
"""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote_plus

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

TABLE_FILES = [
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


def load_all_to_mysql(processed_dir: Path = PROCESSED_DIR) -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv(PROJECT_ROOT / ".env")
    except ImportError:
        pass

    from sqlalchemy import create_engine

    host = os.environ.get("MYSQL_HOST", "127.0.0.1")
    port = os.environ.get("MYSQL_PORT", "3306")
    user = os.environ["MYSQL_USER"]
    password = quote_plus(os.environ["MYSQL_PASSWORD"])
    database = os.environ.get("MYSQL_DATABASE", "supply_chain_intelligence")

    conn_url = f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}?charset=utf8mb4"
    engine = create_engine(conn_url, pool_pre_ping=True)

    for table_name, filename in TABLE_FILES:
        path = processed_dir / filename
        if not path.exists():
            print(f"[SKIP] {filename} not found.")
            continue
        df = pd.read_csv(path)
        df.to_sql(table_name, con=engine, if_exists="replace", index=False, chunksize=1000)
        print(f"[OK] Loaded {len(df):,} rows into {database}.{table_name}")


if __name__ == "__main__":
    load_all_to_mysql()
