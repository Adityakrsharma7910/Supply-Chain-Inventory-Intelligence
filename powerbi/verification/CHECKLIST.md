# Power BI Manual QA Checklist

Complete this checklist inside **Power BI Desktop** before claiming the dashboard is complete or verified.

- [ ] PBIP opens successfully (`powerbi/Supply_Chain_Dashboard.pbip`).
- [ ] `DataFolderPath` configured to your local `data/processed` folder (personal path **not** committed).
- [ ] All data tables refresh successfully with zero errors.
- [ ] Row counts match processed CSVs (`FactOrderItems=4,556`, `FactDelivery=2,400`, `FactInventoryDaily=12,960`, `FactInventoryLatestSnapshot=72`, `FactPurchaseOrders=770` in demo mode).
- [ ] Relationships are active (`14` single-direction `1:*`, zero fact-to-fact joins).
- [ ] `DimDate` is marked correctly as a Date Table on `date` (`month_name` sorted by `month`).
- [ ] All five pages load cleanly (`Executive Overview`, `Sales Analysis`, `Delivery Performance`, `Inventory Intelligence [SIMULATED]`, `Supplier & Procurement [SIMULATED]`).
- [ ] Slicers (Date, Region, Category, Shipping Mode) work correctly without contradictory totals.
- [ ] Simulated pages (Pages 4 & 5, plus any simulated KPI card on Page 1) are clearly labelled **`SIMULATED DEMO DATA`**.
- [ ] No DAX measure errors or unexpected `(Blank)` cards.
- [ ] Actual KPI export generated (`powerbi/verification/actual_kpis.csv` from `validate_dax.dax`).
- [ ] Python comparison reports **100% PASS** (`python src/compare_powerbi_results.py` → `0 FAIL, 0 MISSING, 0 UNEXPECTED, 0 DUPLICATE, 0 INVALID`).
- [ ] Final `.pbix` saved (`powerbi/Supply_Chain_Dashboard.pbix`).
- [ ] Genuine screenshots committed (replacing Matplotlib mockups in `powerbi/screenshots/`).
