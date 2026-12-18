-- =============================================================================
-- 02_data_quality.sql — Staging Reconciliation & Data Quality Audit Suite
-- Target Engine: MySQL 8.4+
-- Returns explicit PASS / FAIL / INFO statuses so issues surface immediately.
-- =============================================================================

USE supply_chain_intelligence;

-- -----------------------------------------------------------------------------
-- DQ1: Staging-to-Fact Reconciliation (row counts & distinct keys)
-- Compares stg_orders directly against fact_order_items and fact_delivery.
-- Expected: All three reconciliation statuses = 'PASS'.
-- -----------------------------------------------------------------------------
WITH counts AS (
    SELECT
        (SELECT COUNT(*) FROM stg_orders)                              AS stg_rows,
        (SELECT COUNT(DISTINCT order_item_id) FROM stg_orders)         AS stg_distinct_order_items,
        (SELECT COUNT(DISTINCT order_id) FROM stg_orders)              AS stg_distinct_orders,
        (SELECT COUNT(*) FROM fact_order_items)                        AS fact_oi_rows,
        (SELECT COUNT(DISTINCT order_item_id) FROM fact_order_items)   AS fact_oi_distinct_items,
        (SELECT COUNT(DISTINCT order_id) FROM fact_order_items)        AS fact_oi_distinct_orders,
        (SELECT COUNT(*) FROM fact_delivery)                           AS fact_del_rows,
        (SELECT COUNT(DISTINCT order_id) FROM fact_delivery)           AS fact_del_distinct_orders
)
SELECT
    stg_rows,
    fact_oi_rows,
    CASE
        WHEN stg_rows > 0 AND stg_rows = fact_oi_rows AND stg_distinct_order_items = fact_oi_distinct_items
            THEN 'PASS'
        ELSE 'FAIL'
    END AS status_stg_vs_fact_order_items,
    stg_distinct_orders,
    fact_del_rows,
    CASE
        WHEN stg_distinct_orders > 0
             AND stg_distinct_orders = fact_oi_distinct_orders
             AND stg_distinct_orders = fact_del_rows
             AND fact_del_rows = fact_del_distinct_orders
            THEN 'PASS'
        ELSE 'FAIL'
    END AS status_stg_vs_fact_delivery
FROM counts;

-- -----------------------------------------------------------------------------
-- DQ2: NULL check across critical columns in fact_order_items & fact_delivery
-- Expected: null_count = 0 -> 'PASS'
-- -----------------------------------------------------------------------------
SELECT
    'fact_order_items_null_keys' AS check_name,
    SUM(CASE
        WHEN order_id IS NULL
          OR order_item_id IS NULL
          OR product_id IS NULL
          OR customer_id IS NULL
          OR order_date IS NULL
          OR sales IS NULL
          OR order_item_quantity IS NULL
        THEN 1 ELSE 0
    END) AS issue_count,
    CASE WHEN SUM(CASE
        WHEN order_id IS NULL
          OR order_item_id IS NULL
          OR product_id IS NULL
          OR customer_id IS NULL
          OR order_date IS NULL
          OR sales IS NULL
          OR order_item_quantity IS NULL
        THEN 1 ELSE 0
    END) = 0 THEN 'PASS' ELSE 'FAIL' END AS status
FROM fact_order_items
UNION ALL
SELECT
    'fact_delivery_null_keys',
    SUM(CASE
        WHEN order_id IS NULL
          OR order_date IS NULL
          OR customer_id IS NULL
          OR delivery_status IS NULL
          OR shipping_mode IS NULL
          OR is_late IS NULL
          OR is_delivered IS NULL
          OR is_canceled IS NULL
        THEN 1 ELSE 0
    END),
    CASE WHEN SUM(CASE
        WHEN order_id IS NULL
          OR order_date IS NULL
          OR customer_id IS NULL
          OR delivery_status IS NULL
          OR shipping_mode IS NULL
          OR is_late IS NULL
          OR is_delivered IS NULL
          OR is_canceled IS NULL
        THEN 1 ELSE 0
    END) = 0 THEN 'PASS' ELSE 'FAIL' END
FROM fact_delivery;

