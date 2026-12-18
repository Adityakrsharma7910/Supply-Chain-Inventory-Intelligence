# Data Quality Report

> **Provenance Notice:** This report reflects the most recent local pipeline run using **`sample_dataco_demo.csv`** (**SYNTHETIC DEMO DATA** matching the DataCo SMART Supply Chain schema). When you download `DataCoSupplyChainDataset.csv` into `data/raw/` and re-run `python src/run_pipeline.py`, inspect `data/processed/data_quality_summary.json` and update these figures with your real DataCo measurements.

## Measured Results Summary

| Metric | Measured Result |
| --- | --- |
| Source filename | `sample_dataco_demo.csv` (synthetic demo) |
| File encoding used | `utf-8` |
| Rows before cleaning | `4,564` |
| Rows after cleaning | `4,556` |
| Source columns | `37` |
| Cleaned columns (with derived fields) | `46` |
| Exact duplicate rows removed | `7` |
| Repeated `order_item_id` resolved after exact-dup removal | `1` |
| `category_name` unique values before → after standardisation | `17` → `6` |
| Missing values in key columns | `0` across all 9 key columns (`order_id`, `order_item_id`, `product_card_id`, `customer_id`, `order_date`, `sales`, `order_item_quantity`, `delivery_status`, `shipping_mode`) |
| Missing values in optional columns before imputation | `customer_city`: `11` |
| Invalid dates coerced to `NaT` | `order_date`: `0`, `shipping_date`: `2` |
| Negative quantity / negative price rows | `0` / `0` |
| Negative profit rows (retained for margin analysis) | `334` |
| `delivery_status` vs numeric `shipping_delay_days` disagreements | `3` (flagged, not overwritten) |
| Distinct orders (`order_id`) | `2,400` |
| Distinct order items (`order_item_id`) | `4,556` |
| Distinct products / customers | `24` / `300` |
| Observed date span | `2024-01-01` to `2025-12-31` (`731` calendar days) |

## Cleaning Decisions & Rationale

1. **Standardised column names to `snake_case`** and coalesced known DataCo aliases (`order_date_dateorders` → `order_date`, `shipping_date_dateorders` → `shipping_date`, `benefit_per_order` → `order_profit_per_order`).
2. **Removed 7 exact duplicate rows** and resolved **1 non-exact repeated `order_item_id`** (created when category casing differed on a duplicated record) so `fact_order_items` strictly satisfies `PRIMARY KEY (order_item_id)`.
3. **Standardised text whitespace & casing** without altering valid values — `category_name` collapsed from 17 inconsistent variants back to 6 clean categories.
4. **Parsed timestamps with `errors='coerce'`** rather than deleting rows — preserving revenue integrity while transparently counting the `2` unparseable `shipping_date` strings.
5. **Imputed missing optional `customer_city` values as `'Unknown'`** rather than dropping valid orders.
6. **Retained all 334 negative-profit line items**, because negative profit often reflects legitimate heavy discounting rather than bad data.
7. **Flagged 3 disagreements** between textual `delivery_status` and numeric `shipping_delay_days` for analyst investigation instead of silently overwriting source records.
8. **Enforced strict order-level grain in `fact_delivery`** (`2,400` rows, one per unique `order_id`) using a documented `MAX` aggregation rule so late delivery rate always uses distinct orders in both numerator and denominator.
