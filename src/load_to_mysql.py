"""Safe, schema-preserving, idempotent MySQL 8.4 loader.

Unlike pandas `to_sql(if_exists="replace")`, this loader NEVER drops or recreates
tables. You must run `sql/01_schema.sql` first so all PRIMARY KEYs, FOREIGN KEYs,
indexes, column types, and constraints are preserved.

Features:
  - Loads tables in strict FK dependency order (staging -> dims -> facts -> sim_*).
  - Populates `stg_orders` cleanly from `orders_cleaned.csv` inside a transaction.
  - Uses idempotent `INSERT ... ON DUPLICATE KEY UPDATE` (upsert) for every table
    with a primary key so reruns do NOT create duplicate rows or break constraints.
  - Deduplicates source DataFrames on declared primary keys before loading.
  - Converts pandas NaN / NaT values safely to SQL NULL (`None`).
  - Wraps each table load in a transaction with rollback on failure and always
    disposes the SQLAlchemy engine cleanly.
  - Never hardcodes database passwords (reads `.env` / environment variables).

Prerequisites:
    pip install -r requirements-mysql.txt
    Copy .env.example to .env and configure MYSQL_* credentials.
    Execute sql/01_schema.sql in MySQL 8.4 first.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
from urllib.parse import quote_plus

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"


@dataclass(frozen=True)
class TableLoadSpec:
    table_name: str
    csv_filename: str
    primary_keys: Tuple[str, ...]
    date_columns: Tuple[str, ...] = ()
    column_rename: Tuple[Tuple[str, str], ...] = ()
    is_staging: bool = False


# Strict FK dependency order:
#   1. Staging: stg_orders (refreshed cleanly inside transaction)
#   2. Core dims: dim_product, dim_customer, dim_date
#   3. Historical facts: fact_order_items, fact_delivery
#   4. Simulated dims: sim_suppliers, sim_warehouses, sim_products (FK -> sim_suppliers)
#   5. Simulated facts: sim_inventory_daily, sim_inventory_latest_snapshot, sim_purchase_orders
LOAD_PLAN: Tuple[TableLoadSpec, ...] = (
    TableLoadSpec(
        table_name="stg_orders",
        csv_filename="orders_cleaned.csv",
        primary_keys=("order_item_id",),
        date_columns=("order_date", "shipping_date", "order_date_only", "order_month_start"),
        is_staging=True,
    ),
    TableLoadSpec(
        table_name="dim_product",
        csv_filename="dim_product.csv",
        primary_keys=("product_id",),
    ),
    TableLoadSpec(
        table_name="dim_customer",
        csv_filename="dim_customer.csv",
        primary_keys=("customer_id",),
    ),
    TableLoadSpec(
        table_name="dim_date",
        csv_filename="dim_date.csv",
        primary_keys=("date",),
        date_columns=("date", "month_start"),
    ),
    TableLoadSpec(
        table_name="fact_order_items",
        csv_filename="fact_order_items.csv",
        primary_keys=("order_item_id",),
        date_columns=("order_date", "order_date_only"),
    ),
    TableLoadSpec(
        table_name="fact_delivery",
        csv_filename="fact_delivery.csv",
        primary_keys=("order_id",),
        date_columns=("order_date", "shipping_date"),
    ),
    TableLoadSpec(
        table_name="sim_suppliers",
        csv_filename="sim_suppliers.csv",
        primary_keys=("supplier_id",),
    ),
    TableLoadSpec(
        table_name="sim_warehouses",
        csv_filename="sim_warehouses.csv",
        primary_keys=("warehouse_id",),
    ),
    TableLoadSpec(
        table_name="sim_products",
        csv_filename="sim_products.csv",
        primary_keys=("product_id",),
    ),
    TableLoadSpec(
        table_name="sim_inventory_daily",
        csv_filename="sim_inventory_daily.csv",
        primary_keys=("date", "product_id", "warehouse_id"),
        date_columns=("date",),
    ),
    TableLoadSpec(
        table_name="sim_inventory_latest_snapshot",
        csv_filename="sim_inventory_latest_snapshot.csv",
        primary_keys=("product_id", "warehouse_id"),
        date_columns=("date",),
    ),
    TableLoadSpec(
        table_name="sim_purchase_orders",
        csv_filename="sim_purchase_orders.csv",
        primary_keys=("po_id",),
        date_columns=("order_date", "expected_receipt_date", "received_date"),
    ),
)

# Backwards-compatible mapping summary for tests/inspection
TABLE_FILES: List[Tuple[str, str]] = [(s.table_name, s.csv_filename) for s in LOAD_PLAN]


def get_load_order() -> List[str]:
    """Return the ordered list of target MySQL table names."""
    return [spec.table_name for spec in LOAD_PLAN]


def build_upsert_sql(
    table_name: str,
    columns: Sequence[str],
    primary_keys: Sequence[str],
) -> str:
    """Build a parameterized MySQL 8.4 `INSERT ... ON DUPLICATE KEY UPDATE` statement.

    Uses the MySQL 8.0.20+/8.4 row-alias syntax (`AS new_row`) instead of deprecated
    `VALUES(col)` syntax so reruns stay clean and warning-free.
    """
    if not columns:
        raise ValueError(f"Cannot build upsert SQL for '{table_name}' with no columns.")
    col_list = ", ".join(f"`{c}`" for c in columns)
    val_list = ", ".join(f":{c}" for c in columns)
    pk_set = set(primary_keys)
    update_cols = [c for c in columns if c not in pk_set]

    if update_cols:
        assignments = ", ".join(f"`{c}` = new_row.`{c}`" for c in update_cols)
        return (
            f"INSERT INTO `{table_name}` ({col_list}) "
            f"VALUES ({val_list}) AS new_row "
            f"ON DUPLICATE KEY UPDATE {assignments}"
        )
    return f"INSERT IGNORE INTO `{table_name}` ({col_list}) VALUES ({val_list})"


def prepare_dataframe_for_sql(
    df: pd.DataFrame,
    spec: TableLoadSpec,
    target_columns: Optional[Sequence[str]] = None,
) -> pd.DataFrame:
    """Align columns, parse dates, deduplicate on PKs, and drop extra unmapped columns."""
    clean = df.copy()
    if spec.column_rename:
        clean = clean.rename(columns=dict(spec.column_rename))

    for col in spec.date_columns:
        if col in clean.columns:
            parsed = pd.to_datetime(clean[col], errors="coerce")
            # Keep full timestamp for DATETIME columns, YYYY-MM-DD for DATE columns
            if col in ("order_date", "shipping_date") and spec.table_name in (
                "stg_orders",
                "fact_order_items",
                "fact_delivery",
            ):
                if spec.table_name == "fact_delivery" and col == "order_date":
                    clean[col] = parsed.dt.strftime("%Y-%m-%d")
                else:
                    clean[col] = parsed.dt.strftime("%Y-%m-%d %H:%M:%S")
            else:
                clean[col] = parsed.dt.strftime("%Y-%m-%d")

    if target_columns is not None:
        keep_cols = [c for c in target_columns if c in clean.columns]
        missing_required = [pk for pk in spec.primary_keys if pk not in keep_cols]
        if missing_required:
            raise ValueError(
                f"CSV '{spec.csv_filename}' is missing primary key column(s) "
                f"{missing_required} required for table '{spec.table_name}'."
            )
        clean = clean[keep_cols]

    # Deduplicate on primary keys for idempotent loading (keep latest record)
    if all(pk in clean.columns for pk in spec.primary_keys):
        before = len(clean)
        clean = clean.dropna(subset=list(spec.primary_keys))
        clean = clean.drop_duplicates(subset=list(spec.primary_keys), keep="last").reset_index(drop=True)
        removed = before - len(clean)
        if removed > 0:
            logger.warning(
                "Table '%s': skipped %d duplicate/null-PK row(s) before load.",
                spec.table_name,
                removed,
            )

    return clean


def dataframe_to_records(df: pd.DataFrame) -> List[Dict[str, object]]:
    """Convert a DataFrame to parameter dicts with SQL-safe Python `None` for missing values."""
    records: List[Dict[str, object]] = []
    for row in df.to_dict(orient="records"):
        clean_row: Dict[str, object] = {}
        for k, v in row.items():
            if v is None or (isinstance(v, float) and np.isnan(v)) or pd.isna(v):
                clean_row[k] = None
            elif isinstance(v, (np.integer,)):
                clean_row[k] = int(v)
            elif isinstance(v, (np.floating,)):
                clean_row[k] = float(v)
            elif isinstance(v, str) and v.strip() in ("", "NaT"):
                clean_row[k] = None
            else:
                clean_row[k] = v
        records.append(clean_row)
    return records


def build_connection_url() -> Tuple[str, str]:
    """Read MySQL connection details from environment / `.env` without exposing secrets."""
    required = ["MYSQL_USER", "MYSQL_PASSWORD"]
    missing = [var for var in required if not os.environ.get(var)]
    if missing:
        raise EnvironmentError(
            f"Missing required environment variable(s): {', '.join(missing)}. "
            "Copy .env.example to .env and configure your local MySQL credentials."
        )

    host = os.environ.get("MYSQL_HOST", "127.0.0.1")
    port = os.environ.get("MYSQL_PORT", "3306")
    user = os.environ["MYSQL_USER"]
    password = quote_plus(os.environ["MYSQL_PASSWORD"])
    database = os.environ.get("MYSQL_DATABASE", "supply_chain_intelligence")
    url = f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}?charset=utf8mb4"
    return url, database


def validate_required_tables(engine, required_tables: Sequence[str] | None = None) -> List[str]:
    """Verify every required schema table exists before starting any loads.

    Raises RuntimeError listing all missing tables so we never leave a partial load.
    """
    from sqlalchemy import inspect

    tables_to_check = list(required_tables) if required_tables is not None else get_load_order()
    inspector = inspect(engine)
    missing = [tbl for tbl in tables_to_check if not inspector.has_table(tbl)]
    if missing:
        raise RuntimeError(
            f"Missing required MySQL table(s): {', '.join(missing)}. "
            "Execute sql/01_schema.sql first so all primary keys, foreign keys, and indexes exist."
        )
    return tables_to_check


def load_table(
    engine,
    spec: TableLoadSpec,
    csv_path: Path,
    batch_size: int = 1000,
    refresh_staging: bool = True,
) -> int:
    """Safely load one CSV into an existing MySQL table preserving all constraints."""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if not inspector.has_table(spec.table_name):
        raise RuntimeError(
            f"Target table '{spec.table_name}' does not exist in MySQL. "
            "Run sql/01_schema.sql first so constraints and indexes are created."
        )

    target_columns = [col["name"] for col in inspector.get_columns(spec.table_name)]
    raw_df = pd.read_csv(csv_path, low_memory=False)
    aligned_df = prepare_dataframe_for_sql(raw_df, spec, target_columns=target_columns)

    if aligned_df.empty:
        logger.warning("Table '%s': no rows to load from %s.", spec.table_name, csv_path.name)
        return 0

    columns = list(aligned_df.columns)
    records = dataframe_to_records(aligned_df)

    with engine.begin() as conn:
        if spec.is_staging and refresh_staging:
            # Refresh staging rows safely without dropping the table or its schema.
            conn.execute(text(f"DELETE FROM `{spec.table_name}`"))
            col_list = ", ".join(f"`{c}`" for c in columns)
            val_list = ", ".join(f":{c}" for c in columns)
            stmt = text(f"INSERT INTO `{spec.table_name}` ({col_list}) VALUES ({val_list})")
        else:
            stmt = text(build_upsert_sql(spec.table_name, columns, spec.primary_keys))

        for start in range(0, len(records), batch_size):
            batch = records[start : start + batch_size]
            conn.execute(stmt, batch)

    return len(records)


def load_all_to_mysql(
    processed_dir: Path = PROCESSED_DIR,
    batch_size: int = 1000,
    refresh_staging: bool = True,
) -> Dict[str, int]:
    """Load all staging, dimension, fact, and simulated tables in dependency order."""
    try:
        from dotenv import load_dotenv

        load_dotenv(PROJECT_ROOT / ".env")
    except ImportError:
        logger.info("python-dotenv not installed; reading MYSQL_* variables from environment.")

    try:
        from sqlalchemy import create_engine, text
        from sqlalchemy.exc import SQLAlchemyError
    except ImportError as exc:
        raise ImportError(
            "SQLAlchemy / PyMySQL are required for MySQL loading. "
            "Install them with: pip install -r requirements-mysql.txt"
        ) from exc

    conn_url, database = build_connection_url()
    engine = create_engine(conn_url, pool_pre_ping=True, future=True)
    loaded_counts: Dict[str, int] = {}

    try:
        # Fail fast if credentials / server / database are unreachable
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))

        # Validate ALL required schema tables exist BEFORE loading the first row
        validate_required_tables(engine)

        for spec in LOAD_PLAN:
            csv_path = processed_dir / spec.csv_filename
            if not csv_path.exists():
                logger.warning("[SKIP] %s not found for table '%s'.", spec.csv_filename, spec.table_name)
                continue

            count = load_table(
                engine=engine,
                spec=spec,
                csv_path=csv_path,
                batch_size=batch_size,
                refresh_staging=refresh_staging,
            )
            loaded_counts[spec.table_name] = count
            logger.info("[OK] Upserted/loaded %s rows into %s.%s", f"{count:,}", database, spec.table_name)

        return loaded_counts

    except SQLAlchemyError as exc:
        logger.error("MySQL load failed: %s", exc)
        raise
    finally:
        engine.dispose()
        logger.info("MySQL engine connection pool disposed.")


if __name__ == "__main__":
    load_all_to_mysql()
