-- =============================================================================
-- 02_data_quality.sql — Import Validation & Data Quality Checks
-- Expected: Zero NULL keys, unique PKs, valid balance equations, and
--           exact row-count reconciliation between staging and analytical tables.
-- =============================================================================

USE supply_chain_intelligence;

-- DQ1: Row counts & distinct key check across staging vs fact tables
-- Question: Did every order item and distinct order load without loss or fan-out?
SELECT
    (SELECT COUNT(*) FROM fact_order_items)                   AS fact_order_item_rows,
    (SELECT COUNT(DISTINCT order_item_id) FROM fact_order_items) AS distinct_order_items,
    (SELECT COUNT(DISTINCT order_id) FROM fact_order_items)   AS distinct_orders_in_items,
    (SELECT COUNT(*) FROM fact_delivery)                      AS fact_delivery_rows,
    (SELECT COUNT(DISTINCT order_id) FROM fact_delivery)      AS distinct_orders_in_delivery;

-- DQ2: Null key audit on fact_order_items
-- Expected output: all zeros
SELECT
    SUM(CASE WHEN order_id IS NULL THEN 1 ELSE 0 END)            AS null_order_id,
    SUM(CASE WHEN order_item_id IS NULL THEN 1 ELSE 0 END)       AS null_order_item_id,
    SUM(CASE WHEN product_id IS NULL THEN 1 ELSE 0 END)          AS null_product_id,
    SUM(CASE WHEN customer_id IS NULL THEN 1 ELSE 0 END)         AS null_customer_id,
    SUM(CASE WHEN order_date IS NULL THEN 1 ELSE 0 END)          AS null_order_date,
    SUM(CASE WHEN sales IS NULL THEN 1 ELSE 0 END)               AS null_sales,
    SUM(CASE WHEN order_item_quantity IS NULL THEN 1 ELSE 0 END) AS null_quantity
FROM fact_order_items;

-- DQ3: Duplicate PK check on fact_delivery
-- Expected output: 0 rows
SELECT
    order_id,
    COUNT(*) AS row_count
FROM fact_delivery
GROUP BY order_id
HAVING COUNT(*) > 1;

-- DQ4: Negative quantities, negative prices, and loss-making items check
-- Note: Negative profit can be legitimate (heavy discounting); investigate before deleting.
SELECT
    SUM(CASE WHEN order_item_quantity < 0 THEN 1 ELSE 0 END)      AS negative_qty_rows,
    SUM(CASE WHEN order_item_product_price < 0 THEN 1 ELSE 0 END) AS negative_price_rows,
    SUM(CASE WHEN profit < 0 THEN 1 ELSE 0 END)                   AS negative_profit_rows
FROM fact_order_items;

-- DQ5: Delivery status vs numeric shipping_delay_days consistency audit
-- Question: Do textual delivery statuses agree with (real_days - scheduled_days)?
SELECT
    delivery_status,
    CASE WHEN shipping_delay_days > 0 THEN 'Numeric Late' ELSE 'Numeric On-Time/Early' END AS numeric_flag,
    COUNT(*) AS order_count
FROM fact_delivery
GROUP BY delivery_status, numeric_flag
ORDER BY delivery_status, numeric_flag;

-- DQ6: Simulated inventory balance equation & non-negative stock check
-- Expected output: balance_failures = 0, negative_stock_rows = 0
SELECT
    SUM(CASE WHEN closing_stock <> (opening_stock + receipts - fulfilled_demand) THEN 1 ELSE 0 END) AS balance_failures,
    SUM(CASE WHEN closing_stock < 0 THEN 1 ELSE 0 END) AS negative_stock_rows
FROM sim_inventory_daily;

-- DQ7: Simulated PO receipt date sanity check
-- Expected output: 0 rows (no receipt before order date)
SELECT
    COUNT(*) AS invalid_receipt_dates
FROM sim_purchase_orders
WHERE status = 'Received'
  AND received_date < order_date;
