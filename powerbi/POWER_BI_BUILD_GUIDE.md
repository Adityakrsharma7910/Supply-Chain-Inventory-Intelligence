# Power BI Desktop Build Guide (`Supply_Chain_Dashboard.pbix`)

> **Completion Status — Honest Note:**  
> Power BI Desktop (`PBIDesktop.exe`) is **not installed** in this execution environment, and `.pbix` is a proprietary binary format that cannot be safely generated via script. **No fake `.pbix` file has been created.**  
> Everything needed to build the real interactive dashboard in ~20–30 minutes is ready here:
> - Import-ready CSVs in `data/processed/` (after running `python src/run_pipeline.py`) or MySQL 8.4 tables (`sql/01_schema.sql` + `src/load_to_mysql.py`)
> - Corrected, validated DAX measures in [`dax_measures.dax`](dax_measures.dax)
> - Star-schema ER diagram & grain rules in [`star_schema_model.md`](star_schema_model.md)
> - **Mockup / design previews (NOT live Power BI exports):** see [`screenshots/README.md`](screenshots/README.md) and [`screenshots/`](screenshots/)

---

## Step 1 — Load Data & Build the Model

1. Open **Power BI Desktop**.
2. Choose **Get Data → Text/CSV** (from `data/processed/`) or **MySQL database** (`supply_chain_intelligence`).
3. Import these 10 tables and rename cleanly:
   - `dim_date.csv` → `DimDate` (**mark as Date Table** on `date`)
   - `dim_product.csv` → `DimProduct`
   - `dim_customer.csv` → `DimCustomer`
   - `fact_order_items.csv` → `FactOrderItems`
   - `fact_delivery.csv` → `FactDelivery`
   - `sim_suppliers.csv` → `DimSupplier` *(SIMULATED DEMO DATA)*
   - `sim_warehouses.csv` → `DimWarehouse` *(SIMULATED DEMO DATA)*
   - `sim_inventory_daily.csv` → `FactInventoryDaily` *(SIMULATED DEMO DATA)*
   - `sim_inventory_latest_snapshot.csv` → `FactInventoryLatestSnapshot` *(SIMULATED DEMO DATA)*
   - `sim_purchase_orders.csv` → `FactPurchaseOrders` *(SIMULATED DEMO DATA)*
4. Create single-direction one-to-many (`1:*`) relationships per [`star_schema_model.md`](star_schema_model.md). Never join two fact tables directly.
5. Create a blank `_Measures` table and paste every measure from [`dax_measures.dax`](dax_measures.dax).
6. **Reconcile before polishing:** drop `[Total Revenue]`, `[Total Profit]`, `[Total Orders (Delivery)]`, `[Delivered Orders]`, `[Cancelled Orders]`, `[Late Delivery Rate]`, `[Cancellation Rate]`, `[On-Time or Advance Share]`, `[SIM] Inventory Value (Assumed Cost)`, and `[SIM] Product-Warehouse Pairs Below ROP` into a plain Table visual and verify they match `data/processed/reconciliation_report.json`.

---

## Step 2 — Build the 5 Dashboard Pages

### Page 1 — Executive Overview
- **Cards:** `[Total Revenue]` (Total Sales), `[Total Profit]`, `[Profit Margin]`, `[Distinct Orders]` (Total Orders), `[Late Delivery Rate]` *(Late ÷ Delivered)*
- **Visuals:** Monthly Sales Trend (line), Revenue by Category (bar), Profit by Region (bar), Inventory Status snapshot using `[SIM] Available Stock` / `[SIM] Product-Warehouse Pairs Below ROP` (clearly tagged `SIMULATED DEMO DATA`)
- **Slicers:** Date (`DimDate[year_month]`), Region, Category, Shipping Mode

