# Interview Preparation, Project Pitch & Resume Bullets

## 3–5 Minute Project Presentation Script

1. **Problem (30s):** Retail teams struggle to connect historical order demand, shipping delays, and inventory replenishment risk in one trustworthy reporting layer.
2. **Data Architecture (45s):** I strictly separated **two data streams** — historical/demo order & shipping records (`fact_order_items`, `fact_delivery`) and a clearly labelled **reproducible inventory & procurement simulation** (`sim_*` tables, fixed seed `42`). I never misrepresent simulated stockouts or supplier lead times as actual company results.
3. **Data Cleaning & SQL (60s):** In Python (`src/clean_data.py`), I audited duplicates, coerced invalid dates without silent drops, standardised inconsistent categories, checked delivery-status vs numeric-day disagreements, and enforced **order-level grain** (`fact_delivery`) so late-delivery rate always uses distinct orders. In SQL (`sql/`), I built the MySQL 8.4 star schema and **24 documented queries** using CTEs, `DENSE_RANK()`, `LAG()`, running totals, and `ROW_NUMBER()`.
4. **Inventory Simulation (60s):** In `src/simulate_inventory.py`, I constructed continuous zero-filled daily demand, computed ADD, simple-max safety stock, ROP, and days of cover, ran a 180-day daily simulation with purchase-order receipts and backorder-free unfulfilled demand, and validated the balance equation (`closing == opening + receipts - fulfilled`), non-negative stock, PO date sanity, and exact reproducibility hash.
5. **Power BI & Reconciliation (45s):** I designed a 5-page Power BI model (`powerbi/`) with a continuous `DimDate`, single-direction `1:*` star schema, `[SIM]`-prefixed latest-snapshot DAX measures, and prominent `SIMULATED` badges. All **16 core KPIs reconcile** between Python and SQL (`src/verify_reconciliation.py`).
6. **Insights & Limitations (30s):** I structured findings using *Question → Evidence → Interpretation → Limitation → Action* — highlighting discounting-margin pressure, express-mode late rates, and simulated ROP exposure while stating clearly what is observed vs simulated.

---

## Key Technical Q&A Prompts

### SQL
- **Why deduplicate `fact_delivery` to one row per `order_id`?** Because `fact_order_items` is at order-item grain (~1.9 items per order). Counting rows directly inflates order counts and biases late-delivery percentages toward multi-item orders.
- **`WHERE` vs `HAVING`?** `WHERE` filters raw rows before aggregation; `HAVING` filters grouped aggregates (e.g., `HAVING COUNT(DISTINCT order_id) >= 50` in `Q13`).
- **`RANK` vs `DENSE_RANK` vs `ROW_NUMBER` vs `LAG`?**
  - `DENSE_RANK()` ranks top 3 products per category without skipping numbers on ties (`Q07`).
  - `ROW_NUMBER()` picks strictly one latest snapshot per `(product_id, warehouse_id)` (`Q16`).
  - `LAG()` fetches prior-month revenue for MoM growth (`Q08`).
- **`LEFT JOIN` example?** Finding catalog products in `dim_product` with zero sales (`Q06`).

### Python
- **Why not blindly drop rows with missing values?** Dropping rows with missing `customer_city` or unparseable `shipping_date` would erase legitimate sales revenue. Optional descriptive nulls are labelled `'Unknown'`, and invalid dates are coerced to `NaT` and counted transparently.
- **How did you test simulation repeatability & accuracy?** Fixed NumPy seed `42`, asserted `closing_stock == opening_stock + receipts - fulfilled_demand` on every row, checked `closing_stock >= 0`, verified `received_date >= order_date`, and compared SHA-256 KPI fingerprints across two independent runs.

### Power BI / DAX
- **Why NOT sum `closing_stock` across dates?** Stock is a *semi-additive snapshot* measure. Summing daily closing stock over 180 days multiplies inventory by 180×! Use `FactInventoryLatestSnapshot` (one row per `product_id × warehouse_id`).
- **`SUM` vs `SUMX`?** `SUM` adds a single column; `SUMX` iterates row-by-row to compute `closing_stock * unit_cost_assumption` before summing (`[SIM] Inventory Value (Assumed Cost)`).
- **How did you reconcile DAX against SQL?** Compare `[Total Revenue]`, `[Total Profit]`, `[Distinct Orders]`, `[Late Delivery Rate]`, `[SIM] Inventory Value`, and `[SIM] Below ROP` side-by-side against `reconciliation_report.json` under matching filter context.

---

## Resume Bullet Templates (Use After Running on Real DataCo CSV)

**Supply Chain & Inventory Intelligence System | Python, SQL, MySQL, Power BI**
- Built an end-to-end analytics pipeline using Python, MySQL 8.4, and Power BI to analyse order-level sales, profitability, and delivery performance alongside a clearly labelled simulated inventory stream.
- Cleaned and modelled order-item data into a star schema with automated data-quality audits, strict order-grain delivery deduplication, and 24 documented SQL queries (CTEs, window functions, `LAG`, `DENSE_RANK`, `ROW_NUMBER`).
- Engineered a reproducible inventory & procurement simulation (`seed = 42`) incorporating continuous daily demand, safety stock, reorder points, days of cover, PO receipt delays, and automated balance-equation reconciliation.
- Designed a 5-page Power BI reporting specification and DAX measure library separating observed KPIs from latest-snapshot simulated inventory metrics, validated via 16/16 automated Python–SQL KPI reconciliation checks.

> **Integrity Rule:** Do **not** claim measured cost savings, real inventory reductions, or actual vendor improvements from simulated outputs.
