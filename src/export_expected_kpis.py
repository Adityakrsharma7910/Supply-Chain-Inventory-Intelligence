"""Export dynamic expected Power BI KPIs AND matching DAX validation query.

Outputs:
  - powerbi/verification/expected_kpis.csv   (measure, filter_context, expected_value)
  - powerbi/verification/validate_dax.dax    (exact 1-to-1 DAX Studio / Query View query)

Validations performed before calculations:
  - Required processed CSV files exist.
  - Required columns exist in every CSV.
  - Primary / business keys are non-null and unique.
  - sim_inventory_latest_snapshot contains strictly ONE snapshot date.
  - Zero invalid/non-finite expected values.

Dynamic coverage (NO hardcoded 3-item examples):
  - Overall: sales, profit, margin, distinct orders, discounts, full delivery KPIs,
    [SIM] inventory latest-snapshot KPIs, [SIM] supplier/PO KPIs.
  - Every available order_region (sales, profit, late delivery rate).
  - Every available category_name (sales, profit margin).
  - Every available shipping_mode (late delivery rate, cancellation rate).
  - Every available year_month (sales, late delivery rate).
  - Every available supplier_id ([SIM] supplier on-time rate, received POs).

Note: Ratio measures are exported as raw decimals (0.0–1.0) matching DAX DIVIDE().
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
OUT_CSV = PROJECT_ROOT / "powerbi" / "verification" / "expected_kpis.csv"
OUT_DAX = PROJECT_ROOT / "powerbi" / "verification" / "validate_dax.dax"


def _require_file(path: Path) -> None:
    if not path.exists():
        raise FileNotFoundError(
            f"Required CSV not found: {path}. Run `python src/run_pipeline.py` first."
        )


def _require_columns(df: pd.DataFrame, table_name: str, required: Sequence[str]) -> None:
    if df.empty:
        raise ValueError(f"{table_name} is empty (zero data rows).")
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


def _escape_dax_str(value: str) -> str:
    return value.replace('"', '""')


def _measure_dax_ref(measure_name: str) -> str:
    # Already prefixed `[SIM] ...` measures have brackets around SIM only;
    # in DAX measure expressions, wrap the full name in brackets.
    if measure_name.startswith("[SIM] "):
        return f"[{measure_name.replace(']', ']]')}]"
    return f"[{measure_name}]"


def _build_dax_query(dax_entries: List[Tuple[str, str, str]]) -> str:
    """Build validate_dax.dax directly from the dynamic entries list."""
    row_lines = [
        f'        ROW("measure", "{_escape_dax_str(measure)}", "filter_context", "{_escape_dax_str(ctx)}", "actual_value", {expr})'
        for measure, ctx, expr in dax_entries
    ]
    rows_joined = ",\n".join(row_lines)
    return (
        "// =============================================================================\n"
        "// validate_dax.dax — AUTO-GENERATED from src/export_expected_kpis.py\n"
        "// Covers 100% of Overall, Region, Category, Shipping Mode, Month & Supplier\n"
        "// contexts matching powerbi/verification/expected_kpis.csv row-for-row.\n"
        "//\n"
        "// How to run:\n"
        "//   1. Open powerbi/Supply_Chain_Dashboard.pbip in Power BI Desktop & Refresh.\n"
        "//   2. Open DAX query view (or connect DAX Studio).\n"
        "//   3. Paste and run this query.\n"
        "//   4. Export results to: powerbi/verification/actual_kpis.csv\n"
        "//      (columns: measure, filter_context, actual_value)\n"
        "//   5. Run: python src/compare_powerbi_results.py\n"
        "//\n"
        "// NOTE: Ratio measures return raw decimals (0.0–1.0) matching expected_kpis.csv.\n"
        "// =============================================================================\n\n"
        "EVALUATE\n"
        "UNION(\n"
        f"{rows_joined}\n"
        ")\n"
    )


def compute_expected_kpis(
    processed_dir: Path = PROCESSED_DIR,
) -> Tuple[pd.DataFrame, str]:
    required_files = [
        "fact_order_items.csv",
        "fact_delivery.csv",
        "dim_product.csv",
        "dim_date.csv",
        "sim_inventory_latest_snapshot.csv",
        "sim_purchase_orders.csv",
        "sim_suppliers.csv",
    ]
    for fname in required_files:
        _require_file(processed_dir / fname)

    fact_oi = pd.read_csv(processed_dir / "fact_order_items.csv", parse_dates=["order_date_only"])
    fact_del = pd.read_csv(processed_dir / "fact_delivery.csv", parse_dates=["order_date"])
    dim_prod = pd.read_csv(processed_dir / "dim_product.csv")
    dim_date = pd.read_csv(processed_dir / "dim_date.csv", parse_dates=["date"])
    sim_latest = pd.read_csv(processed_dir / "sim_inventory_latest_snapshot.csv")
    sim_po = pd.read_csv(processed_dir / "sim_purchase_orders.csv")
    sim_sup = pd.read_csv(processed_dir / "sim_suppliers.csv")

    # Validate required columns
    _require_columns(fact_oi, "fact_order_items.csv", ["order_item_id", "order_id", "product_id", "order_date_only", "order_region", "sales", "profit", "order_item_discount"])
    _require_columns(fact_del, "fact_delivery.csv", ["order_id", "order_date", "order_region", "shipping_mode", "is_delivered", "is_canceled", "is_late", "is_on_time_or_advance"])
    _require_columns(dim_prod, "dim_product.csv", ["product_id", "category_name"])
    _require_columns(dim_date, "dim_date.csv", ["date", "year_month"])
    _require_columns(sim_latest, "sim_inventory_latest_snapshot.csv", ["date", "product_id", "warehouse_id", "closing_stock", "reorder_point", "unit_cost_assumption"])
    _require_columns(sim_po, "sim_purchase_orders.csv", ["po_id", "supplier_id", "status", "is_late_receipt", "purchase_value_assumed"])
    _require_columns(sim_sup, "sim_suppliers.csv", ["supplier_id", "assumed_lead_time_days"])

    # Validate non-null & unique keys
    _require_unique_key(fact_oi, "fact_order_items.csv", ["order_item_id"])
    _require_unique_key(fact_del, "fact_delivery.csv", ["order_id"])
    _require_unique_key(dim_prod, "dim_product.csv", ["product_id"])
    _require_unique_key(dim_date, "dim_date.csv", ["date"])
    _require_unique_key(sim_latest, "sim_inventory_latest_snapshot.csv", ["product_id", "warehouse_id"])
    _require_unique_key(sim_po, "sim_purchase_orders.csv", ["po_id"])
    _require_unique_key(sim_sup, "sim_suppliers.csv", ["supplier_id"])

    # Guarantee latest snapshot contains strictly ONE snapshot date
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
    dax_entries: List[Tuple[str, str, str]] = []

    def add(measure: str, ctx: str, val: float, dax_expr: str) -> None:
        num = float(val)
        if not np.isfinite(num):
            raise ValueError(f"Non-finite KPI computed for ({measure}, {ctx}): {val}")
        rows.append({"measure": measure, "filter_context": ctx, "expected_value": round(num, 6)})
        dax_entries.append((measure, ctx, dax_expr))

    # 1. Overall sales & profitability
    tot_sales = oi["sales"].sum()
    tot_profit = oi["profit"].sum()
    add("Total Revenue", "Overall", tot_sales, "[Total Revenue]")
    add("Total Profit", "Overall", tot_profit, "[Total Profit]")
    add("Profit Margin", "Overall", tot_profit / tot_sales if tot_sales else 0.0, "[Profit Margin]")
    add("Distinct Orders", "Overall", oi["order_id"].nunique(), "[Distinct Orders]")
    add("Total Discount Amount", "Overall", oi["order_item_discount"].sum(), "[Total Discount Amount]")

    # 2. Overall delivery KPIs (cancelled excluded from delivered denominator!)
    tot_del_orders = fd["order_id"].nunique()
    delivered = int(fd["is_delivered"].sum())
    canceled = int(fd["is_canceled"].sum())
    late = int(fd["is_late"].sum())
    on_time_adv = int(fd["is_on_time_or_advance"].sum())
    add("Total Orders (Delivery)", "Overall", tot_del_orders, "[Total Orders (Delivery)]")
    add("Delivered Orders", "Overall", delivered, "[Delivered Orders]")
    add("Cancelled Orders", "Overall", canceled, "[Cancelled Orders]")
    add("Late Orders", "Overall", late, "[Late Orders]")
    add("On-Time or Advance Orders", "Overall", on_time_adv, "[On-Time or Advance Orders]")
    add("Late Delivery Rate", "Overall", late / delivered if delivered else 0.0, "[Late Delivery Rate]")
    add("Cancellation Rate", "Overall", canceled / tot_del_orders if tot_del_orders else 0.0, "[Cancellation Rate]")
    add("On-Time or Advance Share", "Overall", on_time_adv / delivered if delivered else 0.0, "[On-Time or Advance Share]")

    # 3. Overall [SIM] inventory (latest snapshot ONLY!) & suppliers
    add("[SIM] Available Stock", "Overall", sim_latest["closing_stock"].sum(), _measure_dax_ref("[SIM] Available Stock"))
    add(
        "[SIM] Inventory Value (Assumed Cost)",
        "Overall",
        (sim_latest["closing_stock"] * sim_latest["unit_cost_assumption"]).sum(),
        _measure_dax_ref("[SIM] Inventory Value (Assumed Cost)"),
    )
    add(
        "[SIM] Product-Warehouse Pairs Below ROP",
        "Overall",
        int((sim_latest["closing_stock"] <= sim_latest["reorder_point"]).sum()),
        _measure_dax_ref("[SIM] Product-Warehouse Pairs Below ROP"),
    )
    add(
        "[SIM] Distinct Products Below ROP",
        "Overall",
        int(sim_latest.loc[sim_latest["closing_stock"] <= sim_latest["reorder_point"], "product_id"].nunique()),
        _measure_dax_ref("[SIM] Distinct Products Below ROP"),
    )
    recv_po = sim_po[sim_po["status"] == "Received"]
    n_recv = len(recv_po)
    n_late_po = int((recv_po["is_late_receipt"] == 1).sum())
    n_ontime_po = int((recv_po["is_late_receipt"] == 0).sum())
    add("[SIM] Total POs", "Overall", sim_po["po_id"].nunique(), _measure_dax_ref("[SIM] Total POs"))
    add("[SIM] Received POs", "Overall", n_recv, _measure_dax_ref("[SIM] Received POs"))
    add("[SIM] Late Receipt Rate", "Overall", n_late_po / n_recv if n_recv else 0.0, _measure_dax_ref("[SIM] Late Receipt Rate"))
    add("[SIM] Supplier On-Time Rate", "Overall", n_ontime_po / n_recv if n_recv else 0.0, _measure_dax_ref("[SIM] Supplier On-Time Rate"))
    add("[SIM] Avg Assumed Lead Time", "Overall", sim_sup["assumed_lead_time_days"].mean(), _measure_dax_ref("[SIM] Avg Assumed Lead Time"))
    add("[SIM] Total PO Value (Assumed Cost)", "Overall", sim_po["purchase_value_assumed"].sum(), _measure_dax_ref("[SIM] Total PO Value (Assumed Cost)"))

    # 4. Dynamic breakdown for EVERY available Region
    regions = sorted(oi["order_region"].dropna().astype(str).unique())
    for region in regions:
        esc = _escape_dax_str(region)
        oi_r = oi[oi["order_region"] == region]
        fd_r = fd[fd["order_region"] == region]
        add("Total Revenue", f"order_region={region}", oi_r["sales"].sum(), f'CALCULATE([Total Revenue], FactOrderItems[order_region] = "{esc}")')
        add("Total Profit", f"order_region={region}", oi_r["profit"].sum(), f'CALCULATE([Total Profit], FactOrderItems[order_region] = "{esc}")')
        if not fd_r.empty:
            d_cnt = int(fd_r["is_delivered"].sum())
            l_cnt = int(fd_r["is_late"].sum())
            add("Late Delivery Rate", f"order_region={region}", l_cnt / d_cnt if d_cnt else 0.0, f'CALCULATE([Late Delivery Rate], FactDelivery[order_region] = "{esc}")')

    # 5. Dynamic breakdown for EVERY available Product Category
    categories = sorted(dim_prod["category_name"].dropna().astype(str).unique())
    for cat in categories:
        esc = _escape_dax_str(cat)
        oi_c = oi[oi["category_name"] == cat]
        s_c = oi_c["sales"].sum()
        p_c = oi_c["profit"].sum()
        add("Total Revenue", f"category_name={cat}", s_c, f'CALCULATE([Total Revenue], DimProduct[category_name] = "{esc}")')
        add("Profit Margin", f"category_name={cat}", p_c / s_c if s_c else 0.0, f'CALCULATE([Profit Margin], DimProduct[category_name] = "{esc}")')

    # 6. Dynamic breakdown for EVERY available Shipping Mode
    modes = sorted(fd["shipping_mode"].dropna().astype(str).unique())
    for mode in modes:
        esc = _escape_dax_str(mode)
        fd_m = fd[fd["shipping_mode"] == mode]
        t_m = fd_m["order_id"].nunique()
        d_m = int(fd_m["is_delivered"].sum())
        c_m = int(fd_m["is_canceled"].sum())
        l_m = int(fd_m["is_late"].sum())
        add("Late Delivery Rate", f"shipping_mode={mode}", l_m / d_m if d_m else 0.0, f'CALCULATE([Late Delivery Rate], FactDelivery[shipping_mode] = "{esc}")')
        add("Cancellation Rate", f"shipping_mode={mode}", c_m / t_m if t_m else 0.0, f'CALCULATE([Cancellation Rate], FactDelivery[shipping_mode] = "{esc}")')

    # 7. Dynamic breakdown for EVERY available Month with observed orders
    months = sorted(set(oi["year_month"].dropna().astype(str).unique()) | set(fd["year_month"].dropna().astype(str).unique()))
    for ym in months:
        oi_ym = oi[oi["year_month"] == ym]
        fd_ym = fd[fd["year_month"] == ym]
        if not oi_ym.empty:
            add("Total Revenue", f"year_month={ym}", oi_ym["sales"].sum(), f'CALCULATE([Total Revenue], DimDate[year_month] = "{ym}")')
        if not fd_ym.empty:
            d_ym = int(fd_ym["is_delivered"].sum())
            l_ym = int(fd_ym["is_late"].sum())
            add("Late Delivery Rate", f"year_month={ym}", l_ym / d_ym if d_ym else 0.0, f'CALCULATE([Late Delivery Rate], DimDate[year_month] = "{ym}")')

    # 8. Dynamic breakdown for EVERY available Synthetic Supplier ([SIM] grain)
    suppliers = sorted(sim_sup["supplier_id"].dropna().astype(str).unique())
    for sup_id in suppliers:
        esc = _escape_dax_str(sup_id)
        po_s = recv_po[recv_po["supplier_id"] == sup_id]
        n_s = len(po_s)
        on_time_s = int((po_s["is_late_receipt"] == 0).sum())
        add(
            "[SIM] Received POs",
            f"supplier_id={sup_id}",
            n_s,
            f'CALCULATE({_measure_dax_ref("[SIM] Received POs")}, DimSupplier[supplier_id] = "{esc}")',
        )
        add(
            "[SIM] Supplier On-Time Rate",
            f"supplier_id={sup_id}",
            on_time_s / n_s if n_s else 0.0,
            f'CALCULATE({_measure_dax_ref("[SIM] Supplier On-Time Rate")}, DimSupplier[supplier_id] = "{esc}")',
        )

    df_out = pd.DataFrame(rows)
    if df_out.duplicated(subset=["measure", "filter_context"]).any():
        raise ValueError("Duplicate (measure, filter_context) generated in expected KPI export!")

    dax_query = _build_dax_query(dax_entries)
    return df_out, dax_query


def export_expected_kpis(
    processed_dir: Path = PROCESSED_DIR,
    out_csv: Path = OUT_CSV,
    out_dax: Path = OUT_DAX,
) -> pd.DataFrame:
    df, dax_query = compute_expected_kpis(processed_dir)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_csv, index=False)
    out_dax.write_text(dax_query, encoding="utf-8", newline="\n")
    return df


if __name__ == "__main__":
    result = export_expected_kpis()
    print(f"Exported {len(result)} dynamic expected KPI rows -> {OUT_CSV}")
    print(f"Generated matching DAX query ({len(result)} rows) -> {OUT_DAX}")
    print(result["filter_context"].str.split("=").str[0].value_counts().to_string())
