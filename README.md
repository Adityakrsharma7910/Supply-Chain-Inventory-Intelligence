# Supply Chain & Inventory Intelligence System

[![CI](https://github.com/Adityakrsharma7910/Supply-Chain-Inventory-Intelligence/actions/workflows/ci.yml/badge.svg)](https://github.com/Adityakrsharma7910/Supply-Chain-Inventory-Intelligence/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Author:** Aditya Kumar Sharma · [GitHub](https://github.com/Adityakrsharma7910)

End-to-end supply chain analytics pipeline built with **Python, SQL, MySQL 8.4, Docker Compose, GitHub Actions CI, and Power BI** to evaluate order-level sales, profitability, and delivery performance alongside a **clearly labelled, reproducible inventory & procurement simulation**.

> **⚠️ Data Provenance & Simulation Banner**  
> 1. **Demo Mode Default:** Numbers in this README come from running the pipeline on **`sample_dataco_demo.csv`** (synthetic demo orders matching the DataCo schema, `seed = 42`).  
> 2. **SIMULATED Inventory & Procurement:** All `sim_*` tables, reorder alerts, stockout events, purchase orders, and supplier lead times are **`SIMULATED DEMO DATA`** (`seed = 42`). **Never claim simulated outcomes or demo metrics as actual company results.**

---

## Table of Contents

- [1. Business Problem & Objectives](#1-business-problem--objectives)
- [2. Technical Architecture & Data Flow](#2-technical-architecture--data-flow)
- [3. Standardized KPI Definitions](#3-standardized-kpi-definitions)
- [4. Installation & Quickstart (Cross-Platform)](#4-installation--quickstart-cross-platform)
- [5. SQL Analysis & Data Quality Features](#5-sql-analysis--data-quality-features)
- [6. Demo Data Results](#6-demo-data-results)
- [7. Visual Highlights (EDA & Simulated Inventory)](#7-visual-highlights-eda--simulated-inventory)
- [8. Power BI Dashboard Status & Kit](#8-power-bi-dashboard-status--kit)
- [9. How to Switch to Real Data](#9-how-to-switch-to-real-data)
- [10. Known Limitations](#10-known-limitations)
- [11. Repository Structure](#11-repository-structure)
- [12. Author, Licence & Credits](#12-author-licence--credits)

---

## 1. Business Problem & Objectives

Retail teams need trustworthy visibility across demand, margins, fulfilment delays, and replenishment exposure without mixing order-line records with whole orders or conflating simulated inventory with real sales.

| Area | Key Questions Answered |
| --- | --- |
| **Sales & Profitability** | Which categories, regions, and SKUs drive revenue and profit? How do discounts affect margins? |
| **Delivery Performance** | What share of **delivered** orders are late? What is the **cancellation rate** across all orders? How do modes and regions compare? |
| **Inventory (`SIMULATED`)** | Which product–warehouse pairs are below reorder point, critical, or in excess stock? How frequent are simulated stockouts? |
| **Suppliers & Procurement (`SIMULATED`)** | Which synthetic suppliers show longer assumed lead times or lower simulated on-time receipt rates? |

---

## 2. Technical Architecture & Data Flow

```text
data/raw/ (DataCoSupplyChainDataset.csv OR sample_dataco_demo.csv)
   │
   ▼
src/clean_data.py ──────────► orders_cleaned.csv, delivery_status_conflicts.csv,
   │                          dim_*.csv, fact_order_items.csv, fact_delivery.csv
   ▼
src/simulate_inventory.py ──► sim_*.csv (seed=42, validated balance equations)
                                             │
                       ┌─────────────────────┼─────────────────────┐
                       ▼                     ▼                     ▼
      MySQL 8.4 (Docker / local)   SQLite verification        Power BI Kit
      src/load_to_mysql.py         src/verify_reconciliation.py  (DAX + model +
      sql/01..06_*.sql             (24 KPI/DQ/FK checks)      mockup previews)
```

---

## 3. Standardized KPI Definitions

All KPIs use identical definitions across **Python, SQL, and Power BI DAX**:

| KPI | Formula | Grain / Notes |
| --- | --- | --- |
| **Total Revenue** *(Gross Sales)* | `SUM(sales)` | Order-item grain (`fact_order_items`) |
| **Total Profit** | `SUM(profit)` | Order-item grain (`fact_order_items`) |
| **Profit Margin (%)** | `Total Profit / Total Revenue × 100` | Safe divide-by-zero |
| **Delivered Orders** | `COUNT(DISTINCT order_id)` where `delivery_status IN ('Late delivery', 'Advance shipping', 'Shipping on time')` | Order grain (`fact_delivery`) |
| **Cancelled Orders** | `COUNT(DISTINCT order_id)` where `delivery_status = 'Shipping canceled'` | Excluded from delivered denominator |
| **Late Delivery Rate (%)** | `Late Orders / Delivered Orders × 100` | Cancelled orders **excluded** |
| **Cancellation Rate (%)** | `Cancelled Orders / Total Orders × 100` | Total-order denominator |
| **On-Time or Advance Share (%)** | `(On-Time + Advance Orders) / Delivered Orders × 100` | Cancelled orders **excluded** |
| **`[SIM]` Inventory Value** | `SUMX(closing_stock × unit_cost_assumption)` | **Latest snapshot only** (never summed across dates) |
| **`[SIM]` Supplier On-Time Rate** | `On-Time Received POs / Received POs × 100` | Synthetic POs only |

---

## 4. Installation & Quickstart (Cross-Platform)

### A. Create a Virtual Environment & Install Dependencies

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

To also install optional MySQL 8.4 loader packages (`SQLAlchemy`, `PyMySQL`, `python-dotenv`):
```bash
pip install -r requirements.txt -r requirements-mysql.txt
```

### B. Run the Pipeline & Automated Tests
```bash
python src/run_pipeline.py
python -m unittest discover -s tests -v
```

### C. Optional MySQL 8.4 via Docker Compose

**Windows (PowerShell):**
```powershell
copy .env.example .env   # edit MYSQL_USER / MYSQL_PASSWORD / MYSQL_ROOT_PASSWORD
```

**macOS / Linux:**
```bash
cp .env.example .env     # edit MYSQL_USER / MYSQL_PASSWORD / MYSQL_ROOT_PASSWORD
```

Then start MySQL 8.4 (`sql/01_schema.sql` runs automatically on first boot), load idempotently, and run the live integration test:
```bash
docker compose up -d
python src/load_to_mysql.py
python -m unittest tests/test_mysql_integration.py -v
```

---

## 5. SQL Analysis & Data Quality Features

- **[`sql/01_schema.sql`](sql/01_schema.sql):** `stg_orders`, `dim_product`, `dim_customer`, `dim_date`, `fact_order_items`, `fact_delivery`, `sim_suppliers`, `sim_warehouses`, `sim_products`, `sim_inventory_daily`, `sim_inventory_latest_snapshot`, `sim_purchase_orders`, and views (`vw_delivery_performance`, `vw_sim_inventory_latest`).
- **[`sql/02_data_quality.sql`](sql/02_data_quality.sql):** `DQ1–DQ9` returning explicit `PASS` / `FAIL` / `INFO` statuses (staging-to-fact reconciliation, NULL keys, duplicate PKs, full FK orphan checks, invalid order IDs, negative inventory/qty/price, inventory balance equation, PO data integrity, and delivery flag consistency).
- **24 Business Queries:**
  - `sql/03_sales_analysis.sql` (`Q01–Q10`: CTEs, `DENSE_RANK`, `LAG`, running totals, discount bands)
  - `sql/04_delivery_analysis.sql` (`Q11–Q15`: distinct-order KPIs excluding cancellations)
  - `sql/05_inventory_analysis.sql` (`Q16–Q20`: **`[SIMULATED]`** `ROW_NUMBER()` snapshot, ROP alerts, stockouts)
  - `sql/06_supplier_analysis.sql` (`Q21–Q24`: **`[SIMULATED]`** supplier scorecards, PO delays, open pipeline)

---

## 6. Demo Data Results

> **DEMO DATA RESULTS ONLY** — produced from `data/raw/sample_dataco_demo.csv` (`seed = 42`) and synthetic simulation outputs (`sim_*`). Re-run `python src/run_pipeline.py` after adding the real DataCo CSV to replace demo metrics.

| Metric | Measured Value | Stream |
| --- | --- | --- |
| Cleaning (`sample_dataco_demo.csv`) | `4,564` → `4,556` rows (`7` exact dups + `1` repeated `order_item_id`) | Demo Orders |
| Orders (`fact_delivery` order grain) | `2,400` total (`2,343` delivered, `57` cancelled) | Demo Orders |
| Gross sales / Total profit | `$1,118,828.33` / `$169,012.45` (`15.11%` margin) | Demo Orders |
| Late delivery rate *(of delivered)* | **`55.01%`** (`1,289 / 2,343`) | Demo Orders |
| On-time / advance share *(of delivered)* | **`44.99%`** (`1,054 / 2,343`) | Demo Orders |
| Cancellation rate *(of total)* | **`2.38%`** (`57 / 2,400`) | Demo Orders |
| Simulated snapshots (`seed = 42`) | `12,960` rows (`0` balance failures, hash `d1c7f94f783ebe08`) | **SIMULATED** |
| Latest snapshot inventory value | `$28,728.55` (`368` closing units, assumed cost) | **SIMULATED** |
| Below ROP on latest snapshot | `30` product×warehouse pairs (`18` distinct SKUs, `5` critical) | **SIMULATED** |
| Simulated POs / late receipt rate | `770` POs (`737` received) / `27.14%` late | **SIMULATED** |
| Python ↔ SQLite reconciliation | **24 / 24 checks passed** (`0` FK orphans, staging reconciled) | QA Validation |
| Local unit tests (`unittest`) | **39 passed, 2 skipped** *(live MySQL tests auto-skipped locally; run in CI)* | QA Validation |

---

## 7. Visual Highlights (EDA & Simulated Inventory)

| Monthly Sales Revenue *(Demo Orders)* | Discount Rate vs Profit *(Demo Orders)* |
| :---: | :---: |
| ![Monthly Revenue](reports/figures/01_monthly_revenue.png) | ![Discount vs Profit](reports/figures/06_discount_vs_profit.png) |

| Late Delivery Rate by Mode *(Demo Orders, Delivered Denom.)* | Items Below ROP *(SIMULATED DEMO DATA)* |
| :---: | :---: |
| ![Late Delivery by Mode](reports/figures/07_late_rate_by_shipping_mode.png) | ![Simulated Below ROP](reports/figures/09_sim_below_rop.png) |

---

## 8. Power BI Dashboard Status & Kit

> **Status: Semantic Model & Verification Kit Committed — `.pbix` & Live Verification Pending.**  
> Do **not** treat the Power BI dashboard as complete until you open the `.pbip`, build the page visuals, run the DAX diff, and confirm **52 / 52 PASS**.

- **Committed (automated & plain-text):**
  - **PBIP + TMDL semantic model:** [`powerbi/Supply_Chain_Dashboard.pbip`](powerbi/Supply_Chain_Dashboard.pbip) (`11` tables including `DimDate` marked `dataCategory: Time`, `DataFolderPath` Power Query parameter, `14` single-direction `1:*` relationships, `43` formatted measures with display folders in `_Measures.tmdl`)
  - **Minimal 5-page report shell:** `powerbi/Supply_Chain_Dashboard.Report/` (5 named pages ready for visuals; no risky unverified visual container JSON)
  - **Audited DAX library:** [`powerbi/dax_measures.dax`](powerbi/dax_measures.dax) (display folders, format strings, `[SIM]` prefixes, safe `DIVIDE()`, cancelled orders excluded from Late Delivery Rate)
  - **Verification kit:** `src/export_expected_kpis.py` → [`powerbi/verification/expected_kpis.csv`](powerbi/verification/expected_kpis.csv) (dynamic row count — **`127` rows** on the committed demo dataset covering Overall + every Region, Category, Shipping Mode, Month & Supplier), auto-generated [`powerbi/verification/validate_dax.dax`](powerbi/verification/validate_dax.dax), `src/compare_powerbi_results.py`, and [`powerbi/verification/CHECKLIST.md`](powerbi/verification/CHECKLIST.md)
  - **Design previews (mockups, NOT live Power BI exports):** [`powerbi/screenshots/README.md`](powerbi/screenshots/README.md)
- **Not yet done (requires Power BI Desktop manually):**
  - Placing visuals & banners on the 5 report pages
  - `validate_dax.dax` → exporting `actual_kpis.csv` → confirming `python src/compare_powerbi_results.py` reports **100% PASS** (`127 / 127` on demo data)
  - Saving `powerbi/Supply_Chain_Dashboard.pbix` and capturing live screenshots

Follow the exact numbered steps in [`powerbi/POWER_BI_BUILD_GUIDE.md`](powerbi/POWER_BI_BUILD_GUIDE.md).

---

## 9. How to Switch to Real Data

1. Download **DataCo SMART Supply Chain for Big Data Analysis** from Kaggle or Mendeley Data and review its licence.
2. Save the file locally as `data/raw/DataCoSupplyChainDataset.csv` (gitignored).
3. Run `python src/run_pipeline.py` — the pipeline automatically detects the real CSV, uses `utf-8` with `latin-1` fallback, handles mixed date formats, and sets `is_demo_data = 0`.
4. Run `python -m unittest discover -s tests -v`.
5. Update `data/README.md` (source URL, download date, licence) and refresh report metrics from `reports/metrics_summary.json`.

---

## 10. Known Limitations

- **"Delivered" is a schedule status label, not proof of arrival:** `Delivered Orders` is derived from `delivery_status` (`Late delivery`, `Advance shipping`, `Shipping on time`). The dataset provides no carrier scan timestamps or customer delivery confirmation.
- **Simulated inventory & suppliers:** Because the DataCo schema omits stock ledgers, PO receipts, and supplier lead times, all `sim_*` metrics are synthetic (`seed = 42`) and cannot represent real-world stockouts, vendor reliability, or cost savings.
- **Demo default dataset:** Until `DataCoSupplyChainDataset.csv` is placed in `data/raw/`, outputs reflect synthetic demo records matching the DataCo schema.
- **Correlation vs causation:** Higher late-delivery share on express tiers (e.g., First Class) reflects tighter scheduled windows as well as route/carrier factors.
- **Pinned versions vs local Python:** `requirements.txt` pins Python 3.11-compatible versions for GitHub Actions CI reproducibility; local development ran on Python 3.14 without local MySQL Server or Power BI Desktop.

---

## 11. Repository Structure

```text
Supply-Chain-Inventory-Intelligence/
├── .github/workflows/ci.yml      # GitHub Actions CI (Python 3.11 + MySQL 8.4 service)
├── data/
│   ├── raw/                      # Local CSV (gitignored)
│   ├── processed/                # Cleaned & simulated CSVs/DB (gitignored)
│   └── README.md                 # Source instructions & data dictionary
├── notebooks/                    # 4 documented Jupyter notebooks
├── sql/                          # 01_schema.sql .. 06_supplier_analysis.sql
├── src/                          # Cleaning, simulation, MySQL loader, EDA & reconciliation
├── powerbi/                      # Build guide, DAX library, ER schema & mockup previews
├── reports/                      # DQ report, assumptions, insights, pitch & 10 EDA charts
├── tests/
│   ├── fixtures/                 # latin-1 DataCo fixture CSV
│   ├── test_pipeline.py          # 21 automated unit, KPI, schema, loader & fixture tests
│   └── test_mysql_integration.py # Live MySQL 8.4 idempotency & KPI parity tests
├── docker-compose.yml            # Local MySQL 8.4 container with healthcheck
├── requirements.txt              # Pinned core Python dependencies
├── requirements-mysql.txt        # Pinned optional MySQL loader dependencies
├── .env.example                  # Template for local MySQL env vars
├── LICENSE                       # MIT License (+ DataCo dataset licence notice)
└── README.md
```


---

## 12. Author, Licence & Credits

- **Author:** Aditya Kumar Sharma — [https://github.com/Adityakrsharma7910](https://github.com/Adityakrsharma7910)
- **Code Licence:** [MIT License](LICENSE) (covers original code, SQL, notebooks, and documentation only).
- **Dataset Licence:** The external **DataCo SMART Supply Chain for Big Data Analysis** dataset (Kaggle / Mendeley Data) is governed by its own licence — review before redistributing any real data files.
- Never commit `.env`, database credentials, or raw datasets.
