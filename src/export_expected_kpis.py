"""Export expected Power BI KPI values from processed CSVs for DAX validation.

Writes: powerbi/verification/expected_kpis.csv
Columns: measure, filter_context, expected_value

Validations performed before computing KPIs:
  - Required columns exist in every processed CSV.
  - Primary / business keys are non-null and unique.
  - sim_inventory_latest_snapshot contains strictly ONE snapshot date
    (prevents accidentally summing inventory across historical dates).

Notes:
  - Ratios (Profit Margin, Late Delivery Rate, Cancellation Rate, On-Time or
    Advance Share, [SIM] Supplier On-Time Rate, [SIM] Late Receipt Rate) are
    exported as raw decimals (0.0–1.0) matching Power BI DAX `DIVIDE()` output
    before percentage formatting.
  - `[SIM]` rows come from simulated demo data (`sim_*`), never actual history.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Sequence

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
OUT_CSV = PROJECT_ROOT / "powerbi" / "verification" / "expected_kpis.csv"


def _require_columns(df: pd.DataFrame, table_name: str, required: Sequence[str]) -> None:
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"{table_name} is missing required column(s): {missing}")


def _require_unique_key(df: pd.DataFrame, table_name: str, keys: Sequence[str]) -> None:
    null_rows = int(df[list(keys)].isna().any(axis=1).sum())
    if null_rows > 0:
        raise ValueError(f"{table_name} has {null_rows} row(s) with NULL key(s) in {list(keys)}")
    dup_rows = int(df.duplicated(subset=list(keys)).sum())
    if dup_rows > 0:
        raise ValueError(f"{table_name} has {dup_rows} duplicate key row(s) on {list(keys)}")


def compute_expected_kpis(processed_dir: Path = PROCESSED_DIR) -> pd.DataFrame:
    fact_oi = pd.read_csv(processed_dir / "fact_order_items.csv", parse_dates=["order_date_only"])
    fact_del = pd.read_csv(processed_dir / "fact_delivery.csv", parse_dates=["order_date"])
    dim_prod = pd.read_csv(processed_dir / "dim_product.csv")
    dim_date = pd.read_csv(processed_dir / "dim_date.csv", parse_dates=["date"])
    sim_latest = pd.read_csv(processed_dir / "sim_inventory_latest_snapshot.csv")
    sim_po = pd.read_csv(processed_dir / "sim_purchase_orders.csv")
    sim_sup = pd.read_csv(processed_dir / "sim_suppliers.csv")

    # Validate required columns before calculations
    _require_columns(fact_oi, "fact_order_items.csv", ["order_item_id", "order_id", "product_id", "order_date_only", "order_region", "sales", "profit", "order_item_discount"])
    _require_columns(fact_del, "fact_delivery.csv", ["order_id", "order_date", "order_region", "shipping_mode", "is_delivered", "is_canceled", "is_late", "is_on_time_or_advance"])
    _require_columns(dim_prod, "dim_product.csv", ["product_id", "category_name"])
    _require_columns(dim_date, "dim_date.csv", ["date", "year_month"])
    _require_columns(sim_latest, "sim_inventory_latest_snapshot.csv", ["date", "product_id", "warehouse_id", "closing_stock", "reorder_point", "unit_cost_assumption"])
    _require_columns(sim_po, "sim_purchase_orders.csv", ["po_id", "status", "is_late_receipt", "purchase_value_assumed"])
    _require_columns(sim_sup, "sim_suppliers.csv", ["supplier_id", "assumed_lead_time_days"])

    # Validate keys & uniqueness (prevents fan-out or double-counted stock!)
    _require_unique_key(fact_oi, "fact_order_items.csv", ["order_item_id"])
    _require_unique_key(fact_del, "fact_delivery.csv", ["order_id"])
    _require_unique_key(dim_prod, "dim_product.csv", ["product_id"])
    _require_unique_key(dim_date, "dim_date.csv", ["date"])
    _require_unique_key(sim_latest, "sim_inventory_latest_snapshot.csv", ["product_id", "warehouse_id"])
    _require_unique_key(sim_po, "sim_purchase_orders.csv", ["po_id"])
    _require_unique_key(sim_sup, "sim_suppliers.csv", ["supplier_id"])

    # Guarantee latest snapshot really contains a SINGLE snapshot date
    unique_snap_dates = sim_latest["date"].dropna().unique()
    if len(unique_snap_dates) != 1:
        raise ValueError(
            f"sim_inventory_latest_snapshot.csv must contain exactly 1 snapshot date; "
            f"found {len(unique_snap_dates)}: {unique_snap_dates}"
        )

    oi = fact_oi.merge(dim_prod[["product_id", "category_name"]], on="product_id", how="left")
    oi = oi.merge(dim_date[["date", "year_month"]], left_on="order_date_only", right_on="date", how="left")
    fd = fact_del.merge(dim_date[["date", "year_month"]], left_on="order_date", right_on="date", how="left")

    rows: List[Dict[str, object]] = []

    def add(measure: str, ctx: str, val: float) -> None:
        rows.append(
            {
                "measure": measure,
                "filter_context": ctx,
                "expected_value": round(float(val), 6),
            }
        )

    # 1. Overall sales & profitability
    tot_sales = oi["sales"].sum()
    tot_profit = oi["profit"].sum()
    add("Total Revenue", "Overall", tot_sales)
    add("Total Profit", "Overall", tot_profit)
    add("Profit Margin", "Overall", tot_profit / tot_sales if tot_sales else 0.0)
    add("Distinct Orders", "Overall", oi["order_id"].nunique())
    add("Total Discount Amount", "Overall", oi["order_item_discount"].sum())

    # 2. Overall delivery KPIs (cancelled excluded from delivered denominator!)
    tot_del_orders = fd["order_id"].nunique()
    delivered = int(fd["is_delivered"].sum())
    canceled = int(fd["is_canceled"].sum())
    late = int(fd["is_late"].sum())
    on_time_adv = int(fd["is_on_time_or_advance"].sum())
    add("Total Orders (Delivery)", "Overall", tot_del_orders)
    add("Delivered Orders", "Overall", delivered)
    add("Cancelled Orders", "Overall", canceled)
    add("Late Orders", "Overall", late)
    add("On-Time or Advance Orders", "Overall", on_time_adv)
    add("Late Delivery Rate", "Overall", late / delivered if delivered else 0.0)
    add("Cancellation Rate", "Overall", canceled / tot_del_orders if tot_del_orders else 0.0)
    add("On-Time or Advance Share", "Overall", on_time_adv / delivered if delivered else 0.0)

    # 3. Overall [SIM] inventory (latest snapshot ONLY!) & supplier KPIs
    add("[SIM] Available Stock", "Overall", sim_latest["closing_stock"].sum())
    add(
        "[SIM] Inventory Value (Assumed Cost)",
        "Overall",
        (sim_latest["closing_stock"] * sim_latest["unit_cost_assumption"]).sum(),
    )
    add(
        "[SIM] Product-Warehouse Pairs Below ROP",
        "Overall",
        int((sim_latest["closing_stock"] <= sim_latest["reorder_point"]).sum()),
    )
    add(
        "[SIM] Distinct Products Below ROP",
        "Overall",
        int(sim_latest.loc[sim_latest["closing_stock"] <= sim_latest["reorder_point"], "product_id"].nunique()),
    )
    recv_po = sim_po[sim_po["status"] == "Received"]
    n_recv = len(recv_po)
    n_late_po = int((recv_po["is_late_receipt"] == 1).sum())
    n_ontime_po = int((recv_po["is_late_receipt"] == 0).sum())
    add("[SIM] Total POs", "Overall", sim_po["po_id"].nunique())
    add("[SIM] Received POs", "Overall", n_recv)
    add("[SIM] Late Receipt Rate", "Overall", n_late_po / n_recv if n_recv else 0.0)
    add("[SIM] Supplier On-Time Rate", "Overall", n_ontime_po / n_recv if n_recv else 0.0)
    add("[SIM] Avg Assumed Lead Time", "Overall", sim_sup["assumed_lead_time_days"].mean())
    add("[SIM] Total PO Value (Assumed Cost)", "Overall", sim_po["purchase_value_assumed"].sum())

    # 4. Breakdown by Region
    for region in ("West of USA", "Central America", "Southeast Asia"):
        oi_r = oi[oi["order_region"] == region]
        fd_r = fd[fd["order_region"] == region]
        if not oi_r.empty:
            add("Total Revenue", f"order_region={region}", oi_r["sales"].sum())
            add("Total Profit", f"order_region={region}", oi_r["profit"].sum())
        if not fd_r.empty:
            d_cnt = int(fd_r["is_delivered"].sum())
            l_cnt = int(fd_r["is_late"].sum())
            add("Late Delivery Rate", f"order_region={region}", l_cnt / d_cnt if d_cnt else 0.0)

    # 5. Breakdown by Category
    for cat in ("Camping & Hiking", "Cleats", "Fishing"):
        oi_c = oi[oi["category_name"] == cat]
        if not oi_c.empty:
            s_c = oi_c["sales"].sum()
            p_c = oi_c["profit"].sum()
            add("Total Revenue", f"category_name={cat}", s_c)
            add("Profit Margin", f"category_name={cat}", p_c / s_c if s_c else 0.0)

    # 6. Breakdown by Shipping Mode
    for mode in ("First Class", "Second Class", "Same Day", "Standard Class"):
        fd_m = fd[fd["shipping_mode"] == mode]
        if not fd_m.empty:
            t_m = fd_m["order_id"].nunique()
            d_m = int(fd_m["is_delivered"].sum())
            c_m = int(fd_m["is_canceled"].sum())
            l_m = int(fd_m["is_late"].sum())
            add("Late Delivery Rate", f"shipping_mode={mode}", l_m / d_m if d_m else 0.0)
            add("Cancellation Rate", f"shipping_mode={mode}", c_m / t_m if t_m else 0.0)

    # 7. Breakdown by Month
    for ym in ("2024-12", "2025-11", "2025-12"):
        oi_ym = oi[oi["year_month"] == ym]
        fd_ym = fd[fd["year_month"] == ym]
        if not oi_ym.empty:
            add("Total Revenue", f"year_month={ym}", oi_ym["sales"].sum())
        if not fd_ym.empty:
            d_ym = int(fd_ym["is_delivered"].sum())
            l_ym = int(fd_ym["is_late"].sum())
            add("Late Delivery Rate", f"year_month={ym}", l_ym / d_ym if d_ym else 0.0)

    return pd.DataFrame(rows)


def export_expected_kpis(processed_dir: Path = PROCESSED_DIR, out_csv: Path = OUT_CSV) -> pd.DataFrame:
    df = compute_expected_kpis(processed_dir)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_csv, index=False)
    return df


if __name__ == "__main__":
    result = export_expected_kpis()
    print(f"Exported {len(result)} expected KPI rows -> {OUT_CSV}")
    print(result.head(20).to_string(index=False))
