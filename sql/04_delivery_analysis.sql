-- =============================================================================
-- 04_delivery_analysis.sql — Order-Grain Delivery & Logistics Analysis
-- Uses fact_delivery (verified ONE row per order_id) to prevent line-item bias.
--
-- Standardized Business KPI Definitions:
--   Delivered Orders        = Late delivery + Advance shipping + Shipping on time
--   Cancelled Orders        = Shipping canceled (excluded from delivered denominator!)
--   Late Delivery Rate (%)  = Late Orders / Delivered Orders * 100
--   Cancellation Rate (%)   = Cancelled Orders / Total Orders * 100
--   On-Time / Advance (%)   = (Shipping on time + Advance shipping) / Delivered Orders * 100
-- =============================================================================

USE supply_chain_intelligence;

-- Q11: Overall delivery status breakdown (distinct orders)
-- Expected output: order count and % share of all orders per delivery status
SELECT
    delivery_status,
    COUNT(DISTINCT order_id) AS distinct_orders,
    ROUND(100.0 * COUNT(DISTINCT order_id)
          / NULLIF(SUM(COUNT(DISTINCT order_id)) OVER (), 0), 2) AS share_of_total_orders_pct
FROM fact_delivery
GROUP BY delivery_status
ORDER BY distinct_orders DESC;

-- Q12: Delivery performance by shipping mode (excludes cancelled orders from late rate!)
-- Expected output: total, delivered, cancelled, late, on-time/advance, and % KPIs per mode
SELECT
    shipping_mode,
    COUNT(DISTINCT order_id) AS total_orders,
    COUNT(DISTINCT CASE WHEN is_delivered = 1 THEN order_id END) AS delivered_orders,
    COUNT(DISTINCT CASE WHEN is_canceled = 1 THEN order_id END)  AS canceled_orders,
    COUNT(DISTINCT CASE WHEN is_late = 1 THEN order_id END)      AS late_orders,
    COUNT(DISTINCT CASE WHEN LOWER(COALESCE(delivery_status, '')) = 'shipping on time' THEN order_id END) AS on_time_orders,
    COUNT(DISTINCT CASE WHEN LOWER(COALESCE(delivery_status, '')) = 'advance shipping' THEN order_id END) AS advance_orders,
    COUNT(DISTINCT CASE WHEN is_on_time_or_advance = 1 THEN order_id END) AS on_time_or_advance_orders,
    ROUND(
        100.0 * COUNT(DISTINCT CASE WHEN is_late = 1 THEN order_id END)
        / NULLIF(COUNT(DISTINCT CASE WHEN is_delivered = 1 THEN order_id END), 0),
        2
    ) AS late_delivery_pct,
    ROUND(
        100.0 * COUNT(DISTINCT CASE WHEN is_on_time_or_advance = 1 THEN order_id END)
        / NULLIF(COUNT(DISTINCT CASE WHEN is_delivered = 1 THEN order_id END), 0),
        2
    ) AS on_time_or_advance_pct,
    ROUND(
        100.0 * COUNT(DISTINCT CASE WHEN is_canceled = 1 THEN order_id END)
        / NULLIF(COUNT(DISTINCT order_id), 0),
        2
    ) AS cancellation_rate_pct,
    ROUND(AVG(CASE WHEN is_delivered = 1 THEN days_for_shipment_scheduled END), 2) AS avg_scheduled_days,
    ROUND(AVG(CASE WHEN is_delivered = 1 THEN days_for_shipping_real END), 2)      AS avg_actual_days,
    ROUND(AVG(CASE WHEN is_delivered = 1 THEN shipping_delay_days END), 2)         AS avg_delay_days
FROM fact_delivery
GROUP BY shipping_mode
ORDER BY late_delivery_pct DESC;

