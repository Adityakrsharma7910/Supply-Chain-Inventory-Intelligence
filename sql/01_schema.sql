-- =============================================================================
-- 01_schema.sql — Supply Chain & Inventory Intelligence Database Schema
-- Target Engine: MySQL 8.4+
-- IMPORTANT:
--   Observed/demo historical tables: dim_*, fact_*
--   SIMULATED inventory/procurement tables: sim_* (never present as real data)
-- =============================================================================

CREATE DATABASE IF NOT EXISTS supply_chain_intelligence
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE supply_chain_intelligence;

-- -----------------------------------------------------------------------------
-- 1. Staging table (preserves imported CSV rows for traceability)
--    Load cleaned CSV here first via MySQL Workbench Import Wizard or LOAD DATA
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stg_orders (
    order_item_id               INT,
    order_id                    INT,
    order_date                  DATETIME,
    shipping_date               DATETIME,
    customer_id                 INT,
    customer_segment            VARCHAR(50),
    customer_city               VARCHAR(100),
    customer_country            VARCHAR(100),
    market                      VARCHAR(50),
    order_region                VARCHAR(100),
    order_country               VARCHAR(100),
    product_card_id             INT,
    product_name                VARCHAR(255),
    category_id                 INT,
    category_name               VARCHAR(100),
    department_name             VARCHAR(100),
    order_item_quantity         INT,
    order_item_product_price    DECIMAL(12, 2),
    order_item_discount         DECIMAL(12, 2),
    order_item_discount_rate    DECIMAL(8, 4),
    sales                       DECIMAL(14, 2),
    order_item_total            DECIMAL(14, 2),
    order_profit_per_order      DECIMAL(14, 2),
    days_for_shipping_real      INT,
    days_for_shipment_scheduled INT,
    shipping_delay_days         INT,
    shipping_mode               VARCHAR(50),
    delivery_status             VARCHAR(50),
    order_status                VARCHAR(50),
    is_late                     TINYINT(1),
    is_delivered                TINYINT(1),
    is_on_time_or_advance       TINYINT(1),
    is_canceled                 TINYINT(1),
    order_year                  INT,
    order_month                 INT,
    order_month_start           DATE,
    order_date_only             DATE,
    is_demo_data                TINYINT(1) DEFAULT 0
);

-- -----------------------------------------------------------------------------
-- 2. Core Dimensions
-- -----------------------------------------------------------------------------

-- Grain: one row per product_id
CREATE TABLE IF NOT EXISTS dim_product (
    product_id       INT PRIMARY KEY,
    product_name     VARCHAR(255) NOT NULL,
    category_id      INT,
    category_name    VARCHAR(100),
    department_name  VARCHAR(100),
    product_price    DECIMAL(12, 2)
);

-- Grain: one row per customer_id
CREATE TABLE IF NOT EXISTS dim_customer (
    customer_id       INT PRIMARY KEY,
    customer_segment  VARCHAR(50),
    customer_city     VARCHAR(100),
    customer_country  VARCHAR(100),
    market            VARCHAR(50),
    order_region      VARCHAR(100)
);

-- Grain: one row per calendar date (continuous, no gaps)
CREATE TABLE IF NOT EXISTS dim_date (
    date           DATE PRIMARY KEY,
    date_key       INT NOT NULL UNIQUE,
    year           INT NOT NULL,
    quarter        TINYINT NOT NULL,
    quarter_label  VARCHAR(10) NOT NULL,
    month          TINYINT NOT NULL,
    month_name     VARCHAR(10) NOT NULL,
    year_month     CHAR(7) NOT NULL,
    month_start    DATE NOT NULL,
    day_of_week    TINYINT NOT NULL,
    day_name       VARCHAR(10) NOT NULL,
    is_weekend     TINYINT(1) NOT NULL
);

-- -----------------------------------------------------------------------------
-- 3. Historical Fact Tables
-- -----------------------------------------------------------------------------

-- Grain: one row per order_item_id (NOT one row per order!)
CREATE TABLE IF NOT EXISTS fact_order_items (
    order_item_id            INT PRIMARY KEY,
    order_id                 INT NOT NULL,
    order_date               DATETIME NOT NULL,
    order_date_only          DATE NOT NULL,
    product_id               INT NOT NULL,
    category_id              INT,
    customer_id              INT NOT NULL,
    market                   VARCHAR(50),
    order_region             VARCHAR(100),
    order_country            VARCHAR(100),
    shipping_mode            VARCHAR(50),
    order_status             VARCHAR(50),
    order_item_quantity      INT NOT NULL,
    order_item_product_price DECIMAL(12, 2),
    order_item_discount      DECIMAL(12, 2),
    order_item_discount_rate DECIMAL(8, 4),
    sales                    DECIMAL(14, 2),
    order_item_total         DECIMAL(14, 2),
    profit                   DECIMAL(14, 2),
    is_demo_data             TINYINT(1) DEFAULT 0,
    INDEX idx_foi_order (order_id),
    INDEX idx_foi_date (order_date_only),
    INDEX idx_foi_product (product_id),
    INDEX idx_foi_customer (customer_id),
    CONSTRAINT fk_foi_product  FOREIGN KEY (product_id) REFERENCES dim_product (product_id),
    CONSTRAINT fk_foi_customer FOREIGN KEY (customer_id) REFERENCES dim_customer (customer_id),
    CONSTRAINT fk_foi_date     FOREIGN KEY (order_date_only) REFERENCES dim_date (date)
);

