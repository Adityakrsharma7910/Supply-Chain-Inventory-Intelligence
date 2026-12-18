# Power BI Star Schema & Grain Specification

## Architecture Diagram

```mermaid
erDiagram
    DimDate ||--o{ FactOrderItems : "date -> order_date_only"
    DimDate ||--o{ FactDelivery : "date -> order_date"
    DimDate ||--o{ FactInventoryDaily : "date -> date"
    DimDate ||--o{ FactPurchaseOrders : "date -> order_date"

    DimProduct ||--o{ FactOrderItems : "product_id"
    DimProduct ||--o{ FactInventoryDaily : "product_id"
    DimProduct ||--o{ FactInventoryLatestSnapshot : "product_id"
    DimProduct ||--o{ FactPurchaseOrders : "product_id"

    DimCustomer ||--o{ FactOrderItems : "customer_id"
    DimCustomer ||--o{ FactDelivery : "customer_id"

    DimSupplier ||--o{ FactPurchaseOrders : "supplier_id"
    DimSupplier ||--o{ sim_products : "supplier_id"

    DimWarehouse ||--o{ FactInventoryDaily : "warehouse_id"
    DimWarehouse ||--o{ FactInventoryLatestSnapshot : "warehouse_id"
    DimWarehouse ||--o{ FactPurchaseOrders : "warehouse_id"
```

## Table Grain & Source Files

| Power BI Table | Source File / MySQL Object | Grain (1 Row Represents) | Stream |
| --- | --- | --- | --- |
| `DimDate` | `dim_date.csv` | One calendar day (continuous) | Shared Dimension |
| `DimProduct` | `dim_product.csv` | One `product_id` | Historical / Demo |
| `DimCustomer` | `dim_customer.csv` | One `customer_id` | Historical / Demo |
| `FactOrderItems` | `fact_order_items.csv` | One `order_item_id` | Historical / Demo |
| `FactDelivery` | `fact_delivery.csv` | One `order_id` (deduplicated) | Historical / Demo |
| `DimSupplier` | `sim_suppliers.csv` | One synthetic `supplier_id` | **SIMULATED** |
| `DimWarehouse` | `sim_warehouses.csv` | One synthetic `warehouse_id` | **SIMULATED** |
| `FactInventoryDaily` | `sim_inventory_daily.csv` | One `date × product_id × warehouse_id` | **SIMULATED** |
| `FactInventoryLatestSnapshot` | `sim_inventory_latest_snapshot.csv` | One `product_id × warehouse_id` (latest date) | **SIMULATED** |
| `FactPurchaseOrders` | `sim_purchase_orders.csv` | One synthetic `po_id` | **SIMULATED** |

## Critical Modelling Rules

1. **Single-direction one-to-many (`1:*`)** relationships from dimensions to fact tables.
2. **Never join two fact tables directly** (e.g., do not link `FactOrderItems` directly to `FactDelivery` or `FactInventoryDaily`).
3. **Never sum `closing_stock` across dates** — use `FactInventoryLatestSnapshot` for current stock KPIs (`[SIM] Available Stock`, `[SIM] Inventory Value (Assumed Cost)`).
4. **Hide technical key columns** (`order_item_id`, `date_key`, foreign keys in fact tables) from Report View.
5. **Mark `DimDate` as a Date Table** using `DimDate[date]`.
6. **Prefix all simulated measures with `[SIM]`** and place them in separate display folders.
