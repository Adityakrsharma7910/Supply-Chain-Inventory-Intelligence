# Supply Chain & Inventory Intelligence System

**Author:** Aditya Kumar Sharma · [GitHub](https://github.com/Adityakrsharma7910)

End-to-end supply chain analytics pipeline built with **Python, SQL, MySQL 8.4, and Power BI** to evaluate order-level sales, profitability, and delivery performance alongside a **clearly labelled, reproducible inventory & procurement simulation**.

> **Data Provenance & Simulation Disclaimer**  
> 1. **Demo vs Actual Order Data:** Out of the box, the pipeline runs on a DataCo-schema-compatible **synthetic demo CSV** (`data/raw/sample_dataco_demo.csv`, auto-generated with `seed = 42`). Place the real Kaggle **`DataCoSupplyChainDataset.csv`** in `data/raw/` and re-run `python src/run_pipeline.py` to switch automatically to historical DataCo records.  
> 2. **Simulated Inventory & Procurement Data:** Because the DataCo schema lacks a warehouse stock ledger, purchase-order receipt history, and verified supplier lead times, all `sim_*` tables and dashboards are **`SIMULATED DEMO DATA`** (`seed = 42`). **Never claim simulated stockouts, lead times, or savings as real company results.**

---

## 1. Business Problem & Objectives

Retail teams need reliable visibility across demand, margins, fulfilment delays, and replenishment risk without conflating order-line records with whole orders or mixing simulated inventory with real sales.

| Area | Key Questions Answered |
| --- | --- |
| **Sales & Profitability** | Which categories, regions, and SKUs drive revenue and profit? How do discounts affect margins? |
| **Delivery Performance** | What share of **delivered** orders are late? What is the **cancellation rate** across all orders? How do modes and regions compare? |
| **Inventory (`SIMULATED DEMO DATA`)** | Which product–warehouse pairs are below reorder point, critical, or in excess stock? How frequent are simulated stockouts? |
| **Suppliers & Procurement (`SIMULATED DEMO DATA`)** | Which synthetic suppliers show longer assumed lead times or lower simulated on-time receipt rates? |

---

## 2. Technical Architecture & Data Flow

```text
data/raw/ (DataCoSupplyChainDataset.csv OR sample_dataco_demo.csv)
   │
   ▼
src/clean_data.py ──────────► data/processed/orders_cleaned.csv, dim_*.csv,
   │                          fact_order_items.csv, fact_delivery.csv
   ▼
src/simulate_inventory.py ──► data/processed/sim_*.csv (seed=42, balance-checked)
                                             │
                       ┌─────────────────────┼─────────────────────┐
                       ▼                     ▼                     ▼
      MySQL 8.4 (safe upsert)      SQLite verification       Power BI Kit
      src/load_to_mysql.py         src/verify_reconciliation.py  (DAX + model +
      sql/01..06_*.sql             (24 KPI/DQ/FK checks)     5-page build guide)
```

**Technology Stack:** Python 3, Pandas, NumPy, Matplotlib, Seaborn, SciPy, Jupyter, SQLite (local reconciliation), MySQL 8.4 (optional, via SQLAlchemy + PyMySQL + python-dotenv), Power BI Desktop.

---

## 3. Standardized KPI Definitions

All KPIs use consistent definitions across **Python, SQL, and Power BI DAX**:

| KPI | Formula | Grain / Notes |
| --- | --- | --- |
| **Total Sales** | `SUM(sales)` | Order-item grain (`fact_order_items`) |
| **Total Profit** | `SUM(profit)` | Order-item grain (`fact_order_items`) |
| **Profit Margin (%)** | `Total Profit / Total Sales × 100` | Safe divide-by-zero |
| **Delivered Orders** | `COUNT(DISTINCT order_id)` where `delivery_status IN ('Late delivery', 'Advance shipping', 'Shipping on time')` | Order grain (`fact_delivery`) |
| **Cancelled Orders** | `COUNT(DISTINCT order_id)` where `delivery_status = 'Shipping canceled'` | Excluded from delivered denominator |
| **Late Delivery Rate (%)** | `Late Orders / Delivered Orders × 100` | Cancelled orders **excluded** |
| **Cancellation Rate (%)** | `Cancelled Orders / Total Orders × 100` | Total-order denominator |
| **On-Time or Advance Share (%)** | `(On-Time + Advance Orders) / Delivered Orders × 100` | Cancelled orders **excluded** |
| **`[SIM]` Inventory Value** | `SUMX(closing_stock × unit_cost_assumption)` | **Latest snapshot only** (never summed across dates) |
| **`[SIM]` Supplier On-Time Rate** | `On-Time Received POs / Received POs × 100` | Synthetic POs only |

---

## 4. Dataset Sources

- **Real Historical Dataset (optional manual download):** **DataCo SMART Supply Chain for Big Data Analysis** (Kaggle / Mendeley Data). Review licence terms before reuse. Save locally as `data/raw/DataCoSupplyChainDataset.csv` and record download metadata in [data/README.md](data/README.md).
- **Demo Dataset (default runnable mode):** Auto-generated locally as `data/raw/sample_dataco_demo.csv` by `src/generate_sample_data.py` (`seed = 42`), intentionally containing realistic quality issues (duplicates, messy category casing, missing city, invalid dates, status-vs-days disagreements).

---

## 5. Installation & Execution

### Core Python Pipeline (lightweight default)
```bash
pip install -r requirements.txt
python src/run_pipeline.py
```

### Run Automated Tests
```bash
python -m unittest discover -s tests -v
```

### Optional MySQL 8.4 Setup & Safe Idempotent Loading
The MySQL loader preserves primary keys, foreign keys, indexes, and constraints created by `sql/01_schema.sql` — it **never** uses `if_exists="replace"`.

```bash
# 1. Install core + optional MySQL dependencies together
pip install -r requirements.txt -r requirements-mysql.txt

# 2. Configure credentials (never commit .env!)
copy .env.example .env   # then edit MYSQL_* values

# 3. Create tables, constraints, indexes, and views in MySQL 8.4
#    Run sql/01_schema.sql in MySQL Workbench or mysql CLI

# 4. Load staging, dimensions, facts, and simulated tables in FK dependency order
#    (uses idempotent MySQL 8.4 INSERT ... ON DUPLICATE KEY UPDATE)
python src/load_to_mysql.py

# 5. Run PASS/FAIL data quality & staging reconciliation checks
#    Execute sql/02_data_quality.sql in MySQL
```

---

## 6. SQL Analysis & Data Quality Features

- **[`sql/01_schema.sql`](sql/01_schema.sql):** `stg_orders`, `dim_product`, `dim_customer`, `dim_date`, `fact_order_items`, `fact_delivery`, `sim_suppliers`, `sim_warehouses`, `sim_products`, `sim_inventory_daily`, `sim_inventory_latest_snapshot`, `sim_purchase_orders`, and analytical views (`vw_delivery_performance`, `vw_sim_inventory_latest`).
- **[`sql/02_data_quality.sql`](sql/02_data_quality.sql):** `DQ1–DQ9` returning explicit `PASS` / `FAIL` / `INFO` statuses:
  - Staging-to-fact reconciliation (`stg_orders` vs `fact_order_items` & `fact_delivery`)
  - Critical `NULL` key audits
  - Duplicate business/primary key audits across all 10 tables
  - Foreign-key orphan integrity checks
  - Negative quantity/price check (`profit < 0` flagged `INFO`)
  - `delivery_status` vs numeric delay consistency
  - Inventory balance equation (`closing == opening + receipts - fulfilled`) & non-negative stock
  - PO receipt-date sanity & delivery-flag sum checks
- **24 Business Queries:**
  - `sql/03_sales_analysis.sql` (`Q01–Q10`: CTEs, `DENSE_RANK`, `LAG`, running totals, discount bands)
  - `sql/04_delivery_analysis.sql` (`Q11–Q15`: order-grain delivery KPIs excluding cancellations)
  - `sql/05_inventory_analysis.sql` (`Q16–Q20`: **`[SIMULATED]`** `ROW_NUMBER()` snapshot, ROP alerts, stockouts)
  - `sql/06_supplier_analysis.sql` (`Q21–Q24`: **`[SIMULATED]`** supplier scorecards, PO delays, open pipeline)

---

## 7. Latest Measured Results (Demo Mode + Simulated Inventory)

| Metric | Measured Value | Stream |
| --- | --- | --- |
| Cleaning (`sample_dataco_demo.csv`) | `4,564` → `4,556` rows (`7` exact dups + `1` repeated `order_item_id`) | Demo Orders |
| Orders (`fact_delivery` order grain) | `2,400` total (`2,343` delivered, `57` cancelled) | Demo Orders |
| Gross sales / Total profit | `$1,118,828.33` / `$169,012.45` (`15.11%` margin) | Demo Orders |
| Late delivery rate *(of delivered)* | **`55.01%`** (`1,289 / 2,343`) | Demo Orders |
| On-time / advance share *(of delivered)* | **`44.99%`** (`1,054 / 2,343`) | Demo Orders |
| Cancellation rate *(of total)* | **`2.38%`** (`57 / 2,400`) | Demo Orders |
| Simulated snapshots (`seed = 42`) | `12,960` rows (`0` balance failures, hash `d1c7f94f783ebe08`) | **SIMULATED DEMO DATA** |
| Latest snapshot inventory value | `$28,728.55` (`368` closing units, assumed cost) | **SIMULATED DEMO DATA** |
| Below ROP on latest snapshot | `30` product×warehouse pairs (`18` distinct SKUs, `5` critical) | **SIMULATED DEMO DATA** |
| Simulated POs / late receipt rate | `770` POs (`737` received) / `27.14%` late | **SIMULATED DEMO DATA** |
| Python ↔ SQLite reconciliation | **24 / 24 checks passed** (`0` FK orphans, staging reconciled) | QA Validation |
| Automated unit test suite | **18 / 18 passed** | QA Validation |

---

## 8. Power BI Dashboard Status & Kit

> **Status:** Complete build kit provided — **no binary `.pbix` file is committed** because Power BI Desktop is not installed in the automated environment. Follow [`powerbi/POWER_BI_BUILD_GUIDE.md`](powerbi/POWER_BI_BUILD_GUIDE.md) to assemble `Supply_Chain_Dashboard.pbix` from the exported CSVs and [`powerbi/dax_measures.dax`](powerbi/dax_measures.dax).

**5-Page Specification (with reference preview PNGs in `powerbi/screenshots/`):**
1. **Executive Overview** — Total Sales, Total Profit, Profit Margin, Total Orders, Late Delivery Rate, Sales Trend
2. **Sales Analysis** — Sales by Category, Sales by Region, Monthly Sales, Top Products, Discount vs Profit
3. **Delivery Performance** — Late Orders, Delivered Orders, On-Time/Advance Share, Cancellation Rate, Status Distribution, Shipping Mode Analysis
4. **Inventory Intelligence (`SIMULATED DEMO DATA`)** — Closing Stock, Inventory Value, Reorder Point, Low Stock Products, Stockout Risk
5. **Supplier & Procurement (`SIMULATED DEMO DATA`)** — Total POs, Supplier On-Time Rate, Avg Assumed Lead Time, PO Status, Procurement Performance

---

## 9. Repository Structure

```text
Supply-Chain-Inventory-Intelligence/
├── data/
│   ├── raw/                      # Local CSV (gitignored)
│   ├── processed/                # Cleaned & simulated CSVs/DB (gitignored)
│   └── README.md                 # Source instructions & data dictionary
├── notebooks/                    # 4 documented Jupyter notebooks
├── sql/                          # 01_schema.sql .. 06_supplier_analysis.sql
├── src/                          # Cleaning, simulation, MySQL loader, EDA & reconciliation
├── powerbi/                      # Build guide, DAX library, star schema & 5 preview PNGs
├── reports/                      # DQ report, assumptions, insights, pitch & 10 EDA charts
├── tests/test_pipeline.py        # 18 automated unit, KPI, schema, loader & integrity tests
├── requirements.txt              # Core lightweight Python dependencies
├── requirements-mysql.txt        # Optional MySQL loader dependencies
├── .env.example                  # Template for local MySQL env vars
└── README.md
```

---

## 10. Future Improvements

- Load the real Kaggle `DataCoSupplyChainDataset.csv` and publish updated insights clearly separated from simulation outputs.
- Build and commit the interactive `powerbi/Supply_Chain_Dashboard.pbix` report with live Power BI Desktop screenshots.
- Add GitHub Actions CI workflow running `src/run_pipeline.py` and `unittest` automatically on every push.
- Containerise a local MySQL 8.4 instance (`docker-compose.yml`) for one-command integration testing of `src/load_to_mysql.py` and `sql/02_data_quality.sql`.

---

## 11. Author, Credits & Licence

- **Author:** Aditya Kumar Sharma — [https://github.com/Adityakrsharma7910](https://github.com/Adityakrsharma7910)
- Historical dataset schema follows the public **DataCo SMART Supply Chain for Big Data Analysis** dataset (Kaggle / Mendeley Data). Check source licence before sharing any real data files.
- Never commit `.env`, database credentials, or raw datasets.
