# Power BI Manual QA Checklist

Complete this checklist inside **Power BI Desktop** after opening `powerbi/Supply_Chain_Dashboard.pbip`. Do **not** mark the dashboard "verified" until every box below passes.

## 1. Refresh & Data Model
- [ ] `DataFolderPath` parameter points to your local `data/processed` folder (or MySQL server if switching sources).
- [ ] **Refresh** completes with **zero errors** across all 11 tables (`10` CSV tables + `_Measures`).
- [ ] Row counts match `data/processed/data_quality_summary.json` and `simulation_summary.json`:
  - `FactOrderItems`: `4,556` (demo mode)
  - `FactDelivery`: `2,400` (demo mode)
  - `FactInventoryDaily`: `12,960` *(SIMULATED)*
  - `FactInventoryLatestSnapshot`: `72` *(SIMULATED)*
  - `FactPurchaseOrders`: `770` *(SIMULATED)*
- [ ] `DimDate` is marked as a **Date Table** on `date`.
- [ ] All **14** relationships in Model View are **active**, **one-to-many (`1:*`)**, and **single-direction** (no fact-to-fact joins or ambiguous paths).

## 2. DAX Validation
- [ ] No measures in `_Measures` show warning/error icons.
- [ ] Ran `powerbi/verification/validate_dax.dax` in Power BI DAX Query View (or DAX Studio).
- [ ] Exported output to `powerbi/verification/actual_kpis.csv`.
- [ ] Ran `python src/compare_powerbi_results.py` and confirmed **100% PASS** (`0 FAIL`, `0 MISSING`).

## 3. Report Pages & Visual Polish
- [ ] **Page 1 — Executive Overview [DEMO DATA]** loads cleanly with no errors or unexpected `(Blank)` cards.
- [ ] **Page 2 — Sales Analysis [DEMO DATA]** loads cleanly; Category/Region/Month charts respond to slicers.
- [ ] **Page 3 — Delivery Performance [DEMO DATA]** displays Late Delivery Rate using **delivered orders only** (`Shipping canceled` excluded).
- [ ] **Page 4 — Inventory Intelligence [SIMULATED]** displays a prominent **`SIMULATED DEMO DATA`** banner and uses `FactInventoryLatestSnapshot` (never summed across dates).
- [ ] **Page 5 — Supplier & Procurement [SIMULATED]** displays a prominent **`SIMULATED DEMO DATA`** banner.
- [ ] Slicers (Date, Region, Category, Shipping Mode) filter visuals without contradictory totals.
- [ ] Saved final workbook as `powerbi/Supply_Chain_Dashboard.pbix`.
- [ ] Exported live screenshots replacing the Matplotlib mockups in `powerbi/screenshots/`.
