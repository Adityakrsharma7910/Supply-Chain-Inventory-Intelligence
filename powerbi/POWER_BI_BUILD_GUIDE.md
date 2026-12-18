# Power BI Desktop Build Guide (`Supply_Chain_Dashboard.pbix`)

> **Why is there no binary `.pbix` committed?**  
> `.pbix` is a proprietary Power BI Desktop binary created interactively in Windows Power BI Desktop. Rather than committing a broken/empty placeholder, this folder gives you:
> - Ready-to-import star-schema CSV tables in `data/processed/` (or MySQL tables via `sql/01_schema.sql` + `src/load_to_mysql.py`)
> - Validated DAX measures in [`dax_measures.dax`](dax_measures.dax)
> - Exact schema & grain rules in [`star_schema_model.md`](star_schema_model.md)
> - Visual design reference PNGs for all 5 pages in [`screenshots/`](screenshots/)

---

## Step 1 — Load Data & Build the Model

1. Open **Power BI Desktop**.
2. Choose **Get Data → Text/CSV** (or **MySQL database** pointing to `supply_chain_intelligence`).
3. Import these 10 tables from `data/processed/` and rename cleanly:
   - `dim_date.csv` → `DimDate`
   - `dim_product.csv` → `DimProduct`
   - `dim_customer.csv` → `DimCustomer`
   - `fact_order_items.csv` → `FactOrderItems`
   - `fact_delivery.csv` → `FactDelivery`
   - `sim_suppliers.csv` → `DimSupplier`
   - `sim_warehouses.csv` → `DimWarehouse`
   - `sim_inventory_daily.csv` → `FactInventoryDaily`
   - `sim_inventory_latest_snapshot.csv` → `FactInventoryLatestSnapshot`
   - `sim_purchase_orders.csv` → `FactPurchaseOrders`
4. Mark `DimDate` as a **Date Table** (`Table tools → Mark as date table → date`).
5. Create the one-to-many relationships shown in [`star_schema_model.md`](star_schema_model.md).
6. Add a blank table `_Measures` and paste all measures from [`dax_measures.dax`](dax_measures.dax), organised into the 4 display folders.
7. Before designing visuals, drop `[Total Revenue]`, `[Total Profit]`, `[Distinct Orders]`, `[Late Delivery Rate]`, `[SIM] Inventory Value (Assumed Cost)`, and `[SIM] Product-Warehouse Pairs Below ROP` into a plain Table visual and confirm they match `data/processed/reconciliation_report.json`!

---

## Step 2 — Build the 5 Dashboard Pages

### Page 1 — Executive Overview
- **Preview:** `screenshots/01_executive_overview.png`
- **Cards:** `[Total Revenue]`, `[Total Profit]`, `[Distinct Orders]`, `[Late Delivery Rate]`, `[SIM] Inventory Value (Assumed Cost)`, `[SIM] Product-Warehouse Pairs Below ROP`
- **Charts:** Monthly Revenue (line), Revenue by Category (horizontal bar), Profit by Region (horizontal bar), Inventory Status (column — labelled `SIMULATED`)
- **Slicers:** `DimDate[year_month]`, `FactOrderItems[order_region]`, `DimProduct[category_name]`, `FactOrderItems[shipping_mode]`

### Page 2 — Inventory Intelligence (`SIMULATED INVENTORY` banner!)
- **Preview:** `screenshots/02_inventory_intelligence_simulated.png`
- **Prominent header badge:** **`SIMULATED INVENTORY — DO NOT TREAT AS ACTUAL WAREHOUSE STOCK`**
- **Cards:** `[SIM] Available Stock`, `[SIM] Inventory Value (Assumed Cost)`, `[SIM] Product-Warehouse Pairs Below ROP`, `[SIM] Critical or Stockout Pairs`, `[SIM] Avg Days of Cover`
- **Charts:** Closing Stock vs ROP (clustered bar), Stock Status by Category (stacked bar), Daily Closing Stock Movement (line), Monthly Simulated Stockout Events (line)
- **Detail Table:** `product_name`, `warehouse_id`, `closing_stock`, `reorder_point`, `days_of_cover`, `stock_status`

### Page 3 — Sales & Profitability
- **Preview:** `screenshots/03_sales_profitability.png`
- **Cards:** `[Total Revenue]`, `[Total Profit]`, `[Profit Margin]`, `[Distinct Orders]`, `[Total Discount Amount]`
- **Charts:** Monthly Sales vs Profit (line), Top Products by Revenue (bar), Category Revenue (bar), Discount Rate vs Profit (scatter)

### Page 4 — Supplier Performance (`SIMULATED SUPPLIERS` banner!)
- **Preview:** `screenshots/04_supplier_performance_simulated.png`
- **Prominent header badge:** **`SIMULATED SUPPLIERS & POs ONLY`**
- **Cards:** `[SIM] Synthetic Suppliers`, `[SIM] Total POs`, `[SIM] Avg Assumed Lead Time`, `[SIM] Late Receipt Rate`
- **Charts:** Assumed Lead Time by Supplier (bar), Simulated PO Status (column), Simulated Avg Receipt Delay (bar), Simulated PO Value by Supplier (bar)

### Page 5 — Delivery & Logistics
- **Preview:** `screenshots/05_delivery_logistics.png`
- **Cards:** `[Delivery Orders]`, `[Late Orders]`, `[On-Time or Advance Share]`, `[Avg Actual Shipping Days]`
- **Charts:** Late Delivery Rate by Shipping Mode (column), Late Delivery Rate by Region (bar), Monthly Avg Shipping Delay Trend (line), Actual vs Scheduled Shipping Duration (clustered column)

---

## Step 3 — Save & Capture Real Screenshots

Save the file as `powerbi/Supply_Chain_Dashboard.pbix`, verify every page passes the **Dashboard Design Checklist** (consistent fonts, clear currency labels, visible simulation badges when exported, no contradictory slicers), and replace the preview PNGs in `powerbi/screenshots/` with your actual Power BI Desktop screenshots if desired.
