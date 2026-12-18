-- =============================================================================
-- 06_supplier_analysis.sql — SIMULATED Supplier & Purchase Order Analysis
-- IMPORTANT: Supplier IDs (SUP-*) and PO records are SYNTHETIC / SIMULATED ONLY.
-- Never describe these metrics as real vendor performance.
-- Covers SQL Task #14 plus procurement diagnostics (Queries Q21–Q24).
-- =============================================================================

USE supply_chain_intelligence;

-- Q21: [SIMULATED] Supplier scorecard — PO volume, assumed lead time & late receipt %
-- Expected output: one row per synthetic supplier
SELECT
    s.supplier_id,
    s.supplier_name,
    s.assumed_lead_time_days,
    COUNT(po.po_id) AS total_simulated_pos,
    SUM(CASE WHEN po.status = 'Received' THEN 1 ELSE 0 END) AS received_pos,
    SUM(CASE WHEN po.status = 'Open' THEN 1 ELSE 0 END)     AS open_pos,
    SUM(CASE WHEN po.status = 'Received' AND po.is_late_receipt = 1 THEN 1 ELSE 0 END) AS late_received_pos,
    ROUND(100.0 * SUM(CASE WHEN po.status = 'Received' AND po.is_late_receipt = 1 THEN 1 ELSE 0 END)
          / NULLIF(SUM(CASE WHEN po.status = 'Received' THEN 1 ELSE 0 END), 0), 2) AS sim_late_receipt_pct,
    ROUND(AVG(CASE WHEN po.status = 'Received'
                   THEN DATEDIFF(po.received_date, po.expected_receipt_date) END), 2) AS avg_receipt_delay_days,
    ROUND(SUM(po.purchase_value_assumed), 2) AS total_po_value_assumed
FROM sim_suppliers s
LEFT JOIN sim_purchase_orders po ON po.supplier_id = s.supplier_id
GROUP BY s.supplier_id, s.supplier_name, s.assumed_lead_time_days
ORDER BY sim_late_receipt_pct DESC;

-- Q22: [SIMULATED] Individual PO receipt delays (date difference check)
-- Expected output: top 20 most delayed simulated purchase orders
SELECT
    po.po_id,
    po.supplier_id,
    s.supplier_name,
    po.product_id,
    po.warehouse_id,
    po.order_date,
    po.expected_receipt_date,
    po.received_date,
    DATEDIFF(po.received_date, po.expected_receipt_date) AS receipt_delay_days,
    DATEDIFF(po.received_date, po.order_date)            AS actual_lead_time_days,
    po.quantity,
    po.purchase_value_assumed
FROM sim_purchase_orders po
JOIN sim_suppliers s ON s.supplier_id = po.supplier_id
WHERE po.status = 'Received'
  AND po.received_date > po.expected_receipt_date
ORDER BY receipt_delay_days DESC
LIMIT 20;

-- Q23: [SIMULATED] Open purchase orders awaiting receipt (in-transit pipeline)
-- Expected output: open PO units & assumed value by warehouse and supplier
SELECT
    po.warehouse_id,
    po.supplier_id,
    COUNT(*)                               AS open_po_count,
    SUM(po.quantity)                       AS units_on_order,
    ROUND(SUM(po.purchase_value_assumed), 2) AS open_po_value_assumed
FROM sim_purchase_orders po
WHERE po.status = 'Open'
GROUP BY po.warehouse_id, po.supplier_id
ORDER BY open_po_value_assumed DESC;

-- Q24: [SIMULATED] Monthly replenishment spend (based on assumed unit cost)
-- Expected output: PO count, units ordered, and assumed spend per month
SELECT
    DATE_FORMAT(order_date, '%Y-%m')       AS po_month,
    COUNT(*)                               AS po_count,
    SUM(quantity)                          AS units_ordered,
    ROUND(SUM(purchase_value_assumed), 2)  AS assumed_po_spend
FROM sim_purchase_orders
GROUP BY DATE_FORMAT(order_date, '%Y-%m')
ORDER BY po_month;
