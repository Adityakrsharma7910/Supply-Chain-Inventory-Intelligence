# Supply Chain & Inventory Intelligence System

**Author:** Aditya Kumar Sharma · [GitHub](https://github.com/Adityakrsharma7910)

End-to-end supply chain analytics using **Python, SQL, MySQL 8.4, and Power BI** to analyse order-level sales, profitability, and delivery performance alongside a **clearly labelled, reproducible inventory & replenishment simulation**.

> **Important Provenance & Simulation Disclaimer**  
> 1. **Observed / Demo Order Stream:** Out of the box, this repository runs on a DataCo-schema-compatible **synthetic demo CSV** (`data/raw/sample_dataco_demo.csv`, auto-generated locally) so every script, SQL check, chart, and test runs immediately. Drop the real Kaggle **`DataCoSupplyChainDataset.csv`** into `data/raw/` and re-run `python src/run_pipeline.py` to switch automatically to the real historical dataset.  
> 2. **Simulated Inventory Stream:** Because the DataCo dataset contains no warehouse stock ledger, PO receipt log, or verified supplier lead-time history, all inventory, reorder point, stockout, purchase order, and supplier metrics (`sim_*` tables) are **synthetic simulations** (`random_seed = 42`). **Never describe simulated outcomes as actual company results.**

---


## 1. Business Objectives

| Area | Key Questions Answered |
| --- | --- |
| **Sales & Profitability** | Which products, categories, and regions drive revenue and profit? How does discounting affect margins? |
| **Delivery & Logistics** | What share of **distinct orders** are late? How do shipping modes and regions compare? |
| **Inventory (`SIMULATED`)** | Which product–warehouse pairs are below reorder point, critical, or in excess stock? How often do simulated stockouts occur? |
| **Suppliers (`SIMULATED`)** | Which synthetic suppliers have longer assumed lead times or higher simulated late-receipt rates? |

---

## 2. Architecture & Data Flow

```text
data/raw/ (DataCoSupplyChainDataset.csv OR sample_dataco_demo.csv)
   │
   ▼
src/clean_data.py ──────────► data/processed/dim_*.csv, fact_order_items.csv, fact_delivery.csv
   │                                         │
   ▼                                         ▼
src/simulate_inventory.py ──► data/processed/sim_*.csv (seed=42, validated balance equations)
                                             │
                       ┌─────────────────────┼─────────────────────┐
                       ▼                     ▼                     ▼
           MySQL 8.4 / SQLite       src/run_eda.py         Power BI Desktop
           (sql/01..06_*.sql)     (10 EDA charts +         (5-page star schema
           + reconciliation        5 dashboard previews)    + DAX library)
```

---

## 3. Repository Structure

```text
Supply-Chain-Inventory-Intelligence/
├── data/
│   ├── raw/                  # Local source CSV (gitignored)
│   ├── processed/            # Cleaned & simulated CSV extracts (gitignored)
│   └── README.md             # Source URLs, licence checklist & data dictionary
├── notebooks/
│   ├── 01_data_exploration.ipynb
│   ├── 02_data_cleaning.ipynb
│   ├── 03_sales_delivery_eda.ipynb
│   └── 04_inventory_simulation.ipynb
├── sql/
│   ├── 01_schema.sql         # MySQL 8.4 staging, dimensions, facts, sim_* & views
│   ├── 02_data_quality.sql   # Row-count, NULL, PK, status & balance audits
│   ├── 03_sales_analysis.sql # Q01–Q10 (CTEs, DENSE_RANK, LAG, running totals)
│   ├── 04_delivery_analysis.sql  # Q11–Q15 (distinct-order late delivery analysis)
│   ├── 05_inventory_analysis.sql # Q16–Q20 ([SIMULATED] ROW_NUMBER snapshot & stockouts)
│   └── 06_supplier_analysis.sql  # Q21–Q24 ([SIMULATED] supplier delays & PO pipeline)
├── src/
│   ├── generate_sample_data.py   # DataCo-schema synthetic demo generator
│   ├── clean_data.py             # Cleaning, QA audit & star-schema exporter
│   ├── simulate_inventory.py     # Reproducible inventory & PO simulation
│   ├── verify_reconciliation.py  # Local SQLite verification (16 KPI checks)
│   ├── load_to_mysql.py          # Optional MySQL 8.4 loader (uses .env; no secrets!)
│   ├── run_eda.py                # Generates 10 EDA charts + 5 dashboard previews
│   ├── build_notebooks.py        # Rebuilds the 4 Jupyter notebooks
│   └── run_pipeline.py           # One-command runner for all steps
├── powerbi/
│   ├── POWER_BI_BUILD_GUIDE.md   # Step-by-step instructions for Supply_Chain_Dashboard.pbix
│   ├── dax_measures.dax          # Complete DAX measure library ([SIM] separated)
│   ├── star_schema_model.md      # ER diagram, grain & modelling rules
│   └── screenshots/              # Reference preview images for all 5 pages
├── reports/
│   ├── figures/                  # 10 standalone EDA & simulation charts
│   ├── data_quality_report.md
│   ├── simulation_assumptions.md
│   ├── business_insights.md
│   └── interview_prep_and_pitch.md
├── tests/
│   └── test_pipeline.py          # Automated PK, balance, reconciliation & artifact tests
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

---

## 4. Key Measured Results (Latest Run: Demo Mode + Simulated Inventory)

| Metric | Value | Stream |
| --- | --- | --- |
| Rows before → after cleaning | `4,564` → `4,556` (`7` exact dups + `1` repeated `order_item_id` resolved) | Demo Orders |
| Distinct orders / order items | `2,400` / `4,556` (`2024-01-01` to `2025-12-31`) | Demo Orders |
| Gross sales / Total profit | `$1,118,828.33` / `$169,012.45` (`15.11%` margin) | Demo Orders |
| Late delivery rate (order grain) | `53.71%` (`1,289` late orders; avg `3.61` actual days) | Demo Orders |
| Simulated snapshot rows | `12,960` (`180` days × `24` products × `3` warehouses) | **SIMULATED** |
| Latest snapshot inventory value | `$28,728.55` (`368` closing units, assumed cost) | **SIMULATED** |
| Below ROP on latest snapshot | `30` product×warehouse pairs (`18` distinct products, `5` critical) | **SIMULATED** |
| Simulated POs / late receipt rate | `770` POs (`737` received) / `27.14%` late | **SIMULATED** |
| Balance equation failures | `0` (`repeatability hash: d1c7f94f783ebe08`) | QA Validation |
| Python ↔ SQLite KPI reconciliation | **16 / 16 passed** | QA Validation |

---

## 5. Dashboard Previews (5-Page Power BI Specification)

| Page 1 — Executive Overview | Page 2 — Inventory Intelligence (`SIMULATED`) |
| :---: | :---: |
| ![Executive Overview](powerbi/screenshots/01_executive_overview.png) | ![Inventory Intelligence](powerbi/screenshots/02_inventory_intelligence_simulated.png) |

| Page 3 — Sales & Profitability | Page 4 — Supplier Performance (`SIMULATED`) |
| :---: | :---: |
| ![Sales & Profitability](powerbi/screenshots/03_sales_profitability.png) | ![Supplier Performance](powerbi/screenshots/04_supplier_performance_simulated.png) |

| Page 5 — Delivery & Logistics |
| :---: |
| ![Delivery & Logistics](powerbi/screenshots/05_delivery_logistics.png) |

---

## 6. How to Reproduce

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. (Optional) Place the real DataCo CSV in data/raw/DataCoSupplyChainDataset.csv
#    If omitted, the pipeline auto-generates data/raw/sample_dataco_demo.csv.

# 3. Run the entire end-to-end pipeline
python src/run_pipeline.py

# 4. Run automated verification tests
python -m unittest discover -s tests -v

# 5. (Optional) Load into MySQL 8.4
#    Copy .env.example to .env, set MYSQL_* credentials, run sql/01_schema.sql, then:
python src/load_to_mysql.py
```

---

## 7. Author, Credits & Licence

- **Author:** Aditya Kumar Sharma — [https://github.com/Adityakrsharma7910](https://github.com/Adityakrsharma7910)
- Historical dataset design follows the public **DataCo SMART Supply Chain for Big Data Analysis** dataset (Kaggle / Mendeley Data). Check source licence before sharing any real data files.
- Never commit `.env`, database credentials, or raw datasets.