-- -----------------------------------------------------------------------------
-- DQ3: Duplicate business / primary key audit across all core & sim_* tables
-- Expected: duplicate_groups = 0 -> 'PASS'
-- -----------------------------------------------------------------------------
SELECT 'dim_product (product_id)' AS table_key,
       COUNT(*) - COUNT(DISTINCT product_id) AS duplicate_rows,
       CASE WHEN COUNT(*) = COUNT(DISTINCT product_id) THEN 'PASS' ELSE 'FAIL' END AS status
FROM dim_product
UNION ALL
SELECT 'dim_customer (customer_id)',
       COUNT(*) - COUNT(DISTINCT customer_id),
       CASE WHEN COUNT(*) = COUNT(DISTINCT customer_id) THEN 'PASS' ELSE 'FAIL' END
FROM dim_customer
UNION ALL
SELECT 'dim_date (date)',
       COUNT(*) - COUNT(DISTINCT date),
       CASE WHEN COUNT(*) = COUNT(DISTINCT date) THEN 'PASS' ELSE 'FAIL' END
FROM dim_date
UNION ALL
SELECT 'fact_order_items (order_item_id)',
       COUNT(*) - COUNT(DISTINCT order_item_id),
       CASE WHEN COUNT(*) = COUNT(DISTINCT order_item_id) THEN 'PASS' ELSE 'FAIL' END
FROM fact_order_items
UNION ALL
SELECT 'fact_delivery (order_id)',
       COUNT(*) - COUNT(DISTINCT order_id),
       CASE WHEN COUNT(*) = COUNT(DISTINCT order_id) THEN 'PASS' ELSE 'FAIL' END
FROM fact_delivery
UNION ALL
SELECT 'sim_suppliers (supplier_id)',
       COUNT(*) - COUNT(DISTINCT supplier_id),
       CASE WHEN COUNT(*) = COUNT(DISTINCT supplier_id) THEN 'PASS' ELSE 'FAIL' END
FROM sim_suppliers
UNION ALL
SELECT 'sim_warehouses (warehouse_id)',
       COUNT(*) - COUNT(DISTINCT warehouse_id),
       CASE WHEN COUNT(*) = COUNT(DISTINCT warehouse_id) THEN 'PASS' ELSE 'FAIL' END
FROM sim_warehouses
UNION ALL
SELECT 'sim_products (product_id)',
       COUNT(*) - COUNT(DISTINCT product_id),
       CASE WHEN COUNT(*) = COUNT(DISTINCT product_id) THEN 'PASS' ELSE 'FAIL' END
FROM sim_products
UNION ALL
SELECT 'sim_inventory_latest_snapshot (product_id, warehouse_id)',
       COUNT(*) - COUNT(DISTINCT CONCAT(product_id, '|', warehouse_id)),
       CASE WHEN COUNT(*) = COUNT(DISTINCT CONCAT(product_id, '|', warehouse_id)) THEN 'PASS' ELSE 'FAIL' END
FROM sim_inventory_latest_snapshot
UNION ALL
SELECT 'sim_purchase_orders (po_id)',
       COUNT(*) - COUNT(DISTINCT po_id),
       CASE WHEN COUNT(*) = COUNT(DISTINCT po_id) THEN 'PASS' ELSE 'FAIL' END
FROM sim_purchase_orders;

-- -----------------------------------------------------------------------------
-- DQ4: Foreign-key orphan / referential integrity checks
-- Expected: orphan_rows = 0 -> 'PASS'
-- -----------------------------------------------------------------------------
SELECT 'fact_order_items -> dim_product' AS fk_check,
       COUNT(*) AS orphan_rows,
       CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END AS status
FROM fact_order_items f
LEFT JOIN dim_product p ON p.product_id = f.product_id
WHERE p.product_id IS NULL
UNION ALL
SELECT 'fact_order_items -> dim_customer',
       COUNT(*),
       CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
FROM fact_order_items f
LEFT JOIN dim_customer c ON c.customer_id = f.customer_id
WHERE c.customer_id IS NULL
UNION ALL
SELECT 'fact_order_items -> dim_date',
       COUNT(*),
       CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
FROM fact_order_items f
LEFT JOIN dim_date d ON d.date = f.order_date_only
WHERE d.date IS NULL
UNION ALL
SELECT 'fact_delivery -> dim_customer',
       COUNT(*),
       CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
FROM fact_delivery f
LEFT JOIN dim_customer c ON c.customer_id = f.customer_id
WHERE c.customer_id IS NULL
UNION ALL
SELECT 'fact_delivery -> dim_date',
       COUNT(*),
       CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
