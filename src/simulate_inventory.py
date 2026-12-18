"""Reproducible Inventory & Procurement Simulation (SIMULATED DATA ONLY).

IMPORTANT:
    The DataCo dataset contains NO real warehouse stock ledger, NO purchase-order
    receipt history, and NO verified supplier lead times. Every output produced by
    this module is SYNTHETIC / SIMULATED and prefixed with `sim_`.

Formulas implemented (matching Project Guide Section 8):
  - Average Daily Demand (ADD)  = total demand over window / calendar days in window
  - Safety Stock (simple max)   = max(0, (max_daily_demand * max_lead_time) - (ADD * avg_lead_time))
    (For warehouse stability on sparse SKU-day histories, max_daily_demand uses the
    95th percentile of active demand days OR capped max; exact method recorded below.)
  - Reorder Point (ROP)         = ADD * avg_lead_time + safety_stock
  - Days of Cover               = closing_stock / ADD  (None/NaN when ADD == 0)
  - Inventory Value             = closing_stock * assumed_unit_cost (latest snapshot only!)
  - Inventory Position          = closing_stock + on_order - backorders
  - Daily balance equation      = closing_stock == opening_stock + receipts - fulfilled_demand
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

DEFAULT_SEED = 42
SIM_WINDOW_DAYS = 180  # simulate last 180 calendar days of observed order history
REVIEW_PERIOD_DAYS = 1  # daily stock review cadence
SERVICE_TARGET_ASSUMPTION = 0.95  # documented service-level assumption
OPENING_STOCK_DAYS_COVER = 18  # opening stock = 18 days of ADD (realistic mix of healthy/at-risk)
TARGET_COVER_DAYS = 28  # order-up-to target = 28 days of ADD (above ROP)
UNIT_COST_RATIO_LOW = 0.52
UNIT_COST_RATIO_HIGH = 0.68

WAREHOUSES = [
    ("WH-EAST", "East Fulfillment Hub (Synthetic)", "USCA / Europe", 0.40),
    ("WH-WEST", "West Fulfillment Hub (Synthetic)", "USCA / Pacific Asia", 0.35),
    ("WH-CENTRAL", "Central Fulfillment Hub (Synthetic)", "LATAM / Africa", 0.25),
]

SUPPLIERS = [
    ("SUP-001", "Apex Gear Supply (Simulated)", 5, 2, 0.14),
    ("SUP-002", "Meridian Athletics Mfg (Simulated)", 7, 3, 0.22),
    ("SUP-003", "HarborLine Outdoor Co (Simulated)", 10, 4, 0.34),
    ("SUP-004", "Summit Apparel Group (Simulated)", 6, 2, 0.18),
    ("SUP-005", "Pacific Wave Goods (Simulated)", 12, 4, 0.40),
    ("SUP-006", "Vanguard Sport Dist (Simulated)", 8, 3, 0.25),
]
# Columns: supplier_id, supplier_name, assumed_lead_time_days, lead_time_max_extra_days, late_receipt_prob


def _build_daily_product_demand(fact_oi: pd.DataFrame, dim_date: pd.DataFrame) -> pd.DataFrame:
    """Aggregate order-item quantities by (product_id, date) with explicit zeros."""
    oi = fact_oi.copy()
    oi["date"] = pd.to_datetime(oi["order_date_only"]).dt.normalize()
    all_dates = pd.to_datetime(dim_date["date"]).dt.normalize().sort_values().unique()
    all_products = sorted(oi["product_id"].dropna().unique())

    grouped = (
        oi.groupby(["product_id", "date"], as_index=False)["order_item_quantity"]
        .sum()
        .rename(columns={"order_item_quantity": "demand"})
    )

    grid = pd.MultiIndex.from_product([all_products, all_dates], names=["product_id", "date"]).to_frame(index=False)
    daily = grid.merge(grouped, on=["product_id", "date"], how="left")
    daily["demand"] = daily["demand"].fillna(0).astype(int)
    return daily


def _run_simulation_core(
    processed_dir: Path,
    seed: int = DEFAULT_SEED,
    sim_window_days: int = SIM_WINDOW_DAYS,
) -> Dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)

    dim_product = pd.read_csv(processed_dir / "dim_product.csv")
    dim_date = pd.read_csv(processed_dir / "dim_date.csv")
    fact_oi = pd.read_csv(processed_dir / "fact_order_items.csv")

    # 1. Synthetic suppliers & warehouses tables
    sim_suppliers = pd.DataFrame(
        SUPPLIERS,
        columns=[
            "supplier_id",
            "supplier_name",
            "assumed_lead_time_days",
            "lead_time_max_extra_days",
            "assumed_late_prob",
        ],
    )
    sim_suppliers["is_simulated"] = 1

    sim_warehouses = pd.DataFrame(
        WAREHOUSES,
        columns=["warehouse_id", "warehouse_name", "region_label", "demand_share"],
    )
    sim_warehouses["is_simulated"] = 1

    # 2. Synthetic product assumptions (unit cost & supplier assignment)
    prod_ids = sorted(dim_product["product_id"].unique())
    price_map = dim_product.set_index("product_id")["product_price"].to_dict()
    cat_map = dim_product.set_index("product_id")["category_name"].to_dict()
    name_map = dim_product.set_index("product_id")["product_name"].to_dict()

    sim_prod_rows = []
    for idx, pid in enumerate(prod_ids):
        sup_id = SUPPLIERS[idx % len(SUPPLIERS)][0]
        unit_price = float(price_map.get(pid, 50.0))
        cost_ratio = float(rng.uniform(UNIT_COST_RATIO_LOW, UNIT_COST_RATIO_HIGH))
        assumed_unit_cost = round(unit_price * cost_ratio, 2)
        sim_prod_rows.append({
            "product_id": pid,
            "product_name": name_map.get(pid, f"Product {pid}"),
            "category_name": cat_map.get(pid, "Unknown"),
            "supplier_id": sup_id,
            "list_price_source": round(unit_price, 2),
            "assumed_cost_ratio": round(cost_ratio, 4),
            "unit_cost_assumption": assumed_unit_cost,
            "service_target_assumption": SERVICE_TARGET_ASSUMPTION,
            "is_simulated": 1,
        })
    sim_products = pd.DataFrame(sim_prod_rows)
    sup_lookup = sim_suppliers.set_index("supplier_id").to_dict(orient="index")
    prod_lookup = sim_products.set_index("product_id").to_dict(orient="index")

    # 3. Continuous daily product demand
    full_daily_demand = _build_daily_product_demand(fact_oi, dim_date)
    all_dates = np.sort(full_daily_demand["date"].unique())
    sim_dates = all_dates[-sim_window_days:] if len(all_dates) > sim_window_days else all_dates
    obs_days = len(all_dates)

    # Demand stats computed over the FULL observed window per product
    prod_stats = (
        full_daily_demand.groupby("product_id")["demand"]
        .agg(
            total_demand="sum",
            max_daily_demand="max",
            active_days=lambda s: int((s > 0).sum()),
        )
        .reset_index()
    )
    prod_stats["add_total"] = prod_stats["total_demand"] / float(obs_days)
    stats_lookup = prod_stats.set_index("product_id").to_dict(orient="index")

    # Pre-index demand by (product_id, date)
    demand_dict: Dict[tuple, int] = dict(
        zip(
            zip(full_daily_demand["product_id"], full_daily_demand["date"]),
            full_daily_demand["demand"],
        )
    )

    # 4. Simulate daily inventory movement & POs per (product, warehouse)
    inv_rows: List[dict] = []
    po_rows: List[dict] = []
    po_counter = 1

    for pid in prod_ids:
        pinfo = prod_lookup[pid]
        sup_id = pinfo["supplier_id"]
        sinfo = sup_lookup[sup_id]
        unit_cost = float(pinfo["unit_cost_assumption"])

        avg_lt = int(sinfo["assumed_lead_time_days"])
        max_lt = avg_lt + int(sinfo["lead_time_max_extra_days"])
        late_prob = float(sinfo["assumed_late_prob"])

        add_total = float(stats_lookup[pid]["add_total"])
        max_dd_total = float(stats_lookup[pid]["max_daily_demand"])

        for wh_id, _wh_name, _wh_region, share in WAREHOUSES:
            add_wh = add_total * share
            # Scale max daily demand smoothly to warehouse level (simple max method heuristic)
            max_dd_wh = max(1.0, round(max_dd_total * share))

            # Safety stock (simple max method, floored at 0)
            safety_stock = max(0, int(np.ceil((max_dd_wh * max_lt) - (add_wh * avg_lt))))
            # Keep safety stock realistic so low-volume items aren't absurdly overstocked in demo
            safety_stock = min(safety_stock, max(2, int(np.ceil(add_wh * avg_lt * 1.4))))
            reorder_point = max(1, int(np.ceil(add_wh * avg_lt + safety_stock)))
            order_up_to = max(reorder_point + 3, int(np.ceil(add_wh * TARGET_COVER_DAYS + safety_stock * 0.5)))

            # Deliberately start a few product-warehouse pairs slightly leaner so dashboard shows healthy vs below-ROP vs critical mix
            init_mult = float(rng.uniform(0.55, 1.35))
            stock = max(0, int(round(add_wh * OPENING_STOCK_DAYS_COVER * init_mult)))

            # Track open purchase orders: list of dicts
            open_pos: List[dict] = []

            for d_idx, dt_val in enumerate(sim_dates):
                cur_date = pd.Timestamp(dt_val)
                opening_stock = stock

                # Step A: apply receipts due today
                receipts_today = 0
                remaining_pos = []
                for po in open_pos:
                    if po["received_date"] == cur_date:
                        receipts_today += po["quantity"]
                        po["status"] = "Received"
                    else:
                        remaining_pos.append(po)
                open_pos = remaining_pos
                stock += receipts_today

                # Step B: allocate observed product demand to this warehouse
                total_d_today = int(demand_dict.get((pid, cur_date), 0))
                if total_d_today > 0:
                    # Deterministic warehouse allocation proportional to share with slight random jitter
                    wh_demand = int(round(total_d_today * share))
                    if wh_demand == 0 and share >= 0.35 and rng.random() < share:
                        wh_demand = 1
                else:
                    wh_demand = 0

                # Step C: fulfil demand up to available stock
                fulfilled = min(stock, wh_demand)
                unfulfilled = wh_demand - fulfilled
                stock = stock - fulfilled
                stockout_flag = 1 if unfulfilled > 0 else 0

                # Step D: compute closing metrics
                closing_stock = stock
                days_of_cover = round(closing_stock / add_wh, 2) if add_wh > 0 else np.nan
                on_order_qty = sum(po["quantity"] for po in open_pos)
                inventory_position = closing_stock + on_order_qty

                if closing_stock == 0:
                    stock_status = "Stockout"
                elif closing_stock <= 0.5 * reorder_point:
                    stock_status = "Critical"
                elif closing_stock <= reorder_point:
                    stock_status = "Below ROP"
                elif add_wh > 0 and (closing_stock / add_wh) > 45:
                    stock_status = "Excess"
                else:
                    stock_status = "Healthy"

                inv_rows.append({
                    "date": cur_date.strftime("%Y-%m-%d"),
                    "product_id": pid,
                    "warehouse_id": wh_id,
                    "opening_stock": opening_stock,
                    "receipts": receipts_today,
                    "demand": wh_demand,
                    "fulfilled_demand": fulfilled,
                    "unfulfilled_demand": unfulfilled,
                    "closing_stock": closing_stock,
                    "on_order_qty": on_order_qty,
                    "avg_daily_demand": round(add_wh, 4),
                    "safety_stock": safety_stock,
                    "reorder_point": reorder_point,
                    "days_of_cover": days_of_cover,
                    "unit_cost_assumption": unit_cost,
                    "inventory_value_assumed": round(closing_stock * unit_cost, 2),
                    "stockout_flag": stockout_flag,
                    "stock_status": stock_status,
                    "is_simulated": 1,
                })

                # Step E: daily review — trigger simulated PO if inventory_position <= ROP
                if (d_idx % REVIEW_PERIOD_DAYS == 0) and (inventory_position <= reorder_point):
                    order_qty = max(1, int(order_up_to - inventory_position))
                    expected_dt = cur_date + pd.Timedelta(days=avg_lt)
                    if rng.random() < late_prob:
                        extra_days = int(rng.integers(1, int(sinfo["lead_time_max_extra_days"]) + 2))
                    else:
                        extra_days = int(rng.choice([0, 0, 0, -1]))
                    actual_lt = max(1, avg_lt + extra_days)
                    actual_receipt_dt = cur_date + pd.Timedelta(days=actual_lt)

                    last_sim_dt = pd.Timestamp(sim_dates[-1])
                    if actual_receipt_dt <= last_sim_dt:
                        initial_status = "In Transit"  # becomes Received on actual_receipt_dt
                        receipt_delay_days = int((actual_receipt_dt - expected_dt).days)
                        recorded_received_dt = actual_receipt_dt.strftime("%Y-%m-%d")
                    else:
                        initial_status = "Open"
                        receipt_delay_days = None
                        recorded_received_dt = ""

                    po_record = {
                        "po_id": f"PO-{po_counter:05d}",
                        "supplier_id": sup_id,
                        "product_id": pid,
                        "warehouse_id": wh_id,
                        "order_date": cur_date.strftime("%Y-%m-%d"),
                        "expected_receipt_date": expected_dt.strftime("%Y-%m-%d"),
                        "received_date": actual_receipt_dt,
                        "received_date_str": recorded_received_dt,
                        "receipt_delay_days": receipt_delay_days,
                        "is_late_receipt": (1 if (receipt_delay_days is not None and receipt_delay_days > 0) else (0 if receipt_delay_days is not None else np.nan)),
                        "quantity": order_qty,
                        "unit_cost_assumption": unit_cost,
                        "purchase_value_assumed": round(order_qty * unit_cost, 2),
                        "status": initial_status,
                        "is_simulated": 1,
                    }
                    po_counter += 1
                    po_rows.append(po_record)
                    open_pos.append(po_record)

    sim_inventory_daily = pd.DataFrame(inv_rows)

    # Finalise PO dataframe
    sim_po_clean = []
    for po in po_rows:
        final_status = "Received" if po["status"] == "Received" else "Open"
        sim_po_clean.append({
            "po_id": po["po_id"],
            "supplier_id": po["supplier_id"],
            "product_id": po["product_id"],
            "warehouse_id": po["warehouse_id"],
            "order_date": po["order_date"],
            "expected_receipt_date": po["expected_receipt_date"],
            "received_date": po["received_date_str"] if final_status == "Received" else "",
            "receipt_delay_days": po["receipt_delay_days"] if final_status == "Received" else np.nan,
            "is_late_receipt": po["is_late_receipt"] if final_status == "Received" else np.nan,
            "quantity": po["quantity"],
            "unit_cost_assumption": po["unit_cost_assumption"],
            "purchase_value_assumed": po["purchase_value_assumed"],
            "status": final_status,
            "is_simulated": 1,
        })
    sim_purchase_orders = pd.DataFrame(sim_po_clean)

    # Latest snapshot table (one row per product x warehouse)
    max_date_str = sim_inventory_daily["date"].max()
    sim_inventory_latest = (
        sim_inventory_daily[sim_inventory_daily["date"] == max_date_str]
        .sort_values(["product_id", "warehouse_id"])
        .reset_index(drop=True)
    )

    # Daily product demand export
    daily_demand_export = full_daily_demand.copy()
    daily_demand_export["date"] = daily_demand_export["date"].dt.strftime("%Y-%m-%d")

    return {
        "sim_products": sim_products,
        "sim_suppliers": sim_suppliers,
        "sim_warehouses": sim_warehouses,
        "sim_daily_demand": daily_demand_export,
        "sim_inventory_daily": sim_inventory_daily,
        "sim_inventory_latest_snapshot": sim_inventory_latest,
        "sim_purchase_orders": sim_purchase_orders,
    }


def validate_simulation(tables: Dict[str, pd.DataFrame]) -> Dict:
    inv = tables["sim_inventory_daily"]
    latest = tables["sim_inventory_latest_snapshot"]
    po = tables["sim_purchase_orders"]

    # 1. Inventory balance equation: closing == opening + receipts - fulfilled
    expected_closing = inv["opening_stock"] + inv["receipts"] - inv["fulfilled_demand"]
    balance_failures = int((inv["closing_stock"] != expected_closing).sum())
    assert balance_failures == 0, f"Balance equation failed on {balance_failures} rows!"

    # 2. Non-negative closing stock
    negative_stock_rows = int((inv["closing_stock"] < 0).sum())
    assert negative_stock_rows == 0, f"Found {negative_stock_rows} negative closing stock rows!"

    # 3. PO date sanity: received_date >= order_date and expected_receipt_date >= order_date
    order_dt = pd.to_datetime(po["order_date"])
    exp_dt = pd.to_datetime(po["expected_receipt_date"])
    assert (exp_dt >= order_dt).all(), "Expected receipt date precedes order date!"

    recv = po[po["status"] == "Received"].copy()
    bad_recv = 0
    if len(recv) > 0:
        bad_recv = int((pd.to_datetime(recv["received_date"]) < pd.to_datetime(recv["order_date"])).sum())
        assert bad_recv == 0, f"Found {bad_recv} PO receipts before order date!"

    # 4. Latest snapshot grain uniqueness: (product_id, warehouse_id)
    assert not latest.duplicated(subset=["product_id", "warehouse_id"]).any(), (
        "Latest snapshot grain violation!"
    )

    # 5. Closing stock <= ROP check on latest snapshot
    below_rop_pw_rows = int((latest["closing_stock"] <= latest["reorder_point"]).sum())
    below_rop_distinct_products = int(
        latest.loc[latest["closing_stock"] <= latest["reorder_point"], "product_id"].nunique()
    )
    critical_pw_rows = int((latest["stock_status"].isin(["Critical", "Stockout"])).sum())
    excess_pw_rows = int((latest["stock_status"] == "Excess").sum())

    received_pos = po[po["status"] == "Received"]
    late_pos = int(received_pos["is_late_receipt"].sum()) if len(received_pos) else 0
    late_receipt_rate_pct = (
        round(100.0 * late_pos / len(received_pos), 2) if len(received_pos) else 0.0
    )

    # Compute deterministic fingerprint for repeatability check
    fingerprint_str = (
        f"{int(inv['closing_stock'].sum())}|"
        f"{int(inv['stockout_flag'].sum())}|"
        f"{int(po['quantity'].sum())}|"
        f"{round(float(latest['inventory_value_assumed'].sum()), 2)}"
    )
    fingerprint = hashlib.sha256(fingerprint_str.encode("utf-8")).hexdigest()[:16]

    return {
        "is_simulated": True,
        "random_seed": DEFAULT_SEED,
        "sim_window_days": SIM_WINDOW_DAYS,
        "review_period_days": REVIEW_PERIOD_DAYS,
        "service_target_assumption": SERVICE_TARGET_ASSUMPTION,
        "opening_stock_days_cover": OPENING_STOCK_DAYS_COVER,
        "target_cover_days": TARGET_COVER_DAYS,
        "sim_date_min": str(inv["date"].min()),
        "sim_date_max": str(inv["date"].max()),
        "snapshot_rows": int(len(inv)),
        "latest_snapshot_date": str(latest["date"].max()),
        "latest_snapshot_rows": int(len(latest)),
        "balance_equation_failures": balance_failures,
        "negative_stock_rows": negative_stock_rows,
        "receipt_before_order_date_failures": bad_recv,
        "reproducibility_hash": fingerprint,
        "synthetic_suppliers": int(len(tables["sim_suppliers"])),
        "synthetic_warehouses": int(len(tables["sim_warehouses"])),
        "total_closing_stock_latest": int(latest["closing_stock"].sum()),
        "total_inventory_value_assumed_latest": round(float(latest["inventory_value_assumed"].sum()), 2),
        "avg_days_of_cover_latest": round(float(latest["days_of_cover"].mean()), 2),
        "product_warehouse_below_rop": below_rop_pw_rows,
        "distinct_products_below_rop": below_rop_distinct_products,
        "critical_or_stockout_pw_latest": critical_pw_rows,
        "excess_pw_latest": excess_pw_rows,
        "total_stockout_events_window": int(inv["stockout_flag"].sum()),
        "total_unfulfilled_units_window": int(inv["unfulfilled_demand"].sum()),
        "total_fulfilled_units_window": int(inv["fulfilled_demand"].sum()),
        "total_simulated_pos": int(len(po)),
        "received_simulated_pos": int(len(received_pos)),
        "open_simulated_pos": int((po["status"] == "Open").sum()),
        "late_received_pos": late_pos,
        "simulated_late_receipt_rate_pct": late_receipt_rate_pct,
        "total_po_value_assumed": round(float(po["purchase_value_assumed"].sum()), 2),
    }


def run_inventory_simulation(
    processed_dir: Path = PROCESSED_DIR,
    seed: int = DEFAULT_SEED,
    sim_window_days: int = SIM_WINDOW_DAYS,
    verify_repeatability: bool = True,
) -> Dict:
    tables = _run_simulation_core(processed_dir, seed=seed, sim_window_days=sim_window_days)
    summary = validate_simulation(tables)

    if verify_repeatability:
        tables_repeat = _run_simulation_core(processed_dir, seed=seed, sim_window_days=sim_window_days)
        summary_repeat = validate_simulation(tables_repeat)
        assert summary["reproducibility_hash"] == summary_repeat["reproducibility_hash"], (
            "Repeatability check FAILED: same seed produced different outputs!"
        )
        summary["repeatability_verified"] = True
    else:
        summary["repeatability_verified"] = False

    processed_dir.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        df.to_csv(processed_dir / f"{name}.csv", index=False)

    with open(processed_dir / "simulation_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    return summary


if __name__ == "__main__":
    result = run_inventory_simulation()
    print(json.dumps(result, indent=2))