### Page 2 — Sales Analysis
- **Cards:** `[Total Revenue]`, `[Total Profit]`, `[Profit Margin]`, `[Total Discount Amount]`, `[Distinct Orders]`
- **Visuals:** Sales by Category (bar), Sales by Region (bar/map), Monthly Sales & Profit (line), Top Products by Revenue (bar), Discount Rate vs Profit (scatter)

### Page 3 — Delivery Performance
- **Banner:** `Note: Late Delivery Rate = Late Orders ÷ Delivered Orders (excludes Shipping canceled)`
- **Cards:** `[Late Orders]`, `[Delivered Orders]`, `[On-Time or Advance Share]`, `[Cancellation Rate]`, `[Avg Actual Shipping Days (Delivered)]`
- **Visuals:** Delivery Status Distribution (bar/donut), Late Delivery Rate by Shipping Mode (column), Late Delivery Rate by Region (bar), Monthly Delay Trend (line), Actual vs Scheduled Days (clustered column)

### Page 4 — Inventory Intelligence *(Banner: `SIMULATED DEMO DATA`)*
- **Banner (must stay visible when exported):** **`SIMULATED DEMO DATA — NOT ACTUAL WAREHOUSE STOCK`**
- **Cards:** `[SIM] Available Stock` (Closing Stock), `[SIM] Inventory Value (Assumed Cost)`, `[SIM] Product-Warehouse Pairs Below ROP`, `[SIM] Critical or Stockout Pairs`, `[SIM] Avg Days of Cover`
- **Visuals:** Closing Stock vs Reorder Point (clustered bar), Stock Status by Category (stacked bar), Daily Closing Stock Movement (line), Monthly Simulated Stockout Events (line)
- **Table:** Product, Warehouse, Closing Stock, Reorder Point, Days of Cover, Stock Status

### Page 5 — Supplier & Procurement *(Banner: `SIMULATED DEMO DATA`)*
- **Banner (must stay visible when exported):** **`SIMULATED DEMO DATA — SYNTHETIC SUPPLIERS & POs ONLY`**
- **Cards:** `[SIM] Total POs`, `[SIM] Supplier On-Time Rate`, `[SIM] Avg Assumed Lead Time`, `[SIM] Late Receipt Rate`, `[SIM] Total PO Value (Assumed Cost)`
- **Visuals:** Purchase Order Status (column), Supplier On-Time Rate by Supplier (bar), Assumed Lead Time by Supplier (bar), Simulated Receipt Delay (bar), Procurement Spend by Supplier (bar)

---

## Step 3 — Save & Manual Completion Checklist (Power BI Desktop)

Because `.pbix` is a proprietary binary file edited inside Windows Power BI Desktop, **these steps must be completed manually by you**:

- [ ] Run `python src/run_pipeline.py` (using real DataCo CSV or demo CSV) to refresh `data/processed/*.csv`.
- [ ] Import all 10 tables into Power BI Desktop (or connect to MySQL 8.4 after running `sql/01_schema.sql` and `src/load_to_mysql.py`).
- [ ] Mark `DimDate` as a Date Table (`date` column) and build single-direction `1:*` relationships per [`star_schema_model.md`](star_schema_model.md).
- [ ] Create `_Measures` and paste all measures verbatim from [`dax_measures.dax`](dax_measures.dax).
- [ ] Verify KPI table matches `data/processed/reconciliation_report.json` (`Total Revenue`, `Total Profit`, `Delivered Orders`, `Cancelled Orders`, `Late Delivery Rate`, `Cancellation Rate`, `On-Time or Advance Share`, `[SIM] Inventory Value (Assumed Cost)`, `[SIM] Product-Warehouse Pairs Below ROP`).
- [ ] Build Pages 1–5 and keep **`SIMULATED DEMO DATA`** banners visible on Pages 4 and 5 (and any simulated card on Page 1).
- [ ] Save the finished workbook as `powerbi/Supply_Chain_Dashboard.pbix`.
- [ ] Export real screenshots to replace the Matplotlib mockups in `powerbi/screenshots/`.