FROM fact_delivery f
LEFT JOIN dim_date d ON d.date = f.order_date
WHERE d.date IS NULL
UNION ALL
SELECT 'dim_product -> sim_products (missing supplier/cost mapping)',
       COUNT(*),
       CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
FROM dim_product p
LEFT JOIN sim_products sp ON sp.product_id = p.product_id
WHERE sp.product_id IS NULL
UNION ALL
SELECT 'sim_products -> sim_suppliers',
       COUNT(*),
       CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
FROM sim_products p
LEFT JOIN sim_suppliers s ON s.supplier_id = p.supplier_id
WHERE s.supplier_id IS NULL
UNION ALL
SELECT 'sim_inventory_daily -> sim_products',
       COUNT(*),
       CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
FROM sim_inventory_daily i
LEFT JOIN sim_products p ON p.product_id = i.product_id
WHERE p.product_id IS NULL
UNION ALL
SELECT 'sim_inventory_daily -> sim_warehouses',
       COUNT(*),
       CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
FROM sim_inventory_daily i
LEFT JOIN sim_warehouses w ON w.warehouse_id = i.warehouse_id
WHERE w.warehouse_id IS NULL
UNION ALL
SELECT 'sim_inventory_latest_snapshot -> sim_products',
       COUNT(*),
       CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
FROM sim_inventory_latest_snapshot i
LEFT JOIN sim_products p ON p.product_id = i.product_id
WHERE p.product_id IS NULL
UNION ALL
SELECT 'sim_inventory_latest_snapshot -> sim_warehouses',
       COUNT(*),
       CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
FROM sim_inventory_latest_snapshot i
LEFT JOIN sim_warehouses w ON w.warehouse_id = i.warehouse_id
WHERE w.warehouse_id IS NULL
UNION ALL
SELECT 'sim_purchase_orders -> sim_suppliers',
       COUNT(*),
       CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
FROM sim_purchase_orders po
LEFT JOIN sim_suppliers s ON s.supplier_id = po.supplier_id
WHERE s.supplier_id IS NULL
UNION ALL
SELECT 'sim_purchase_orders -> sim_products',
       COUNT(*),
       CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
FROM sim_purchase_orders po
LEFT JOIN sim_products p ON p.product_id = po.product_id
WHERE p.product_id IS NULL
UNION ALL
SELECT 'sim_purchase_orders -> sim_warehouses',
       COUNT(*),
       CASE WHEN COUNT(*) = 0 THEN 'PASS' ELSE 'FAIL' END
FROM sim_purchase_orders po
LEFT JOIN sim_warehouses w ON w.warehouse_id = po.warehouse_id
WHERE w.warehouse_id IS NULL;

-- -----------------------------------------------------------------------------
-- DQ4b: Invalid order / item IDs check (must be positive integers)
-- Expected: invalid_ids = 0 -> 'PASS'
-- -----------------------------------------------------------------------------
SELECT
    'fact_order_items_invalid_ids' AS check_name,
    SUM(CASE WHEN order_id <= 0 OR order_item_id <= 0 THEN 1 ELSE 0 END) AS invalid_ids,
    CASE WHEN SUM(CASE WHEN order_id <= 0 OR order_item_id <= 0 THEN 1 ELSE 0 END) = 0
         THEN 'PASS' ELSE 'FAIL' END AS status
FROM fact_order_items
UNION ALL
SELECT
    'fact_delivery_invalid_order_ids',
    SUM(CASE WHEN order_id <= 0 THEN 1 ELSE 0 END),
    CASE WHEN SUM(CASE WHEN order_id <= 0 THEN 1 ELSE 0 END) = 0
         THEN 'PASS' ELSE 'FAIL' END
FROM fact_delivery;

-- -----------------------------------------------------------------------------
-- DQ5: Negative quantities, negative prices, and loss-making items check
-- Note: Negative profit can reflect legitimate heavy discounting ('INFO').
-- -----------------------------------------------------------------------------
SELECT
    SUM(CASE WHEN order_item_quantity < 0 THEN 1 ELSE 0 END)      AS negative_qty_rows,
    SUM(CASE WHEN order_item_product_price < 0 THEN 1 ELSE 0 END) AS negative_price_rows,
    CASE
        WHEN SUM(CASE WHEN order_item_quantity < 0 OR order_item_product_price < 0 THEN 1 ELSE 0 END) = 0
            THEN 'PASS'
        ELSE 'FAIL'
    END AS qty_price_status,
    SUM(CASE WHEN profit < 0 THEN 1 ELSE 0 END)                   AS negative_profit_rows,
    'INFO'                                                        AS negative_profit_note