-- Grain: strictly ONE row per order_id (deduplicated from staging via MAX rule)
CREATE TABLE IF NOT EXISTS fact_delivery (
    order_id                    INT PRIMARY KEY,
    order_date                  DATE NOT NULL,
    shipping_date               DATETIME NULL,
    customer_id                 INT NOT NULL,
    market                      VARCHAR(50),
    order_region                VARCHAR(100),
    order_country               VARCHAR(100),
    shipping_mode               VARCHAR(50),
    order_status                VARCHAR(50),
    delivery_status             VARCHAR(50),
    days_for_shipping_real      INT,
    days_for_shipment_scheduled INT,
    shipping_delay_days         INT,
    is_late                     TINYINT(1) NOT NULL,
    is_delivered                TINYINT(1) NOT NULL,
    is_on_time_or_advance       TINYINT(1) NOT NULL,
    is_canceled                 TINYINT(1) NOT NULL,
    is_demo_data                TINYINT(1) DEFAULT 0,
    INDEX idx_fd_date (order_date),
    INDEX idx_fd_mode (shipping_mode),
    INDEX idx_fd_region (order_region),
    CONSTRAINT fk_fd_customer FOREIGN KEY (customer_id) REFERENCES dim_customer (customer_id),
    CONSTRAINT fk_fd_date     FOREIGN KEY (order_date) REFERENCES dim_date (date)
);

-- -----------------------------------------------------------------------------
-- 4. SIMULATED Inventory & Procurement Tables (prefixed with sim_)
--    Do NOT join these to real-world supplier/warehouse identities.
-- -----------------------------------------------------------------------------

-- Grain: one row per synthetic supplier_id
CREATE TABLE IF NOT EXISTS sim_suppliers (
    supplier_id              VARCHAR(20) PRIMARY KEY,
    supplier_name            VARCHAR(150) NOT NULL,
    assumed_lead_time_days   INT NOT NULL,
    lead_time_max_extra_days INT NOT NULL,
    assumed_late_prob        DECIMAL(5, 4) NOT NULL,
    is_simulated             TINYINT(1) DEFAULT 1
);

-- Grain: one row per synthetic warehouse_id
CREATE TABLE IF NOT EXISTS sim_warehouses (
    warehouse_id   VARCHAR(20) PRIMARY KEY,
    warehouse_name VARCHAR(150) NOT NULL,
    region_label   VARCHAR(100),
    demand_share   DECIMAL(5, 4) NOT NULL,
    is_simulated   TINYINT(1) DEFAULT 1
);

-- Grain: one row per product_id (links product to synthetic supplier & assumed cost)
CREATE TABLE IF NOT EXISTS sim_products (
    product_id                INT PRIMARY KEY,
    product_name              VARCHAR(255),
    category_name             VARCHAR(100),
    supplier_id               VARCHAR(20) NOT NULL,
    list_price_source         DECIMAL(12, 2),
    assumed_cost_ratio        DECIMAL(6, 4),
    unit_cost_assumption      DECIMAL(12, 2) NOT NULL,
    service_target_assumption DECIMAL(5, 4) NOT NULL,
    is_simulated              TINYINT(1) DEFAULT 1,
    CONSTRAINT fk_sp_supplier FOREIGN KEY (supplier_id) REFERENCES sim_suppliers (supplier_id)
);

-- Grain: one row per (date, product_id, warehouse_id)
CREATE TABLE IF NOT EXISTS sim_inventory_daily (
    date                    DATE NOT NULL,
    product_id              INT NOT NULL,
    warehouse_id            VARCHAR(20) NOT NULL,
    opening_stock           INT NOT NULL,
    receipts                INT NOT NULL,
    demand                  INT NOT NULL,
    fulfilled_demand        INT NOT NULL,
    unfulfilled_demand      INT NOT NULL,
    closing_stock           INT NOT NULL,
    on_order_qty            INT NOT NULL,
    avg_daily_demand        DECIMAL(12, 4) NOT NULL,
    safety_stock            INT NOT NULL,
    reorder_point           INT NOT NULL,
    days_of_cover           DECIMAL(12, 2) NULL,
    unit_cost_assumption    DECIMAL(12, 2) NOT NULL,
    inventory_value_assumed DECIMAL(14, 2) NOT NULL,
    stockout_flag           TINYINT(1) NOT NULL,
    stock_status            VARCHAR(30) NOT NULL,
    is_simulated            TINYINT(1) DEFAULT 1,
    PRIMARY KEY (date, product_id, warehouse_id),
    CONSTRAINT fk_sid_product   FOREIGN KEY (product_id) REFERENCES sim_products (product_id),
    CONSTRAINT fk_sid_warehouse FOREIGN KEY (warehouse_id) REFERENCES sim_warehouses (warehouse_id)
);

