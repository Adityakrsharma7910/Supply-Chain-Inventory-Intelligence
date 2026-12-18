# Power BI Desktop Build Guide (`Supply_Chain_Dashboard.pbip` → `.pbix`)

> **Honest Completion Status:**  
> This repository commits a **complete Power BI Project (PBIP) + TMDL semantic model** (`11` tables, `14` single-direction `1:*` relationships, `43` formatted DAX measures, `DataFolderPath` parameter, and a minimal 5-page report shell) plus a **52-row DAX verification kit**.  
> Power BI Desktop is **not available** in the automated environment, so **visual layout, live refresh, DAX verification execution, and `.pbix` saving must be completed manually** by you. Preview images in [`screenshots/`](screenshots/README.md) are **design previews (mockups), NOT live Power BI exports**.

---

## Step 1 — Generate the Processed CSVs
```bash
python src/run_pipeline.py
python src/export_expected_kpis.py
```

## Step 2 — Open the PBIP Project in Power BI Desktop
1. Ensure **Power BI Desktop** (latest release with PBIP/TMDL enabled under *Options → Preview features*) is installed.
2. Double-click **`powerbi/Supply_Chain_Dashboard.pbip`**.
3. Power BI Desktop loads the TMDL semantic model (`Supply_Chain_Dashboard.SemanticModel`) and the 5 pre-named pages (`Supply_Chain_Dashboard.Report`).

## Step 3 — Set the `DataFolderPath` Parameter & Refresh
1. Go to **Home → Transform data → Edit parameters**.
2. Set **`DataFolderPath`** to the full path of your local `data/processed` folder (without a trailing backslash). The committed default is the portable placeholder:  
   `C:\path\to\Supply-Chain-Inventory-Intelligence\data\processed`  
   *(Never commit your personal local machine path back into `expressions.tmdl`.)*
3. Click **OK**, then click **Refresh**.
4. Confirm all 11 tables load cleanly and row counts match `data/processed/data_quality_summary.json` and `simulation_summary.json`.
5. Open **Model View** and confirm all **14** relationships are active, `1:*`, and single-direction, and `DimDate` is marked as a **Date Table** on `date` (*Table tools → Mark as date table → date* if Power BI Desktop prompts you; `DimDate[month_name]` is already configured to sort by `month`).

## Step 4 — Build the Visuals on Each of the 5 Pre-Named Pages

*(Reference mockups — design previews only — live in [`screenshots/`](screenshots/README.md).)*

### Page 1 — Executive Overview [DEMO DATA]
- **Banner:** `DEMO DATA — Synthetic orders matching DataCo schema`
- **Cards:** `[Total Revenue]`, `[Total Profit]`, `[Profit Margin]`, `[Distinct Orders]`, `[Late Delivery Rate]`
- **Visuals:** Monthly Sales Trend (line), Revenue by Category (bar), Profit by Region (bar), Inventory Status snapshot using `[SIM] Available Stock` and `[SIM] Product-Warehouse Pairs Below ROP` (clearly tagged `SIMULATED DEMO DATA`)
- **Slicers:** `DimDate[year_month]`, `FactOrderItems[order_region]`, `DimProduct[category_name]`, `FactOrderItems[shipping_mode]`

### Page 2 — Sales Analysis [DEMO DATA]
- **Banner:** `DEMO DATA — Order-item grain`
- **Cards:** `[Total Revenue]`, `[Total Profit]`, `[Profit Margin]`, `[Total Discount Amount]`, `[Distinct Orders]`
- **Visuals:** Sales by Category (bar), Sales by Region (bar), Monthly Sales & Profit (line), Top Products by Revenue (bar), Discount Rate vs Profit (scatter)

### Page 3 — Delivery Performance [DEMO DATA]
- **Banner:** `DEMO DATA — Late Delivery Rate = Late Orders ÷ Delivered Orders (excludes Shipping canceled)`
- **Cards:** `[Delivered Orders]`, `[Late Orders]`, `[On-Time or Advance Share]`, `[Cancellation Rate]`, `[Avg Actual Shipping Days (Delivered)]`
- **Visuals:** Delivery Status Distribution (bar/donut), Late Delivery Rate by Shipping Mode (column), Late Delivery Rate by Region (bar), Monthly Delay Trend (line), Actual vs Scheduled Days (clustered column)

### Page 4 — Inventory Intelligence [SIMULATED]
- **Banner (keep visible when exported):** **`SIMULATED DEMO DATA — NOT ACTUAL WAREHOUSE STOCK`**
- **Cards:** `[SIM] Available Stock`, `[SIM] Inventory Value (Assumed Cost)`, `[SIM] Product-Warehouse Pairs Below ROP`, `[SIM] Critical or Stockout Pairs`, `[SIM] Avg Days of Cover`
- **Visuals:** Closing Stock vs Reorder Point (clustered bar), Stock Status by Category (stacked bar), Daily Closing Stock Movement (line), Monthly Simulated Stockout Events (line), Product × Warehouse detail table

### Page 5 — Supplier & Procurement [SIMULATED]
- **Banner (keep visible when exported):** **`SIMULATED DEMO DATA — SYNTHETIC SUPPLIERS & POs ONLY`**
- **Cards:** `[SIM] Total POs`, `[SIM] Supplier On-Time Rate`, `[SIM] Avg Assumed Lead Time`, `[SIM] Late Receipt Rate`, `[SIM] Total PO Value (Assumed Cost)`
- **Visuals:** Purchase Order Status (column), Supplier On-Time Rate by Supplier (bar), Assumed Lead Time by Supplier (bar), Simulated Receipt Delay (bar), Procurement Spend by Supplier (bar)

## Step 5 — Validate Every DAX Measure Against Python
1. Open **DAX query view** in Power BI Desktop (or connect **DAX Studio**).
2. Paste and run **`powerbi/verification/validate_dax.dax`**.
3. Export the result table to **`powerbi/verification/actual_kpis.csv`** (columns: `measure, filter_context, actual_value`).
4. Run:
   ```bash
   python src/compare_powerbi_results.py
   ```
5. Confirm **52 PASS, 0 FAIL, 0 MISSING** (tolerance `0.01`).

## Step 6 — Save as `.pbix` & Complete Checklist
1. Save the workbook as **`powerbi/Supply_Chain_Dashboard.pbix`** (*File → Save As*).
2. Export live screenshots replacing the design previews (mockups) in `powerbi/screenshots/`.
3. Tick every box in [`verification/CHECKLIST.md`](verification/CHECKLIST.md).
