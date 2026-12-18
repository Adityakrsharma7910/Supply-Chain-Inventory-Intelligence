"""Generate the 4 documented Jupyter notebooks (nbformat v4 JSON) from the Project Guide.

Notebooks created in notebooks/:
  - 01_data_exploration.ipynb
  - 02_data_cleaning.ipynb
  - 03_sales_delivery_eda.ipynb
  - 04_inventory_simulation.ipynb
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
NOTEBOOKS_DIR = PROJECT_ROOT / "notebooks"


def _md(text: str) -> dict:
    lines = text.splitlines(keepends=True)
    return {"cell_type": "markdown", "metadata": {}, "source": lines}


def _code(text: str) -> dict:
    lines = text.splitlines(keepends=True)
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": lines,
    }


def _notebook(cells: List[dict]) -> dict:
    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {
                "display_name": "Python 3",
                "language": "python",
                "name": "python3",
            },
            "language_info": {
                "name": "python",
                "version": "3.14",
            },
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }


def _write_nb(filename: str, cells: List[dict]) -> None:
    NOTEBOOKS_DIR.mkdir(parents=True, exist_ok=True)
    path = NOTEBOOKS_DIR / filename
    with open(path, "w", encoding="utf-8") as f:
        json.dump(_notebook(cells), f, indent=2)
    print(f"Wrote {path}")


def build_all_notebooks() -> None:
    # ------------------------------------------------------------------
    # Notebook 01: Data Exploration (Day 1)
    # ------------------------------------------------------------------
    _write_nb(
        "01_data_exploration.ipynb",
        [
            _md(
                "# 01 — Day 1 Data Exploration\n\n"
                "**Project:** Supply Chain & Inventory Intelligence System  \n"
                "**Purpose:** Inspect raw source dimensions, actual column names, data types, missing values, duplicates, and **table grain** *before* cleaning or deleting any rows.\n\n"
                "> **Important:** If `data/raw/DataCoSupplyChainDataset.csv` is not present yet, this notebook automatically reads `data/raw/sample_dataco_demo.csv` (clearly labelled **SYNTHETIC DEMO DATA**)."
            ),
            _code(
                "from pathlib import Path\n"
                "import pandas as pd\n\n"
                "raw_dir = Path('../data/raw')\n"
                "real_path = raw_dir / 'DataCoSupplyChainDataset.csv'\n"
                "demo_path = raw_dir / 'sample_dataco_demo.csv'\n\n"
                "if real_path.exists():\n"
                "    file_path = real_path\n"
                "    encoding = 'latin1'\n"
                "    print('Loading REAL DataCo CSV:', file_path)\n"
                "else:\n"
                "    file_path = demo_path\n"
                "    encoding = 'utf-8'\n"
                "    print('Loading SYNTHETIC DEMO CSV:', file_path)\n\n"
                "df = pd.read_csv(file_path, encoding=encoding, low_memory=False)\n"
                "print('Shape (rows, columns):', df.shape)"
            ),
            _code(
                "df.head()"
            ),
            _code(
                "print('Column names:')\n"
                "for col in df.columns:\n"
                "    print(' -', col)"
            ),
            _code(
                "print('Data types:')\n"
                "print(df.dtypes)"
            ),
            _code(
                "print('Missing values (top 20):')\n"
                "print(df.isna().sum().sort_values(ascending=False).head(20))\n\n"
                "print('\\nExact duplicate rows:', df.duplicated().sum())"
            ),
            _md(
                "## Grain Verification: Order vs Order Item\n\n"
                "One row in the DataCo dataset represents an **order-item line**, not a whole order. "
                "Let's confirm by comparing total rows, distinct `Order Item Id` values, and distinct `Order Id` values."
            ),
            _code(
                "print('Total rows:            ', len(df))\n"
                "print('Distinct Order Item Id:', df['Order Item Id'].nunique())\n"
                "print('Distinct Order Id:     ', df['Order Id'].nunique())\n"
                "print('Distinct Product Id:   ', df['Product Card Id'].nunique())\n"
                "print('Avg items per order:   ', round(len(df) / df['Order Id'].nunique(), 2))"
            ),
            _md(
                "## Day 1 Checkpoint\n"
                "- [x] File loads without encoding errors.\n"
                "- [x] Shape, actual column names, and dtypes recorded.\n"
                "- [x] Difference between an **order** and an **order item** confirmed.\n"
                "- [x] No rows modified or deleted yet."
            ),
        ],
    )

    # ------------------------------------------------------------------
    # Notebook 02: Data Cleaning & Quality Audit
    # ------------------------------------------------------------------
    _write_nb(
        "02_data_cleaning.ipynb",
        [
            _md(
                "# 02 — Data Cleaning & Quality Audit\n\n"
                "**Purpose:** Execute the reproducible cleaning pipeline (`src/clean_data.py`), inspect every quality issue detected, and verify the exported star-schema CSVs (`dim_*`, `fact_*`)."
            ),
            _code(
                "import sys, json\n"
                "from pathlib import Path\n"
                "import pandas as pd\n\n"
                "sys.path.insert(0, str(Path('..').resolve()))\n"
                "from src.clean_data import clean_dataset\n\n"
                "summary = clean_dataset()\n"
                "print(json.dumps(summary, indent=2))"
            ),
            _md("## Verify Cleaned Star-Schema Grain & Keys"),
            _code(
                "processed = Path('../data/processed')\n"
                "dim_product = pd.read_csv(processed / 'dim_product.csv')\n"
                "dim_customer = pd.read_csv(processed / 'dim_customer.csv')\n"
                "dim_date = pd.read_csv(processed / 'dim_date.csv')\n"
                "fact_oi = pd.read_csv(processed / 'fact_order_items.csv')\n"
                "fact_del = pd.read_csv(processed / 'fact_delivery.csv')\n\n"
                "checks = [\n"
                "    ('dim_product', len(dim_product), dim_product['product_id'].is_unique),\n"
                "    ('dim_customer', len(dim_customer), dim_customer['customer_id'].is_unique),\n"
                "    ('dim_date', len(dim_date), dim_date['date'].is_unique),\n"
                "    ('fact_order_items', len(fact_oi), fact_oi['order_item_id'].is_unique),\n"
                "    ('fact_delivery', len(fact_del), fact_del['order_id'].is_unique),\n"
                "]\n"
                "pd.DataFrame(checks, columns=['table', 'row_count', 'pk_is_unique'])"
            ),
            _md(
                "## Delivery Status vs Numeric Shipping Days Audit\n"
                "Always check whether the textual `delivery_status` agrees with `days_for_shipping_real - days_for_shipment_scheduled`."
            ),
            _code(
                "fact_del.assign(\n"
                "    numeric_flag=lambda d: d['shipping_delay_days'].gt(0).map({True: 'Numeric Late', False: 'Numeric On-Time/Early'})\n"
                ").groupby(['delivery_status', 'numeric_flag']).size().rename('orders').reset_index()"
            ),
            _md(
                "## Cleaning Summary\n"
                "See `reports/data_quality_report.md` for the full before/after table and rationale for every rule."
            ),
        ],
    )

    # ------------------------------------------------------------------
    # Notebook 03: Sales & Delivery EDA
    # ------------------------------------------------------------------
    _write_nb(
        "03_sales_delivery_eda.ipynb",
        [
            _md(
                "# 03 — Sales & Delivery Exploratory Data Analysis\n\n"
                "Every chart answers one clear business question with **Question → Finding → Interpretation → Limitation**.\n\n"
                "> **Label rule:** All charts below use historical/demo order records (`fact_order_items`, `fact_delivery`), never mixed silently with simulated inventory metrics."
            ),
            _code(
                "from pathlib import Path\n"
                "import pandas as pd\n"
                "import matplotlib.pyplot as plt\n\n"
                "processed = Path('../data/processed')\n"
                "fact_oi = pd.read_csv(processed / 'fact_order_items.csv', parse_dates=['order_date'])\n"
                "fact_del = pd.read_csv(processed / 'fact_delivery.csv', parse_dates=['order_date'])\n"
                "dim_prod = pd.read_csv(processed / 'dim_product.csv')\n"
                "oi = fact_oi.merge(dim_prod[['product_id', 'product_name', 'category_name']], on='product_id', how='left')\n"
                "print('Loaded', len(oi), 'order items and', len(fact_del), 'distinct delivery orders.')"
            ),
            _md("### Question 1: How does monthly sales revenue change over time?"),
            _code(
                "monthly = oi.assign(month=lambda d: d['order_date'].dt.to_period('M').dt.to_timestamp()).groupby('month')['sales'].sum()\n"
                "ax = monthly.plot(figsize=(10.5, 4), marker='o', title='Monthly Revenue (Source Currency)')\n"
                "ax.set_xlabel('Month'); ax.set_ylabel('Sales')\n"
                "plt.grid(axis='y', linestyle='--', alpha=0.5); plt.tight_layout(); plt.show()"
            ),
            _md(
                "**Interpretation & Limitation:** Observe seasonal peaks (e.g., Q4) and trend direction. "
                "When running on the synthetic demo CSV, seasonality is generated by design; re-run on the real DataCo CSV to interpret real historical seasonality."
            ),
            _md("### Question 2: Which categories contribute the most revenue and profit?"),
            _code(
                "cat = oi.groupby('category_name')[['sales', 'profit']].sum().sort_values('sales')\n"
                "cat['sales'].plot(kind='barh', figsize=(9, 4), title='Total Sales Revenue by Category', color='#0D9488')\n"
                "plt.xlabel('Sales (Source Currency)'); plt.tight_layout(); plt.show()\n"
                "cat.assign(margin_pct=lambda d: (100 * d['profit'] / d['sales']).round(2)).sort_values('sales', ascending=False)"
            ),
            _md("### Question 3: How does late delivery rate vary by shipping mode (order grain, delivered orders only)?"),
            _code(
                "delivered_only = fact_del[fact_del['is_delivered'] == 1]\n"
                "mode_counts = (\n"
                "    fact_del.groupby('shipping_mode', as_index=False)\n"
                "    .agg(\n"
                "        total_orders=('order_id', 'nunique'),\n"
                "        delivered_orders=('is_delivered', 'sum'),\n"
                "        canceled_orders=('is_canceled', 'sum'),\n"
                "        late_orders=('is_late', 'sum'),\n"
                "        on_time_or_advance_orders=('is_on_time_or_advance', 'sum'),\n"
                "    )\n"
                ")\n"
                "mode_days = (\n"
                "    delivered_only.groupby('shipping_mode', as_index=False)\n"
                "    .agg(avg_sched=('days_for_shipment_scheduled', 'mean'), avg_real=('days_for_shipping_real', 'mean'))\n"
                ")\n"
                "mode_late = (\n"
                "    mode_counts.merge(mode_days, on='shipping_mode', how='left')\n"
                "    .assign(\n"
                "        late_pct=lambda d: (100 * d['late_orders'] / d['delivered_orders'].replace(0, float('nan'))).fillna(0).round(2),\n"
                "        on_time_or_advance_pct=lambda d: (100 * d['on_time_or_advance_orders'] / d['delivered_orders'].replace(0, float('nan'))).fillna(0).round(2),\n"
                "        cancellation_rate_pct=lambda d: (100 * d['canceled_orders'] / d['total_orders'].replace(0, float('nan'))).fillna(0).round(2),\n"
                "    )\n"
                "    .sort_values('late_pct', ascending=False)\n"
                ")\n"
                "mode_late.set_index('shipping_mode')['late_pct'].plot(\n"
                "    kind='bar', figsize=(8.5, 4), title='Late Delivery Rate by Shipping Mode (% of Delivered Orders)', color='#C53030'\n"
                ")\n"
                "plt.ylabel('Late delivery (% of delivered)'); plt.ylim(0, 100); plt.xticks(rotation=15); plt.tight_layout(); plt.show()\n"
                "mode_late"
            ),
            _md(
                "**Limitation:** A higher late rate in a shipping mode does *not* prove poor carrier execution alone — "
                "faster modes (e.g., First Class / Second Class) carry much tighter scheduled delivery windows and may serve different routes."
            ),
            _md("### Question 4: Is discount rate associated with lower profit?"),
            _code(
                "plt.figure(figsize=(8.8, 4))\n"
                "plt.scatter(oi['order_item_discount_rate'] * 100, oi['profit'], alpha=0.35, s=18)\n"
                "plt.axhline(0, color='red', linestyle='--', linewidth=1)\n"
                "plt.title('Discount Rate (%) vs Line-Item Profit')\n"
                "plt.xlabel('Discount Rate (%)'); plt.ylabel('Profit')\n"
                "plt.tight_layout(); plt.show()\n"
                "print('Pearson correlation:', round(oi['order_item_discount_rate'].corr(oi['profit']), 3))"
            ),
        ],
    )

    # ------------------------------------------------------------------
    # Notebook 04: SIMULATED Inventory & Replenishment Simulation
    # ------------------------------------------------------------------
    _write_nb(
        "04_inventory_simulation.ipynb",
        [
            _md(
                "# 04 — SIMULATED Inventory & Replenishment Simulation (SIMULATED DEMO DATA)\n\n"
                "> **WARNING — SIMULATED DEMO DATA ONLY:**  \n"
                "> All stock levels, safety stocks, reorder points, purchase orders, supplier lead times, and stockout events below are generated by a reproducible simulation (`random_seed = 42`). Never report these outputs as actual company stockouts or real vendor performance."
            ),
            _code(
                "import sys, json\n"
                "from pathlib import Path\n"
                "import pandas as pd\n"
                "import matplotlib.pyplot as plt\n\n"
                "sys.path.insert(0, str(Path('..').resolve()))\n"
                "from src.simulate_inventory import run_inventory_simulation\n\n"
                "sim_summary = run_inventory_simulation()\n"
                "print(json.dumps(sim_summary, indent=2))"
            ),
            _md("## Validate Stock Balance Equation & Latest Snapshot"),
            _code(
                "processed = Path('../data/processed')\n"
                "inv = pd.read_csv(processed / 'sim_inventory_daily.csv', parse_dates=['date'])\n"
                "latest = pd.read_csv(processed / 'sim_inventory_latest_snapshot.csv', parse_dates=['date'])\n"
                "po = pd.read_csv(processed / 'sim_purchase_orders.csv')\n\n"
                "balance_ok = (inv['closing_stock'] == inv['opening_stock'] + inv['receipts'] - inv['fulfilled_demand']).all()\n"
                "non_neg_ok = (inv['closing_stock'] >= 0).all()\n"
                "print('Balance equation passes on 100% of rows:', balance_ok)\n"
                "print('All closing stocks non-negative:         ', non_neg_ok)\n"
                "latest['stock_status'].value_counts()"
            ),
            _md("## [SIMULATED] Inspect Items Below Reorder Point (Latest Snapshot)"),
            _code(
                "below_rop = latest[latest['closing_stock'] <= latest['reorder_point']].sort_values('days_of_cover')\n"
                "print(f'Product-Warehouse pairs below ROP: {len(below_rop)}')\n"
                "print(f'Distinct products below ROP:       {below_rop[\"product_id\"].nunique()}')\n"
                "below_rop[['date', 'product_id', 'warehouse_id', 'closing_stock', 'reorder_point', 'days_of_cover', 'stock_status']].head(12)"
            ),
            _md("## [SIMULATED] Daily Closing Stock & Monthly Stockout Events"),
            _code(
                "fig, axes = plt.subplots(1, 2, figsize=(12, 4))\n"
                "inv.groupby('date')['closing_stock'].sum().plot(ax=axes[0], title='SIMULATED Total Daily Closing Stock', color='#0D9488')\n"
                "inv.assign(m=lambda d: d['date'].dt.to_period('M').dt.to_timestamp()).groupby('m')['stockout_flag'].sum().plot(\n"
                "    ax=axes[1], marker='o', title='SIMULATED Monthly Stockout Events', color='#C53030'\n"
                ")\n"
                "plt.tight_layout(); plt.show()"
            ),
            _md(
                "## [SIMULATED] Synthetic Supplier Receipt Summary\n"
                "See `reports/simulation_assumptions.md` for full formulas, seed documentation, and limitations."
            ),
            _code(
                "sup = pd.read_csv(processed / 'sim_suppliers.csv')\n"
                "po_recv = po[po['status'] == 'Received']\n"
                "po_recv.groupby('supplier_id').agg(\n"
                "    received_pos=('po_id', 'count'),\n"
                "    late_pos=('is_late_receipt', 'sum'),\n"
                "    avg_delay_days=('receipt_delay_days', 'mean'),\n"
                ").assign(late_pct=lambda d: (100 * d['late_pos'] / d['received_pos']).round(2)).merge(sup[['supplier_id', 'supplier_name', 'assumed_lead_time_days']], on='supplier_id')"
            ),
        ],
    )


if __name__ == "__main__":
    build_all_notebooks()