-- Grain: strictly ONE latest snapshot row per (product_id, warehouse_id)
CREATE TABLE IF NOT EXISTS sim_inventory_latest_snapshot (
    date                    DATE NOT NULL,
    product_id              INT NOT NULL,
    warehouse_id            VARCHAR(20) NOT NULL,
    opening_stock           INT NOT NULL,
    receipts                INT NOT NULL,
    demand                  INT NOT NULL,
    fulfilled_demand        INT NOT NULL,
    unfulfilled_demand      INT NOT NULL,
    closing_stock           INT NOT NULL,
    on_order_qty            INT NOT NULL,
    avg_daily_demand        DECIMAL(12, 4) NOT NULL,
    safety_stock            INT NOT NULL,
    reorder_point           INT NOT NULL,
    days_of_cover           DECIMAL(12, 2) NULL,
    unit_cost_assumption    DECIMAL(12, 2) NOT NULL,
    inventory_value_assumed DECIMAL(14, 2) NOT NULL,
    stockout_flag           TINYINT(1) NOT NULL,
    stock_status            VARCHAR(30) NOT NULL,
    is_simulated            TINYINT(1) DEFAULT 1,
    PRIMARY KEY (product_id, warehouse_id),
    CONSTRAINT fk_sils_product   FOREIGN KEY (product_id) REFERENCES sim_products (product_id),
    CONSTRAINT fk_sils_warehouse FOREIGN KEY (warehouse_id) REFERENCES sim_warehouses (warehouse_id)
);

-- Grain: one row per simulated purchase order (po_id)
CREATE TABLE IF NOT EXISTS sim_purchase_orders (
    po_id                   VARCHAR(20) PRIMARY KEY,
    supplier_id             VARCHAR(20) NOT NULL,
    product_id              INT NOT NULL,
    warehouse_id            VARCHAR(20) NOT NULL,
    order_date              DATE NOT NULL,
    expected_receipt_date   DATE NOT NULL,
    received_date           DATE NULL,
    receipt_delay_days      INT NULL,
    is_late_receipt         TINYINT(1) NULL,
    quantity                INT NOT NULL,
    unit_cost_assumption    DECIMAL(12, 2) NOT NULL,
    purchase_value_assumed  DECIMAL(14, 2) NOT NULL,
    status                  VARCHAR(20) NOT NULL,
    is_simulated            TINYINT(1) DEFAULT 1,
    CONSTRAINT fk_spo_supplier  FOREIGN KEY (supplier_id) REFERENCES sim_suppliers (supplier_id),
    CONSTRAINT fk_spo_product   FOREIGN KEY (product_id) REFERENCES sim_products (product_id),
    CONSTRAINT fk_spo_warehouse FOREIGN KEY (warehouse_id) REFERENCES sim_warehouses (warehouse_id)
);

-- -----------------------------------------------------------------------------
-- 5. Reusable Analytical Views
-- -----------------------------------------------------------------------------

-- Delivery KPI view at verified order grain
CREATE OR REPLACE VIEW vw_delivery_performance AS
SELECT
    order_id,
    order_date,
    order_region,
    market,
    shipping_mode,
    order_status,
    delivery_status,
    days_for_shipment_scheduled,
    days_for_shipping_real,
    shipping_delay_days,
    is_late,
    is_delivered,
    is_on_time_or_advance,
    is_canceled
FROM fact_delivery;

-- Latest simulated inventory snapshot view (one row per product x warehouse)
CREATE OR REPLACE VIEW vw_sim_inventory_latest AS
WITH ranked AS (
    SELECT
        i.*,
        p.product_name,
        p.category_name,
        p.supplier_id,
        ROW_NUMBER() OVER (
            PARTITION BY i.product_id, i.warehouse_id
            ORDER BY i.date DESC
        ) AS rn
    FROM sim_inventory_daily i
    JOIN sim_products p ON p.product_id = i.product_id
)
SELECT
    date,
    product_id,
    product_name,
    category_name,
    supplier_id,
    warehouse_id,
    closing_stock,
    on_order_qty,
    avg_daily_demand,
    safety_stock,
    reorder_point,
    days_of_cover,
    unit_cost_assumption,
    inventory_value_assumed,
    stock_status,
    is_simulated
FROM ranked
WHERE rn = 1;
