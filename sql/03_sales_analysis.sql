-- =============================================================================
-- 03_sales_analysis.sql — Sales, Revenue, Profit & Window Function Queries
-- Covers SQL Tasks #1–#5 and #8–#11 from the Project Guide (Queries Q01–Q10)
-- =============================================================================

USE supply_chain_intelligence;

-- Q01: Total revenue, net sales, total profit, and overall profit margin
-- Expected output: single summary row reconciling with Python & Power BI
SELECT
    ROUND(SUM(sales), 2)                                     AS total_gross_sales,
    ROUND(SUM(order_item_total), 2)                          AS total_net_sales,
    ROUND(SUM(profit), 2)                                    AS total_profit,
    ROUND(100.0 * SUM(profit) / NULLIF(SUM(sales), 0), 2)    AS profit_margin_pct
FROM fact_order_items;

-- Q02: Distinct orders vs order-item count (avoid double-counting orders!)
-- Expected output: single row showing average items per order
SELECT
    COUNT(DISTINCT order_id)                                     AS distinct_orders,
    COUNT(DISTINCT order_item_id)                                AS distinct_order_items,
    ROUND(1.0 * COUNT(DISTINCT order_item_id)
          / NULLIF(COUNT(DISTINCT order_id), 0), 2)              AS avg_items_per_order
FROM fact_order_items;

-- Q03: Top 10 products by gross revenue
-- Expected output: 10 rows ordered highest to lowest revenue
SELECT
    p.product_id,
    p.product_name,
    p.category_name,
    SUM(f.order_item_quantity) AS total_units,
    ROUND(SUM(f.sales), 2)     AS total_revenue,
    ROUND(SUM(f.profit), 2)    AS total_profit
FROM fact_order_items f
JOIN dim_product p ON p.product_id = f.product_id
GROUP BY p.product_id, p.product_name, p.category_name
ORDER BY total_revenue DESC
LIMIT 10;

-- Q04: Revenue and profit by category and order region
-- Expected output: category x region breakdown sorted by revenue
SELECT
    p.category_name,
    f.order_region,
    COUNT(DISTINCT f.order_id) AS distinct_orders,
    ROUND(SUM(f.sales), 2)     AS total_revenue,
    ROUND(SUM(f.profit), 2)    AS total_profit,
    ROUND(100.0 * SUM(f.profit) / NULLIF(SUM(f.sales), 0), 2) AS margin_pct
FROM fact_order_items f
JOIN dim_product p ON p.product_id = f.product_id
GROUP BY p.category_name, f.order_region
ORDER BY total_revenue DESC;

-- Q05: Monthly revenue & profit trend
-- Expected output: one row per calendar month with observed sales
SELECT
    DATE_FORMAT(order_date, '%Y-%m') AS order_month,
    COUNT(DISTINCT order_id)         AS distinct_orders,
    ROUND(SUM(sales), 2)             AS monthly_revenue,
    ROUND(SUM(profit), 2)            AS monthly_profit
FROM fact_order_items
GROUP BY DATE_FORMAT(order_date, '%Y-%m')
ORDER BY order_month;

-- Q06: Products in dim_product with zero sales (LEFT JOIN anti-pattern)
-- Expected output: 0 rows if every catalog product sold; lists unsold SKUs otherwise
SELECT
    p.product_id,
    p.product_name,
    p.category_name
FROM dim_product p
LEFT JOIN fact_order_items f ON f.product_id = p.product_id
WHERE f.order_item_id IS NULL;

-- Q07: Top 3 products within each category (CTE + DENSE_RANK)
-- Expected output: up to 3 highest-revenue products per category
WITH product_sales AS (
    SELECT
        p.category_name,
        p.product_id,
        p.product_name,
        ROUND(SUM(f.sales), 2) AS revenue
    FROM fact_order_items f
    JOIN dim_product p ON p.product_id = f.product_id
    GROUP BY p.category_name, p.product_id, p.product_name
),
ranked AS (
    SELECT
        *,
        DENSE_RANK() OVER (
            PARTITION BY category_name
            ORDER BY revenue DESC
        ) AS category_rank
    FROM product_sales
)
SELECT
    category_name,
    category_rank,
    product_id,
    product_name,
    revenue
FROM ranked
WHERE category_rank <= 3
ORDER BY category_name, category_rank;

-- Q08: Month-over-month revenue growth (CTE + LAG window function)
-- Expected output: monthly revenue, prior-month revenue, and MoM % change
WITH monthly AS (
    SELECT
        DATE_FORMAT(order_date, '%Y-%m-01') AS month_start,
        ROUND(SUM(sales), 2)                AS revenue
    FROM fact_order_items
    GROUP BY DATE_FORMAT(order_date, '%Y-%m-01')
),
comparison AS (
    SELECT
        month_start,
        revenue,
        LAG(revenue) OVER (ORDER BY month_start) AS previous_revenue
    FROM monthly
)
SELECT
    month_start,
    revenue,
    previous_revenue,
    ROUND(100.0 * (revenue - previous_revenue) / NULLIF(previous_revenue, 0), 2) AS mom_growth_pct
FROM comparison
ORDER BY month_start;

-- Q09: Cumulative (running) revenue total by month (SUM OVER)
-- Expected output: monthly revenue plus cumulative year-to-date running total
WITH monthly AS (
    SELECT
        DATE_FORMAT(order_date, '%Y-%m') AS order_month,
        YEAR(order_date)                 AS order_year,
        ROUND(SUM(sales), 2)             AS revenue
    FROM fact_order_items
    GROUP BY DATE_FORMAT(order_date, '%Y-%m'), YEAR(order_date)
)
SELECT
    order_month,
    revenue,
    ROUND(SUM(revenue) OVER (
        PARTITION BY order_year
        ORDER BY order_month
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ), 2) AS ytd_running_revenue
FROM monthly
ORDER BY order_month;

-- Q10: Discount band vs profit margin (diagnostic: does heavy discounting erode profit?)
-- Expected output: profit margin % across discount tiers
SELECT
    CASE
        WHEN order_item_discount_rate = 0 THEN '0% (No Discount)'
        WHEN order_item_discount_rate <= 0.10 THEN '1% - 10%'
        WHEN order_item_discount_rate <= 0.20 THEN '11% - 20%'
        ELSE '21%+'
    END AS discount_band,
    COUNT(*)                                                  AS order_items,
    ROUND(SUM(sales), 2)                                      AS gross_sales,
    ROUND(SUM(profit), 2)                                     AS total_profit,
    ROUND(100.0 * SUM(profit) / NULLIF(SUM(sales), 0), 2)     AS margin_pct
FROM fact_order_items
GROUP BY discount_band
ORDER BY discount_band;
