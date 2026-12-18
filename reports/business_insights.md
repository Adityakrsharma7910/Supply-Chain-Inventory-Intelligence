# Business Insights & Recommendations

> **Data Provenance Notice:**  
> Order, sales, profit, and delivery findings below are measured from **`sample_dataco_demo.csv`** (**SYNTHETIC DEMO DATA** matching the DataCo schema). Inventory, stockout, and supplier findings are explicitly labelled **`[SIMULATED]`** from `src/simulate_inventory.py` (`seed = 42`). When you swap in the real Kaggle `DataCoSupplyChainDataset.csv` and re-run `python src/run_pipeline.py`, refresh these findings from the new `reports/metrics_summary.json`.

---

## Insight 1 — Revenue Concentration & Top Categories *(Observed / Demo Orders)*

1. **Question:** Which product categories, regions, and SKUs drive revenue and profit?
2. **Evidence:** Total gross sales reached **$1,118,828.33** and total profit reached **$169,012.45** (**15.11%** overall margin) across **2,400 distinct orders** (**4,556 order items**, 2024-01-01 to 2025-12-31). **Camping & Hiking** led all categories at **$261,675.79** sales (**$39,861.77** profit). **West of USA** led regional profit (**$33,023.91**), while **North Africa** recorded the lowest (**$13,024.35**). The top SKU by revenue was *Field & Stream Sportsman 16 Gun Safe* (**$104,794.76**, 262 units), while *Hydro Flask 32oz Wide Mouth Bottle* led unit demand (**699 units**).
3. **Interpretation:** High-ticket SKUs anchor dollar revenue, whereas lower-priced high-velocity SKUs drive fulfilment touchpoints and warehouse picking volume.
4. **Limitation:** Unit product cost is not present in the source order schema; profit reflects source-reported line-item profit and cannot be decomposed into freight, warehousing, or return costs.
5. **Action:** Segment SKU planning into a dual lens — **value-based (revenue/profit)** for margin protection and **velocity-based (unit demand)** for replenishment and slotting.

---

## Insight 2 — Discounting Erosion of Line-Item Profit *(Observed / Demo Orders)*

1. **Question:** Is higher discounting associated with weaker or negative profitability?
2. **Evidence:** Total discounts summed to **$116,569.83** (~10.4% of gross sales). Line-item discount rate shows a clear negative correlation with profit (**r = -0.44**), and **334 order items** (~7.3% of all lines) generated negative profit.
3. **Interpretation:** Aggressive discounting compresses gross margin quickly and can push lower-margin items below breakeven.
4. **Limitation:** Correlation does not prove causation — discounts may be applied selectively to clear slow-moving items or win strategic orders.
5. **Action:** Audit the **11%–25%+ discount bands** using SQL query `Q10` (`sql/03_sales_analysis.sql`) and evaluate discount-approval guardrails for categories with thin margins.

---

## Insight 3 — Elevated Late Delivery Share in Faster Shipping Modes *(Observed / Demo Orders)*

1. **Question:** What share of **delivered** orders are late, what share of **total** orders are cancelled, and how do shipping modes and regions compare?
2. **Evidence:** At validated order grain (`fact_delivery`, **`2,400` total orders**: **`2,343` delivered**, **`57` cancelled**), **`1,289` orders** were marked `Late delivery` — a **55.01% late delivery rate** among delivered orders (on-time/advance share: **44.99%**, `1,054` orders) and a **2.38% cancellation rate** among all orders. Average actual shipping duration for delivered orders was **3.63 days**. By mode (*% of delivered orders*): **First Class = 89.50%** late (`2.44` vs `1.00` scheduled days; `2.91%` cancelled), **Second Class = 72.27%** (`3.39` vs `2.00` days; `2.18%` cancelled), **Same Day = 39.66%** (`0.51` vs `0.00` days; `1.69%` cancelled), and **Standard Class = 39.61%** (`4.35` vs `4.00` days; `2.34%` cancelled). Regionally, **Central America (60.32%)** and **Southeast Asia (60.31%)** posted the highest delivered late rates versus **West of USA (49.76%)**. Additionally, **3 rows** showed textual `delivery_status` disagreeing with numeric `shipping_delay_days`.
3. **Interpretation:** Express tiers miss tighter SLA promises far more often than Standard Class; excluding cancelled orders prevents understating the true late-delivery rate on fulfilled shipments.
4. **Limitation:** A shipping mode with higher late share is not automatically caused by poor carrier execution — SLA promises differ sharply by mode, and carrier/warehouse handoff timestamps are unavailable.
5. **Action:** Review SLA promise realism for First Class / Second Class, investigate cross-border bottlenecks in Central America and Southeast Asia, and audit source logging for the 3 status-vs-days discrepancies.

---

## Insight 4 — `[SIMULATED]` Inventory Replenishment Exposure *(Simulated Data Only)*

1. **Question:** Which simulated product–warehouse pairs sit below reorder point, in critical status, or in excess stock on the latest snapshot date?
2. **Evidence:** On **`2025-12-31`** (`72` product × warehouse rows, seed `42`, balance failures `0`), total closing stock stood at **368 units** valued at **$28,728.55** (assumed unit cost), averaging **29.01 days of cover**. Exactly **30 product–warehouse pairs** (**18 distinct products**) were **at or below ROP**, including **5 Critical** pairs and **5 Excess** pairs. Across the 180-day window, the simulation recorded **24 stockout events** (**29 unfulfilled units** out of 2,538 allocated demand units).
3. **Interpretation:** Even under daily stock reviews, clustering of demand spikes with multi-day supplier lead times drives periodic ROP breaches.
4. **Limitation:** **All inventory counts, unit costs, opening balances, and stockouts are synthetic simulations** — they cannot represent actual warehouse holdings or true lost-sales revenue.
5. **Action:** Prioritize safety-stock and review-cycle sensitivity testing on the 5 critical product–warehouse pairs and evaluate whether order-up-to targets (`28 days`) should be tuned for high-variance SKUs.

---

## Insight 5 — `[SIMULATED]` Supplier Lead-Time & Late Receipt Variability *(Simulated Data Only)*

1. **Question:** Which synthetic suppliers show longer assumed lead times or higher simulated late-receipt rates?
2. **Evidence:** Across **770 simulated POs** (**737 received**, **33 open**, **$201,029.54** total assumed PO value), the overall simulated late-receipt rate was **27.14%** (**200 late POs**). By synthetic supplier: **`SUP-005` Pacific Wave Goods (Simulated)** had the longest assumed lead time (**12 days**) and highest late receipt rate (**40.80%**, avg delay **+1.22 days**), followed by **`SUP-003` HarborLine Outdoor Co (Simulated)** (**10 days**, **38.39%** late). **`SUP-001` Apex Gear Supply (Simulated)** performed most reliably (**5 days**, **12.26%** late, avg delay **+0.06 days**).
3. **Interpretation:** Under the simulation assumptions, longer-lead-time suppliers compound both replenishment lag and delay variance, raising stockout exposure downstream.
4. **Limitation:** Supplier IDs, lead times, and late probabilities are **entirely synthetic** inputs — do not map them to real-world vendors.
5. **Action:** In a real deployment, replace synthetic `sim_suppliers` / `sim_purchase_orders` tables with ERP purchase-order receipt logs and benchmark buffer days against actual measured lead-time distributions.