-- Q13: Regions with the highest late delivery rate (JOIN with dim_customer)
-- Expected output: regions ranked by late delivery % among delivered orders
SELECT
    d.order_region,
    c.market,
    COUNT(DISTINCT d.order_id) AS total_orders,
    COUNT(DISTINCT CASE WHEN d.is_delivered = 1 THEN d.order_id END) AS delivered_orders,
    COUNT(DISTINCT CASE WHEN d.is_canceled = 1 THEN d.order_id END)  AS canceled_orders,
    COUNT(DISTINCT CASE WHEN d.is_late = 1 THEN d.order_id END)      AS late_orders,
    ROUND(
        100.0 * COUNT(DISTINCT CASE WHEN d.is_late = 1 THEN d.order_id END)
        / NULLIF(COUNT(DISTINCT CASE WHEN d.is_delivered = 1 THEN d.order_id END), 0),
        2
    ) AS late_delivery_pct,
    ROUND(
        100.0 * COUNT(DISTINCT CASE WHEN d.is_canceled = 1 THEN d.order_id END)
        / NULLIF(COUNT(DISTINCT d.order_id), 0),
        2
    ) AS cancellation_rate_pct,
    ROUND(AVG(CASE WHEN d.is_delivered = 1 THEN d.shipping_delay_days END), 2) AS avg_delay_days
FROM fact_delivery d
JOIN dim_customer c ON c.customer_id = d.customer_id
GROUP BY d.order_region, c.market
HAVING COUNT(DISTINCT CASE WHEN d.is_delivered = 1 THEN d.order_id END) >= 50
ORDER BY late_delivery_pct DESC;

-- Q14: Monthly delivery delay & cancellation trend
-- Expected output: monthly late rate % (delivered denominator) and cancellation rate % (total denominator)
SELECT
    DATE_FORMAT(order_date, '%Y-%m') AS order_month,
    COUNT(DISTINCT order_id) AS total_orders,
    COUNT(DISTINCT CASE WHEN is_delivered = 1 THEN order_id END) AS delivered_orders,
    COUNT(DISTINCT CASE WHEN is_canceled = 1 THEN order_id END)  AS canceled_orders,
    COUNT(DISTINCT CASE WHEN is_late = 1 THEN order_id END)      AS late_orders,
    ROUND(
        100.0 * COUNT(DISTINCT CASE WHEN is_late = 1 THEN order_id END)
        / NULLIF(COUNT(DISTINCT CASE WHEN is_delivered = 1 THEN order_id END), 0),
        2
    ) AS late_delivery_pct,
    ROUND(
        100.0 * COUNT(DISTINCT CASE WHEN is_on_time_or_advance = 1 THEN order_id END)
        / NULLIF(COUNT(DISTINCT CASE WHEN is_delivered = 1 THEN order_id END), 0),
        2
    ) AS on_time_or_advance_pct,
    ROUND(
        100.0 * COUNT(DISTINCT CASE WHEN is_canceled = 1 THEN order_id END)
        / NULLIF(COUNT(DISTINCT order_id), 0),
        2
    ) AS cancellation_rate_pct,
    ROUND(AVG(CASE WHEN is_delivered = 1 THEN shipping_delay_days END), 2) AS avg_delay_days
FROM fact_delivery
GROUP BY DATE_FORMAT(order_date, '%Y-%m')
ORDER BY order_month;

-- Q15: High-value late orders (JOIN fact_delivery to aggregated order value)
-- Question: Which regions carry the most delivered-order revenue exposure on late deliveries?
WITH order_revenue AS (
    SELECT
        order_id,
        SUM(sales) AS order_sales
    FROM fact_order_items
    GROUP BY order_id
)
SELECT
    d.order_region,
    COUNT(DISTINCT CASE WHEN d.is_delivered = 1 THEN d.order_id END) AS delivered_orders,
    COUNT(DISTINCT CASE WHEN d.is_late = 1 THEN d.order_id END)      AS late_orders,
    ROUND(SUM(CASE WHEN d.is_late = 1 THEN r.order_sales ELSE 0 END), 2) AS late_order_revenue,
    ROUND(SUM(CASE WHEN d.is_delivered = 1 THEN r.order_sales ELSE 0 END), 2) AS delivered_region_revenue,
    ROUND(
        100.0 * SUM(CASE WHEN d.is_late = 1 THEN r.order_sales ELSE 0 END)
        / NULLIF(SUM(CASE WHEN d.is_delivered = 1 THEN r.order_sales ELSE 0 END), 0),
        2
    ) AS revenue_at_late_risk_pct
FROM fact_delivery d
JOIN order_revenue r ON r.order_id = d.order_id
GROUP BY d.order_region
ORDER BY late_order_revenue DESC;