FROM fact_order_items;

-- -----------------------------------------------------------------------------
-- DQ6: Delivery status vs numeric shipping_delay_days consistency audit
-- Excludes Shipping canceled from late-mismatch interpretation.
-- -----------------------------------------------------------------------------
SELECT
    delivery_status,
    CASE WHEN shipping_delay_days > 0 THEN 'Numeric Late' ELSE 'Numeric On-Time/Early' END AS numeric_flag,
    COUNT(*) AS order_count
FROM fact_delivery
GROUP BY delivery_status, numeric_flag
ORDER BY delivery_status, numeric_flag;

-- -----------------------------------------------------------------------------
-- DQ7: [SIMULATED] Inventory balance equation & non-negative quantities check
-- Expected: balance_failures = 0, negative_rows = 0 -> 'PASS'
-- -----------------------------------------------------------------------------
SELECT
    SUM(CASE WHEN closing_stock <> (opening_stock + receipts - fulfilled_demand) THEN 1 ELSE 0 END) AS balance_failures,
    SUM(CASE WHEN opening_stock < 0 OR receipts < 0 OR demand < 0
              OR fulfilled_demand < 0 OR unfulfilled_demand < 0 OR closing_stock < 0
             THEN 1 ELSE 0 END) AS negative_quantity_rows,
    CASE
        WHEN SUM(CASE WHEN closing_stock <> (opening_stock + receipts - fulfilled_demand) THEN 1 ELSE 0 END) = 0
             AND SUM(CASE WHEN opening_stock < 0 OR receipts < 0 OR demand < 0
                           OR fulfilled_demand < 0 OR unfulfilled_demand < 0 OR closing_stock < 0
                          THEN 1 ELSE 0 END) = 0
            THEN 'PASS'
        ELSE 'FAIL'
    END AS status
FROM sim_inventory_daily;

-- -----------------------------------------------------------------------------
-- DQ8: [SIMULATED] Purchase-order data integrity check
-- Checks positive quantity, expected/received dates >= order_date, and
-- Received POs having a non-null received_date.
-- Expected: all issue counts = 0 -> 'PASS'
-- -----------------------------------------------------------------------------
SELECT
    SUM(CASE WHEN quantity <= 0 THEN 1 ELSE 0 END)                                         AS non_positive_qty,
    SUM(CASE WHEN expected_receipt_date < order_date THEN 1 ELSE 0 END)                    AS expected_before_order,
    SUM(CASE WHEN status = 'Received' AND received_date IS NULL THEN 1 ELSE 0 END)         AS received_missing_date,
    SUM(CASE WHEN status = 'Received' AND received_date < order_date THEN 1 ELSE 0 END)    AS received_before_order,
    CASE
        WHEN SUM(CASE WHEN quantity <= 0
                        OR expected_receipt_date < order_date
                        OR (status = 'Received' AND received_date IS NULL)
                        OR (status = 'Received' AND received_date < order_date)
                      THEN 1 ELSE 0 END) = 0
            THEN 'PASS'
        ELSE 'FAIL'
    END AS status
FROM sim_purchase_orders;

-- -----------------------------------------------------------------------------
-- DQ9: Delivery flag & KPI denominator sanity check
-- Expected: delivered_orders + canceled_orders = total_orders AND late <= delivered
-- -----------------------------------------------------------------------------
SELECT
    COUNT(*)                                                                  AS total_orders,
    SUM(is_delivered)                                                         AS delivered_orders,
    SUM(is_canceled)                                                          AS canceled_orders,
    SUM(is_late)                                                              AS late_orders,
    SUM(is_on_time_or_advance)                                                AS on_time_or_advance_orders,
    CASE
        WHEN SUM(is_delivered) + SUM(is_canceled) = COUNT(*)
             AND SUM(is_late) + SUM(is_on_time_or_advance) = SUM(is_delivered)
            THEN 'PASS'
        ELSE 'FAIL'
    END AS status
FROM fact_delivery;
