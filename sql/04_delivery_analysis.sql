-- =============================================================================
-- 04_delivery_analysis.sql — Order-Grain Delivery & Logistics Analysis
-- Uses fact_delivery (verified ONE row per order_id) to prevent line-item bias.
-- Covers SQL Tasks #6–#7 plus logistics deep-dives (Queries Q11–Q15).
-- =============================================================================

USE supply_chain_intelligence;

-- Q11: Overall delivery status breakdown (distinct orders)
-- Expected output: order count and % share per delivery status
SELECT
    delivery_status,
    COUNT(DISTINCT order_id) AS distinct_orders,
    ROUND(100.0 * COUNT(DISTINCT order_id)
          / SUM(COUNT(DISTINCT order_id)) OVER (), 2) AS share_pct
FROM fact_delivery
GROUP BY delivery_status
ORDER BY distinct_orders DESC;

-- Q12: Late delivery rate by shipping mode (conditional aggregation)
-- Expected output: distinct orders, late orders, late %, actual vs scheduled avg days
SELECT
    shipping_mode,
    COUNT(DISTINCT order_id) AS total_orders,
    COUNT(DISTINCT CASE WHEN is_late = 1 THEN order_id END) AS late_orders,
    ROUND(100.0 * COUNT(DISTINCT CASE WHEN is_late = 1 THEN order_id END)
          / NULLIF(COUNT(DISTINCT order_id), 0), 2) AS late_delivery_pct,
    ROUND(AVG(days_for_shipment_scheduled), 2) AS avg_scheduled_days,
    ROUND(AVG(days_for_shipping_real), 2)      AS avg_actual_days,
    ROUND(AVG(shipping_delay_days), 2)         AS avg_delay_days
FROM fact_delivery
GROUP BY shipping_mode
ORDER BY late_delivery_pct DESC;

-- Q13: Regions with the highest late delivery rate (JOIN with dim_customer)
-- Expected output: regions ranked by late delivery %
SELECT
    d.order_region,
    c.market,
    COUNT(DISTINCT d.order_id) AS total_orders,
    COUNT(DISTINCT CASE WHEN d.is_late = 1 THEN d.order_id END) AS late_orders,
    ROUND(100.0 * COUNT(DISTINCT CASE WHEN d.is_late = 1 THEN d.order_id END)
          / NULLIF(COUNT(DISTINCT d.order_id), 0), 2) AS late_delivery_pct,
    ROUND(AVG(d.shipping_delay_days), 2) AS avg_delay_days
FROM fact_delivery d
JOIN dim_customer c ON c.customer_id = d.customer_id
GROUP BY d.order_region, c.market
HAVING COUNT(DISTINCT d.order_id) >= 50
ORDER BY late_delivery_pct DESC;

-- Q14: Monthly delivery delay trend
-- Expected output: monthly late rate % and average shipping delay days
SELECT
    DATE_FORMAT(order_date, '%Y-%m') AS order_month,
    COUNT(DISTINCT order_id)         AS total_orders,
    ROUND(100.0 * SUM(is_late) / NULLIF(COUNT(*), 0), 2) AS late_delivery_pct,
    ROUND(AVG(shipping_delay_days), 2) AS avg_delay_days
FROM fact_delivery
GROUP BY DATE_FORMAT(order_date, '%Y-%m')
ORDER BY order_month;

-- Q15: High-value late orders (JOIN fact_delivery to aggregated order value)
-- Question: Which regions carry the most revenue exposure on late deliveries?
WITH order_revenue AS (
    SELECT
        order_id,
        SUM(sales) AS order_sales
    FROM fact_order_items
    GROUP BY order_id
)
SELECT
    d.order_region,
    COUNT(DISTINCT CASE WHEN d.is_late = 1 THEN d.order_id END) AS late_orders,
    ROUND(SUM(CASE WHEN d.is_late = 1 THEN r.order_sales ELSE 0 END), 2) AS late_order_revenue,
    ROUND(SUM(r.order_sales), 2) AS total_region_revenue,
    ROUND(100.0 * SUM(CASE WHEN d.is_late = 1 THEN r.order_sales ELSE 0 END)
          / NULLIF(SUM(r.order_sales), 0), 2) AS revenue_at_late_risk_pct
FROM fact_delivery d
JOIN order_revenue r ON r.order_id = d.order_id
GROUP BY d.order_region
ORDER BY late_order_revenue DESC;
