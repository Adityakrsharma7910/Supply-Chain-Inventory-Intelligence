-- =============================================================================
-- 05_inventory_analysis.sql — SIMULATED Inventory & Replenishment Analysis
-- IMPORTANT: ALL tables queried below (sim_*) contain SYNTHETIC SIMULATED DATA.
-- Covers SQL Tasks #12, #13, and #15 (Queries Q16–Q20).
-- =============================================================================

USE supply_chain_intelligence;

-- Q16: Latest simulated stock by product & warehouse (ROW_NUMBER window function)
-- Expected output: strictly ONE latest row per (product_id, warehouse_id)
WITH latest_ranked AS (
    SELECT
        i.date,
        i.product_id,
        p.product_name,
        i.warehouse_id,
        i.closing_stock,
        i.reorder_point,
        i.days_of_cover,
        i.inventory_value_assumed,
        i.stock_status,
        ROW_NUMBER() OVER (
            PARTITION BY i.product_id, i.warehouse_id
            ORDER BY i.date DESC
        ) AS rn
    FROM sim_inventory_daily i
    JOIN sim_products p ON p.product_id = i.product_id
)
SELECT
    date AS snapshot_date,
    product_id,
    product_name,
    warehouse_id,
    closing_stock,
    reorder_point,
    days_of_cover,
    inventory_value_assumed,
    stock_status
FROM latest_ranked
WHERE rn = 1
ORDER BY warehouse_id, days_of_cover ASC;

-- Q17: [SIMULATED] Products below reorder point on latest snapshot date
-- Note: reports both product-warehouse pairs AND distinct product counts!
SELECT
    COUNT(*)                                                                  AS pw_below_rop,
    COUNT(DISTINCT CASE WHEN closing_stock <= reorder_point THEN product_id END) AS distinct_products_below_rop,
    ROUND(SUM(inventory_value_assumed), 2)                                    AS below_rop_inv_value_assumed
FROM vw_sim_inventory_latest
WHERE closing_stock <= reorder_point;

-- Q18: [SIMULATED] Stock status summary & assumed inventory value by warehouse
-- Expected output: breakdown of Healthy / Excess / Below ROP / Critical / Stockout
SELECT
    warehouse_id,
    stock_status,
    COUNT(*)                               AS product_warehouse_pairs,
    SUM(closing_stock)                     AS total_closing_units,
    ROUND(SUM(inventory_value_assumed), 2) AS assumed_inventory_value
FROM vw_sim_inventory_latest
GROUP BY warehouse_id, stock_status
ORDER BY warehouse_id, assumed_inventory_value DESC;

-- Q19: [SIMULATED] Stockout frequency & unfulfilled units by product (full sim window)
-- Expected output: products ranked by simulated stockout days
SELECT
    i.product_id,
    p.product_name,
    p.category_name,
    COUNT(*)                                                    AS total_pw_days,
    SUM(i.stockout_flag)                                        AS stockout_events,
    ROUND(100.0 * SUM(i.stockout_flag) / NULLIF(COUNT(*), 0), 2) AS stockout_event_rate_pct,
    SUM(i.unfulfilled_demand)                                   AS unfulfilled_units,
    SUM(i.fulfilled_demand)                                     AS fulfilled_units
FROM sim_inventory_daily i
JOIN sim_products p ON p.product_id = i.product_id
GROUP BY i.product_id, p.product_name, p.category_name
ORDER BY stockout_events DESC, unfulfilled_units DESC;

-- Q20: [SIMULATED] Monthly stockout event trend
-- Expected output: simulated stockout count and unfulfilled demand per month
SELECT
    DATE_FORMAT(date, '%Y-%m') AS sim_month,
    SUM(stockout_flag)         AS simulated_stockout_events,
    SUM(unfulfilled_demand)    AS simulated_unfulfilled_units,
    SUM(demand)                AS allocated_demand_units
FROM sim_inventory_daily
GROUP BY DATE_FORMAT(date, '%Y-%m')
ORDER BY sim_month;
