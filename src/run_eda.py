"""Generate EDA charts, Power BI-style dashboard previews, and measured metrics JSON.

Every chart distinguishes observed/demo order data from SIMULATED inventory/supplier data.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
FIGURES_DIR = PROJECT_ROOT / "reports" / "figures"
SCREENSHOTS_DIR = PROJECT_ROOT / "powerbi" / "screenshots"

# Consistent executive colour palette
NAVY = "#1B365D"
SLATE = "#334E68"
BLUE = "#2B6CB0"
TEAL = "#0D9488"
AMBER = "#D97706"
RED = "#C53030"
GREEN = "#2F855A"
GRAY = "#718096"
LIGHT_BG = "#F7F9FC"
CARD_BG = "#FFFFFF"
BORDER = "#E2E8F0"

STATUS_COLORS = {
    "Healthy": GREEN,
    "Excess": BLUE,
    "Below ROP": AMBER,
    "Critical": "#E53E3E",
    "Stockout": "#742A2A",
}

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.edgecolor": "#CBD5E0",
    "axes.linewidth": 0.8,
    "axes.titlesize": 11,
    "axes.titleweight": "bold",
    "axes.titlecolor": NAVY,
    "axes.labelsize": 9,
    "axes.labelcolor": SLATE,
    "xtick.color": SLATE,
    "ytick.color": SLATE,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
    "grid.color": "#E2E8F0",
    "grid.linewidth": 0.6,
    "figure.facecolor": LIGHT_BG,
    "axes.facecolor": CARD_BG,
})


def _fmt_curr(val: float) -> str:
    if abs(val) >= 1_000_000:
        return f"${val/1_000_000:.2f}M"
    if abs(val) >= 1_000:
        return f"${val/1_000:.1f}K"
    return f"${val:,.0f}"


def _draw_kpi_card(ax, title: str, value: str, subtitle: str = "", accent: str = NAVY):
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    rect = plt.Rectangle((0.02, 0.05), 0.96, 0.90, facecolor=CARD_BG, edgecolor=BORDER, linewidth=1.2)
    ax.add_patch(rect)
    bar = plt.Rectangle((0.02, 0.88), 0.96, 0.07, facecolor=accent, edgecolor="none")
    ax.add_patch(bar)
    ax.text(0.08, 0.69, title, fontsize=8.5, color=GRAY, fontweight="bold", va="center")
    ax.text(0.08, 0.40, value, fontsize=15.5, color=NAVY, fontweight="bold", va="center")
    if subtitle:
        ax.text(0.08, 0.16, subtitle, fontsize=7.2, color=SLATE, va="center")


def generate_eda_and_previews(
    processed_dir: Path = PROCESSED_DIR,
    figures_dir: Path = FIGURES_DIR,
    screenshots_dir: Path = SCREENSHOTS_DIR,
) -> Dict:
    figures_dir.mkdir(parents=True, exist_ok=True)
    screenshots_dir.mkdir(parents=True, exist_ok=True)

    orders = pd.read_csv(processed_dir / "orders_cleaned.csv", parse_dates=["order_date", "order_month_start"])
    fact_oi = pd.read_csv(processed_dir / "fact_order_items.csv", parse_dates=["order_date"])
    fact_del = pd.read_csv(processed_dir / "fact_delivery.csv", parse_dates=["order_date"])
    dim_prod = pd.read_csv(processed_dir / "dim_product.csv")
    sim_inv = pd.read_csv(processed_dir / "sim_inventory_daily.csv", parse_dates=["date"])
    sim_latest = pd.read_csv(processed_dir / "sim_inventory_latest_snapshot.csv", parse_dates=["date"])
    sim_sup = pd.read_csv(processed_dir / "sim_suppliers.csv")
    sim_prod = pd.read_csv(processed_dir / "sim_products.csv")
    sim_po = pd.read_csv(processed_dir / "sim_purchase_orders.csv", parse_dates=["order_date", "expected_receipt_date"])

    with open(processed_dir / "data_quality_summary.json", encoding="utf-8") as f:
        dq = json.load(f)
    with open(processed_dir / "simulation_summary.json", encoding="utf-8") as f:
        sim_sum = json.load(f)

    is_demo = bool(dq.get("is_demo_data", False))
    src_badge = "SYNTHETIC DEMO ORDERS" if is_demo else "HISTORICAL DATACO ORDERS"

    # Enrich fact_oi with category/product names
    oi = fact_oi.merge(dim_prod[["product_id", "product_name", "category_name"]], on="product_id", how="left")
    oi["month_start"] = oi["order_date"].dt.to_period("M").dt.to_timestamp()
    latest_en = sim_latest.merge(dim_prod[["product_id", "product_name", "category_name"]], on="product_id", how="left")

    # Precompute common series
    monthly = oi.groupby("month_start", as_index=False).agg(sales=("sales", "sum"), profit=("profit", "sum"))
    cat_perf = oi.groupby("category_name", as_index=False).agg(sales=("sales", "sum"), profit=("profit", "sum")).sort_values("sales")
    reg_perf = oi.groupby("order_region", as_index=False).agg(sales=("sales", "sum"), profit=("profit", "sum")).sort_values("profit")
    top_prods_rev = oi.groupby("product_name", as_index=False).agg(sales=("sales", "sum"), qty=("order_item_quantity", "sum")).sort_values("sales", ascending=False).head(10)
    top_prods_qty = oi.groupby("product_name", as_index=False)["order_item_quantity"].sum().sort_values("order_item_quantity", ascending=False).head(10)

    del_status = fact_del["delivery_status"].value_counts()
    delivered_mask = fact_del["is_delivered"] == 1
    ship_late = (
        fact_del.groupby("shipping_mode", as_index=False)
        .agg(
            total_orders=("order_id", "nunique"),
            delivered_orders=("is_delivered", "sum"),
            canceled_orders=("is_canceled", "sum"),
            late_orders=("is_late", "sum"),
            on_time_or_advance_orders=("is_on_time_or_advance", "sum"),
        )
    )
    ship_avg_days = (
        fact_del.loc[delivered_mask]
        .groupby("shipping_mode", as_index=False)
        .agg(
            avg_real_days=("days_for_shipping_real", "mean"),
            avg_sched_days=("days_for_shipment_scheduled", "mean"),
        )
    )
    ship_late = ship_late.merge(ship_avg_days, on="shipping_mode", how="left")
    ship_late["late_pct"] = np.where(
        ship_late["delivered_orders"] > 0,
        100.0 * ship_late["late_orders"] / ship_late["delivered_orders"],
        0.0,
    )
    ship_late["cancellation_rate_pct"] = np.where(
        ship_late["total_orders"] > 0,
        100.0 * ship_late["canceled_orders"] / ship_late["total_orders"],
        0.0,
    )
    ship_late["on_time_or_advance_pct"] = np.where(
        ship_late["delivered_orders"] > 0,
        100.0 * ship_late["on_time_or_advance_orders"] / ship_late["delivered_orders"],
        0.0,
    )
    ship_late = ship_late.sort_values("late_pct", ascending=False)

    reg_late = (
        fact_del.groupby("order_region", as_index=False)
        .agg(
            total_orders=("order_id", "nunique"),
            delivered_orders=("is_delivered", "sum"),
            canceled_orders=("is_canceled", "sum"),
            late_orders=("is_late", "sum"),
        )
    )
    reg_late["late_pct"] = np.where(
        reg_late["delivered_orders"] > 0,
        100.0 * reg_late["late_orders"] / reg_late["delivered_orders"],
        0.0,
    )
    reg_late["cancellation_rate_pct"] = np.where(
        reg_late["total_orders"] > 0,
        100.0 * reg_late["canceled_orders"] / reg_late["total_orders"],
        0.0,
    )
    reg_late = reg_late.sort_values("late_pct", ascending=False)

    fact_del["month_start"] = fact_del["order_date"].dt.to_period("M").dt.to_timestamp()
    monthly_delay = (
        fact_del.loc[delivered_mask]
        .groupby("month_start", as_index=False)
        .agg(
            avg_delay=("shipping_delay_days", "mean"),
            late_pct=("is_late", lambda s: 100.0 * s.mean()),
        )
    )

    # ------------------------------------------------------------------
    # PART A: Individual EDA charts (reports/figures/)
    # ------------------------------------------------------------------

    # 1. Monthly revenue
    fig, ax = plt.subplots(figsize=(10.5, 4.5))
    ax.plot(monthly["month_start"], monthly["sales"], marker="o", markersize=4, color=BLUE, linewidth=2.2)
    ax.fill_between(monthly["month_start"], monthly["sales"], alpha=0.10, color=BLUE)
    ax.set_title(f"Monthly Sales Revenue ({dq['date_min']} to {dq['date_max']})  |  {src_badge}")
    ax.set_xlabel("Month")
    ax.set_ylabel("Sales Amount (Source Currency)")
    ax.yaxis.set_major_formatter(mticker.StrMethodFormatter("${x:,.0f}"))
    ax.grid(True, axis="y", linestyle="--", alpha=0.6)
    fig.tight_layout()
    fig.savefig(figures_dir / "01_monthly_revenue.png", dpi=150)
    plt.close(fig)

    # 2. Revenue by category
    fig, ax = plt.subplots(figsize=(9.5, 4.6))
    bars = ax.barh(cat_perf["category_name"], cat_perf["sales"], color=TEAL)
    ax.set_title(f"Total Sales Revenue by Category  |  {src_badge}")
    ax.set_xlabel("Sales Amount (Source Currency)")
    ax.xaxis.set_major_formatter(mticker.StrMethodFormatter("${x:,.0f}"))
    for bar in bars:
        ax.text(bar.get_width() * 1.01, bar.get_y() + bar.get_height()/2, _fmt_curr(bar.get_width()), va="center", fontsize=8, color=NAVY)
    ax.set_xlim(0, cat_perf["sales"].max() * 1.15)
    ax.grid(True, axis="x", linestyle="--", alpha=0.6)
    fig.tight_layout()
    fig.savefig(figures_dir / "02_revenue_by_category.png", dpi=150)
    plt.close(fig)

    # 3. Profit by region
    fig, ax = plt.subplots(figsize=(9.8, 4.6))
    colors = [GREEN if v >= 0 else RED for v in reg_perf["profit"]]
    bars = ax.barh(reg_perf["order_region"], reg_perf["profit"], color=colors)
    ax.set_title(f"Total Profit by Order Region  |  {src_badge}")
    ax.set_xlabel("Profit (Source Currency)")
    ax.xaxis.set_major_formatter(mticker.StrMethodFormatter("${x:,.0f}"))
    ax.axvline(0, color=SLATE, linewidth=0.9)
    for bar in bars:
        w = bar.get_width()
        ax.text(w + (reg_perf["profit"].abs().max() * 0.015), bar.get_y() + bar.get_height()/2, _fmt_curr(w), va="center", fontsize=8, color=NAVY)
    ax.grid(True, axis="x", linestyle="--", alpha=0.6)
    fig.tight_layout()
    fig.savefig(figures_dir / "03_profit_by_region.png", dpi=150)
    plt.close(fig)

    # 4. Delivery status distribution
    fig, ax = plt.subplots(figsize=(8.8, 4.4))
    ds_colors = [RED if "Late" in k else (GREEN if "Advance" in k else (TEAL if "time" in k else GRAY)) for k in del_status.index]
    bars = ax.bar(del_status.index, del_status.values, color=ds_colors)
    ax.set_title(f"Order Delivery Status Distribution (Distinct Orders = {dq['distinct_orders']:,})  |  {src_badge}")
    ax.set_ylabel("Distinct Orders")
    for bar in bars:
        pct = 100.0 * bar.get_height() / len(fact_del)
        ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 18, f"{int(bar.get_height()):,}\n({pct:.1f}%)", ha="center", va="bottom", fontsize=8, color=NAVY)
    ax.set_ylim(0, del_status.max() * 1.18)
    ax.grid(True, axis="y", linestyle="--", alpha=0.6)
    fig.tight_layout()
    fig.savefig(figures_dir / "04_delivery_status_distribution.png", dpi=150)
    plt.close(fig)

    # 5. Shipping delay distribution
    fig, axes = plt.subplots(1, 2, figsize=(10.8, 4.3))
    delays = fact_del["shipping_delay_days"].dropna()
    bins = np.arange(int(delays.min()) - 0.5, int(delays.max()) + 1.5, 1)
    axes[0].hist(delays, bins=bins, color=BLUE, edgecolor="white", alpha=0.85)
    axes[0].axvline(0, color=RED, linestyle="--", linewidth=1.2, label="On-time (0 days)")
    axes[0].set_title("Shipping Delay Histogram (Days)")
    axes[0].set_xlabel("Actual − Scheduled Days")
    axes[0].set_ylabel("Distinct Orders")
    axes[0].legend(fontsize=8)
    axes[0].grid(True, axis="y", linestyle="--", alpha=0.5)

    modes_order = ship_late["shipping_mode"].tolist()
    data_box = [fact_del.loc[fact_del["shipping_mode"] == m, "shipping_delay_days"].dropna() for m in modes_order]
    bp = axes[1].boxplot(data_box, tick_labels=modes_order, patch_artist=True)
    for patch in bp["boxes"]:
        patch.set_facecolor("#BEE3F8")
        patch.set_edgecolor(BLUE)
    axes[1].axhline(0, color=RED, linestyle="--", linewidth=1.1)
    axes[1].set_title("Shipping Delay by Mode")
    axes[1].set_ylabel("Actual − Scheduled Days")
    axes[1].tick_params(axis="x", rotation=15)
    axes[1].grid(True, axis="y", linestyle="--", alpha=0.5)
    fig.suptitle(f"Shipping Delay Spread Analysis  |  {src_badge}", fontweight="bold", color=NAVY, y=1.01)
    fig.tight_layout()
    fig.savefig(figures_dir / "05_shipping_delay_distribution.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

    # 6. Discount vs Profit scatter
    fig, ax = plt.subplots(figsize=(9.5, 4.6))
    sample_oi = oi.sample(n=min(1500, len(oi)), random_state=42)
    sc = ax.scatter(
        sample_oi["order_item_discount_rate"] * 100,
        sample_oi["profit"],
        c=np.where(sample_oi["profit"] >= 0, TEAL, RED),
        alpha=0.45,
        s=22,
        edgecolors="none",
    )
    # Linear trend line
    x_vals = oi["order_item_discount_rate"].values * 100
    y_vals = oi["profit"].values
    slope, intercept = np.polyfit(x_vals, y_vals, 1)
    xs = np.linspace(x_vals.min(), x_vals.max(), 50)
    ax.plot(xs, slope * xs + intercept, color=NAVY, linewidth=2, linestyle="--", label=f"Trend (slope = {slope:.2f}/pct pt)")
    ax.axhline(0, color=SLATE, linewidth=0.9)
    corr = float(np.corrcoef(x_vals, y_vals)[0, 1])
    ax.set_title(f"Discount Rate vs Line-Item Profit (r = {corr:.2f})  |  {src_badge}")
    ax.set_xlabel("Discount Rate (%)")
    ax.set_ylabel("Profit (Source Currency)")
    ax.yaxis.set_major_formatter(mticker.StrMethodFormatter("${x:,.0f}"))
    ax.legend(fontsize=8)
    ax.grid(True, linestyle="--", alpha=0.5)
    fig.tight_layout()
    fig.savefig(figures_dir / "06_discount_vs_profit.png", dpi=150)
    plt.close(fig)

    # 7. Late delivery rate by shipping mode
    fig, ax = plt.subplots(figsize=(9.0, 4.3))
    bars = ax.bar(ship_late["shipping_mode"], ship_late["late_pct"], color=[RED if p >= 60 else (AMBER if p >= 45 else TEAL) for p in ship_late["late_pct"]])
    ax.set_title(f"Late Delivery Share by Shipping Mode (Distinct Orders)  |  {src_badge}")
    ax.set_ylabel("Late Delivery Rate (%)")
    ax.set_ylim(0, 105)
    for bar in bars:
        ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 2, f"{bar.get_height():.1f}%", ha="center", fontsize=9, fontweight="bold", color=NAVY)
    ax.grid(True, axis="y", linestyle="--", alpha=0.6)
    fig.tight_layout()
    fig.savefig(figures_dir / "07_late_rate_by_shipping_mode.png", dpi=150)
    plt.close(fig)

    # 8. Top 10 products by demand quantity
    fig, ax = plt.subplots(figsize=(10.2, 4.8))
    tp = top_prods_qty.iloc[::-1]
    ax.barh(tp["product_name"].str[:38], tp["order_item_quantity"], color=NAVY)
    ax.set_title(f"Top 10 Products by Observed Unit Demand  |  {src_badge}")
    ax.set_xlabel("Total Units Ordered")
    ax.grid(True, axis="x", linestyle="--", alpha=0.6)
    fig.tight_layout()
    fig.savefig(figures_dir / "08_top_demand_products.png", dpi=150)
    plt.close(fig)

    # 9. Simulated products below ROP (latest snapshot)
    below = latest_en[latest_en["closing_stock"] <= latest_en["reorder_point"]].copy()
    below["label"] = below["product_name"].str[:24] + " | " + below["warehouse_id"]
    below["gap"] = below["closing_stock"] - below["reorder_point"]
    below_plot = below.sort_values("gap").head(12)
    fig, ax = plt.subplots(figsize=(10.5, 5.0))
    if len(below_plot) > 0:
        y = np.arange(len(below_plot))
        h = 0.36
        ax.barh(y - h/2, below_plot["closing_stock"], height=h, color=RED, label="Closing Stock (Simulated)")
        ax.barh(y + h/2, below_plot["reorder_point"], height=h, color=BLUE, alpha=0.8, label="Reorder Point (ROP)")
        ax.set_yticks(y)
        ax.set_yticklabels(below_plot["label"])
        ax.legend(fontsize=8)
    else:
        ax.text(0.5, 0.5, "No items below ROP on latest snapshot date", ha="center", va="center")
    ax.set_title(f"SIMULATED INVENTORY: Product-Warehouse Pairs Below ROP (Snapshot: {sim_sum['latest_snapshot_date']})")
    ax.set_xlabel("Units")
    ax.grid(True, axis="x", linestyle="--", alpha=0.6)
    fig.tight_layout()
    fig.savefig(figures_dir / "09_sim_below_rop.png", dpi=150)
    plt.close(fig)

    # 10. Simulated stockout events over time
    so_daily = sim_inv.groupby("date", as_index=False)["stockout_flag"].sum()
    so_daily["month_start"] = so_daily["date"].dt.to_period("M").dt.to_timestamp()
    so_monthly = so_daily.groupby("month_start", as_index=False)["stockout_flag"].sum()
    fig, ax = plt.subplots(figsize=(9.8, 4.4))
    ax.plot(so_monthly["month_start"], so_monthly["stockout_flag"], marker="o", color=RED, linewidth=2.2)
    ax.fill_between(so_monthly["month_start"], so_monthly["stockout_flag"], alpha=0.12, color=RED)
    ax.set_title("SIMULATED INVENTORY: Monthly Stockout Events (Product × Warehouse × Day)")
    ax.set_xlabel("Month")
    ax.set_ylabel("Simulated Stockout Events")
    ax.grid(True, axis="y", linestyle="--", alpha=0.6)
    fig.tight_layout()
    fig.savefig(figures_dir / "10_sim_stockout_trend.png", dpi=150)
    plt.close(fig)

    # ------------------------------------------------------------------
    # PART B: 5 Power BI-Style Dashboard Preview PNGs
    # ------------------------------------------------------------------

    # Page 1: Executive Overview
    fig = plt.figure(figsize=(14.5, 8.2), facecolor=LIGHT_BG)
    gs = gridspec.GridSpec(3, 6, figure=fig, height_ratios=[0.65, 1.85, 1.75], hspace=0.48, wspace=0.80,
                           left=0.11, right=0.97, top=0.89, bottom=0.07)
    fig.text(0.04, 0.945, "PAGE 1 — EXECUTIVE OVERVIEW", fontsize=15, fontweight="bold", color=NAVY)
    fig.text(0.04, 0.916, f"Observed/Demo Orders ({dq['date_min']} to {dq['date_max']}) + Clearly Labelled SIMULATED Inventory Snapshot ({sim_sum['latest_snapshot_date']})",
             fontsize=9.5, color=SLATE)
    fig.text(0.97, 0.942, src_badge, fontsize=8.5, fontweight="bold", color="white", ha="right",
             bbox=dict(boxstyle="round,pad=0.35", facecolor=NAVY, edgecolor="none"))

    _draw_kpi_card(fig.add_subplot(gs[0, 0]), "TOTAL REVENUE", _fmt_curr(dq["total_sales"]), f"{dq['distinct_order_items']:,} order items", BLUE)
    _draw_kpi_card(fig.add_subplot(gs[0, 1]), "TOTAL PROFIT", _fmt_curr(dq["total_profit"]), f"{dq['profit_margin_pct']:.1f}% margin", GREEN)
    _draw_kpi_card(fig.add_subplot(gs[0, 2]), "DISTINCT ORDERS", f"{dq['distinct_orders']:,}", "Unique order_id", NAVY)
    _draw_kpi_card(fig.add_subplot(gs[0, 3]), "LATE DELIVERY RATE", f"{dq['late_delivery_rate_pct']:.1f}%", f"{dq['late_orders']:,} late orders", RED)
    _draw_kpi_card(fig.add_subplot(gs[0, 4]), "INV. VALUE (SIM)", _fmt_curr(sim_sum["total_inventory_value_assumed_latest"]), "Assumed unit cost", AMBER)
    _draw_kpi_card(fig.add_subplot(gs[0, 5]), "BELOW ROP (SIM)", f"{sim_sum['product_warehouse_below_rop']}", f"Prod×WH | {sim_sum['distinct_products_below_rop']} SKUs", RED)

    ax1 = fig.add_subplot(gs[1, :4])
    ax1.plot(monthly["month_start"], monthly["sales"], marker="o", markersize=3.5, color=BLUE, linewidth=2)
    ax1.fill_between(monthly["month_start"], monthly["sales"], alpha=0.10, color=BLUE)
    ax1.set_title("Monthly Revenue Trend")
    ax1.yaxis.set_major_formatter(mticker.StrMethodFormatter("${x:,.0f}"))
    ax1.grid(True, axis="y", linestyle="--", alpha=0.5)

    ax2 = fig.add_subplot(gs[1, 4:])
    st_counts = latest_en["stock_status"].value_counts()
    ax2.bar(st_counts.index, st_counts.values, color=[STATUS_COLORS.get(k, GRAY) for k in st_counts.index])
    ax2.set_title("SIMULATED Inventory Status\n(Latest Snapshot, Prod×WH)")
    ax2.tick_params(axis="x", rotation=20)
    ax2.grid(True, axis="y", linestyle="--", alpha=0.5)

    ax3 = fig.add_subplot(gs[2, :3])
    ax3.barh(cat_perf["category_name"], cat_perf["sales"], color=TEAL)
    ax3.set_title("Revenue by Category")
    ax3.xaxis.set_major_formatter(mticker.StrMethodFormatter("${x:,.0f}"))
    ax3.grid(True, axis="x", linestyle="--", alpha=0.5)

    ax4 = fig.add_subplot(gs[2, 3:])
    ax4.barh(reg_perf["order_region"], reg_perf["profit"], color=[GREEN if v >= 0 else RED for v in reg_perf["profit"]])
    ax4.set_title("Profit by Region")
    ax4.xaxis.set_major_formatter(mticker.StrMethodFormatter("${x:,.0f}"))
    ax4.grid(True, axis="x", linestyle="--", alpha=0.5)

    fig.savefig(screenshots_dir / "01_executive_overview.png", dpi=140)
    plt.close(fig)

    # Page 2: Inventory Intelligence (SIMULATED)
    fig = plt.figure(figsize=(14.5, 8.2), facecolor=LIGHT_BG)
    gs = gridspec.GridSpec(3, 5, figure=fig, height_ratios=[0.65, 1.85, 1.75], hspace=0.48, wspace=0.95,
                           left=0.17, right=0.97, top=0.89, bottom=0.07)
    fig.text(0.04, 0.945, "PAGE 2 — INVENTORY INTELLIGENCE", fontsize=15, fontweight="bold", color=NAVY)
    fig.text(0.04, 0.916, f"Latest Snapshot: {sim_sum['latest_snapshot_date']}  |  Simulation Window: {sim_sum['sim_date_min']} to {sim_sum['sim_date_max']}  |  Seed: {sim_sum['random_seed']}",
             fontsize=9.5, color=SLATE)
    fig.text(0.97, 0.942, "SIMULATED DEMO DATA", fontsize=9, fontweight="bold", color="white", ha="right",
             bbox=dict(boxstyle="round,pad=0.38", facecolor=RED, edgecolor="none"))

    _draw_kpi_card(fig.add_subplot(gs[0, 0]), "AVAILABLE STOCK (SIM)", f"{sim_sum['total_closing_stock_latest']:,}", "Closing units (latest)", NAVY)
    _draw_kpi_card(fig.add_subplot(gs[0, 1]), "INV. VALUE (ASSUMED)", _fmt_curr(sim_sum["total_inventory_value_assumed_latest"]), "Closing × assumed cost", BLUE)
    _draw_kpi_card(fig.add_subplot(gs[0, 2]), "BELOW ROP (PROD×WH)", f"{sim_sum['product_warehouse_below_rop']}", f"{sim_sum['distinct_products_below_rop']} distinct SKUs", AMBER)
    _draw_kpi_card(fig.add_subplot(gs[0, 3]), "CRITICAL / STOCKOUT", f"{sim_sum['critical_or_stockout_pw_latest']}", "Prod×WH latest snapshot", RED)
    _draw_kpi_card(fig.add_subplot(gs[0, 4]), "AVG DAYS OF COVER", f"{sim_sum['avg_days_of_cover_latest']:.1f} d", "Based on ADD", TEAL)

    ax1 = fig.add_subplot(gs[1, :3])
    if len(below_plot) > 0:
        bp_small = below_plot.head(8)
        y = np.arange(len(bp_small))
        ax1.barh(y - 0.18, bp_small["closing_stock"], height=0.34, color=RED, label="Closing Stock")
        ax1.barh(y + 0.18, bp_small["reorder_point"], height=0.34, color=BLUE, alpha=0.85, label="ROP")
        ax1.set_yticks(y)
        ax1.set_yticklabels((bp_small["product_name"].str[:16] + " | " + bp_small["warehouse_id"]), fontsize=7.5)
        ax1.legend(fontsize=7.5, loc="lower right")
    ax1.set_title("Closing Stock vs Reorder Point (Lowest Gap, Simulated)")
    ax1.grid(True, axis="x", linestyle="--", alpha=0.5)

    ax2 = fig.add_subplot(gs[1, 3:])
    cat_st = pd.crosstab(latest_en["category_name"], latest_en["stock_status"])
    bottom = np.zeros(len(cat_st))
    for st in ["Stockout", "Critical", "Below ROP", "Healthy", "Excess"]:
        if st in cat_st.columns:
            ax2.barh(cat_st.index, cat_st[st], left=bottom, color=STATUS_COLORS[st], label=st)
            bottom += cat_st[st].values
    ax2.set_title("Stock Status by Category (Prod×WH)")
    ax2.legend(fontsize=7, loc="lower right")
    ax2.grid(True, axis="x", linestyle="--", alpha=0.5)

    ax3 = fig.add_subplot(gs[2, :3])
    daily_tot = sim_inv.groupby("date", as_index=False)["closing_stock"].sum()
    ax3.plot(daily_tot["date"], daily_tot["closing_stock"], color=TEAL, linewidth=1.8)
    ax3.set_title("Total Daily Closing Stock Movement (Simulated, All Warehouses)")
    ax3.yaxis.set_major_formatter(mticker.StrMethodFormatter("{x:,.0f}"))
    ax3.grid(True, axis="y", linestyle="--", alpha=0.5)

    ax4 = fig.add_subplot(gs[2, 3:])
    ax4.plot(so_monthly["month_start"], so_monthly["stockout_flag"], marker="o", color=RED, linewidth=2)
    ax4.set_title("Monthly Simulated Stockout Events")
    ax4.tick_params(axis="x", rotation=20)
    ax4.grid(True, axis="y", linestyle="--", alpha=0.5)

    fig.savefig(screenshots_dir / "02_inventory_intelligence_simulated.png", dpi=140)
    plt.close(fig)

    # Page 3: Sales & Profitability
    fig = plt.figure(figsize=(14.5, 8.2), facecolor=LIGHT_BG)
    gs = gridspec.GridSpec(3, 5, figure=fig, height_ratios=[0.65, 1.85, 1.75], hspace=0.48, wspace=0.95,
                           left=0.11, right=0.97, top=0.89, bottom=0.07)
    fig.text(0.04, 0.945, "PAGE 3 — SALES & PROFITABILITY", fontsize=15, fontweight="bold", color=NAVY)
    fig.text(0.04, 0.916, f"Line-item sales & profit grain ({dq['distinct_order_items']:,} items, {dq['distinct_orders']:,} distinct orders)", fontsize=9.5, color=SLATE)
    fig.text(0.97, 0.942, src_badge, fontsize=8.5, fontweight="bold", color="white", ha="right",
             bbox=dict(boxstyle="round,pad=0.35", facecolor=NAVY, edgecolor="none"))

    total_disc = float(oi["order_item_discount"].sum())
    _draw_kpi_card(fig.add_subplot(gs[0, 0]), "GROSS SALES", _fmt_curr(dq["total_sales"]), "Source currency", BLUE)
    _draw_kpi_card(fig.add_subplot(gs[0, 1]), "TOTAL PROFIT", _fmt_curr(dq["total_profit"]), "Order item profit", GREEN)
    _draw_kpi_card(fig.add_subplot(gs[0, 2]), "PROFIT MARGIN", f"{dq['profit_margin_pct']:.1f}%", "Profit / Gross Sales", TEAL)
    _draw_kpi_card(fig.add_subplot(gs[0, 3]), "DISTINCT ORDERS", f"{dq['distinct_orders']:,}", f"Avg {dq['distinct_order_items']/dq['distinct_orders']:.2f} items/order", NAVY)
    _draw_kpi_card(fig.add_subplot(gs[0, 4]), "TOTAL DISCOUNTS", _fmt_curr(total_disc), f"{100*total_disc/dq['total_sales']:.1f}% of sales", AMBER)

    ax1 = fig.add_subplot(gs[1, :3])
    ax1.plot(monthly["month_start"], monthly["sales"], marker="o", markersize=3.5, color=BLUE, label="Sales")
    ax1.plot(monthly["month_start"], monthly["profit"], marker="s", markersize=3, color=GREEN, label="Profit")
    ax1.set_title("Monthly Sales vs Profit")
    ax1.yaxis.set_major_formatter(mticker.StrMethodFormatter("${x:,.0f}"))
    ax1.legend(fontsize=8)
    ax1.grid(True, axis="y", linestyle="--", alpha=0.5)

    ax2 = fig.add_subplot(gs[1, 3:])
    tp_r = top_prods_rev.head(8).iloc[::-1]
    ax2.barh(tp_r["product_name"].str[:20], tp_r["sales"], color=NAVY)
    ax2.set_title("Top 8 Products by Revenue")
    ax2.xaxis.set_major_formatter(mticker.StrMethodFormatter("${x:,.0f}"))
    ax2.grid(True, axis="x", linestyle="--", alpha=0.5)

    ax3 = fig.add_subplot(gs[2, :2])
    ax3.barh(cat_perf["category_name"], cat_perf["sales"], color=TEAL)
    ax3.set_title("Category Revenue")
    ax3.xaxis.set_major_formatter(mticker.StrMethodFormatter("${x:,.0f}"))
    ax3.grid(True, axis="x", linestyle="--", alpha=0.5)

    ax4 = fig.add_subplot(gs[2, 2:])
    ax4.scatter(sample_oi["order_item_discount_rate"] * 100, sample_oi["profit"],
                c=np.where(sample_oi["profit"] >= 0, TEAL, RED), alpha=0.4, s=18)
    ax4.axhline(0, color=SLATE, linewidth=0.9)
    ax4.set_title(f"Discount Rate vs Profit (r = {corr:.2f})")
    ax4.set_xlabel("Discount Rate (%)")
    ax4.set_ylabel("Profit")
    ax4.grid(True, linestyle="--", alpha=0.5)

    fig.savefig(screenshots_dir / "03_sales_profitability.png", dpi=140)
    plt.close(fig)

    # Page 4: Supplier Performance (SIMULATED)
    po_sup = sim_po.merge(sim_sup[["supplier_id", "supplier_name", "assumed_lead_time_days"]], on="supplier_id", how="left")
    sup_summary = (
        po_sup.groupby(["supplier_id", "supplier_name", "assumed_lead_time_days"], as_index=False)
        .agg(
            total_pos=("po_id", "count"),
            received_pos=("status", lambda s: int((s == "Received").sum())),
            late_pos=("is_late_receipt", lambda s: int(s.fillna(0).sum())),
            avg_delay=("receipt_delay_days", "mean"),
            po_value=("purchase_value_assumed", "sum"),
        )
    )
    sup_summary["late_rate_pct"] = 100.0 * sup_summary["late_pos"] / sup_summary["received_pos"].replace(0, np.nan)
    sup_summary = sup_summary.sort_values("assumed_lead_time_days", ascending=False)

    fig = plt.figure(figsize=(14.5, 8.2), facecolor=LIGHT_BG)
    gs = gridspec.GridSpec(3, 4, figure=fig, height_ratios=[0.65, 1.85, 1.75], hspace=0.48, wspace=0.45,
                           left=0.13, right=0.97, top=0.89, bottom=0.07)
    fig.text(0.04, 0.945, "PAGE 4 — SUPPLIER PERFORMANCE", fontsize=15, fontweight="bold", color=NAVY)
    fig.text(0.04, 0.916, "Synthetic supplier IDs & simulated purchase orders only — NOT real vendor performance", fontsize=9.5, color=SLATE)
    fig.text(0.97, 0.942, "SIMULATED DEMO DATA", fontsize=9, fontweight="bold", color="white", ha="right",
             bbox=dict(boxstyle="round,pad=0.38", facecolor=RED, edgecolor="none"))

    _draw_kpi_card(fig.add_subplot(gs[0, 0]), "SYNTHETIC SUPPLIERS", f"{sim_sum['synthetic_suppliers']}", "Generated IDs (SUP-*)", NAVY)
    _draw_kpi_card(fig.add_subplot(gs[0, 1]), "SIMULATED POs", f"{sim_sum['total_simulated_pos']:,}", f"{sim_sum['received_simulated_pos']} received / {sim_sum['open_simulated_pos']} open", BLUE)
    _draw_kpi_card(fig.add_subplot(gs[0, 2]), "AVG ASSUMED LT", f"{sim_sup['assumed_lead_time_days'].mean():.1f} d", "Across 6 suppliers", AMBER)
    _draw_kpi_card(fig.add_subplot(gs[0, 3]), "SIM LATE RECEIPT %", f"{sim_sum['simulated_late_receipt_rate_pct']:.1f}%", f"{sim_sum['late_received_pos']} late POs", RED)

    ax1 = fig.add_subplot(gs[1, :2])
    ax1.barh(sup_summary["supplier_id"] + " " + sup_summary["supplier_name"].str.split(" ").str[0], sup_summary["assumed_lead_time_days"], color=BLUE)
    ax1.set_title("Assumed Lead Time by Supplier (Days)")
    ax1.grid(True, axis="x", linestyle="--", alpha=0.5)

    ax2 = fig.add_subplot(gs[1, 2:])
    po_st = sim_po["status"].value_counts()
    ax2.bar(po_st.index, po_st.values, color=[GREEN if k == "Received" else AMBER for k in po_st.index])
    ax2.set_title("Simulated PO Status Distribution")
    ax2.set_ylim(0, po_st.max() * 1.18)
    for idx, v in enumerate(po_st.values):
        ax2.text(idx, v + po_st.max() * 0.03, f"{v:,}", ha="center", fontweight="bold", fontsize=9, color=NAVY)
    ax2.grid(True, axis="y", linestyle="--", alpha=0.5)

    ax3 = fig.add_subplot(gs[2, :2])
    ax3.barh(sup_summary["supplier_id"], sup_summary["avg_delay"].fillna(0), color=RED)
    ax3.set_title("Simulated Avg Receipt Delay (Days vs Expected)")
    ax3.grid(True, axis="x", linestyle="--", alpha=0.5)

    ax4 = fig.add_subplot(gs[2, 2:])
    ax4.barh(sup_summary["supplier_id"], sup_summary["po_value"], color=TEAL)
    ax4.set_title("Simulated PO Value (Assumed Unit Cost)")
    ax4.xaxis.set_major_formatter(mticker.StrMethodFormatter("${x:,.0f}"))
    ax4.grid(True, axis="x", linestyle="--", alpha=0.5)

    fig.savefig(screenshots_dir / "04_supplier_performance_simulated.png", dpi=140)
    plt.close(fig)

    # Page 5: Delivery Performance (excludes cancelled orders from delivered denominator!)
    fig = plt.figure(figsize=(14.5, 8.2), facecolor=LIGHT_BG)
    gs = gridspec.GridSpec(3, 5, figure=fig, height_ratios=[0.65, 1.85, 1.75], hspace=0.48, wspace=0.42,
                           left=0.06, right=0.97, top=0.89, bottom=0.07)
    fig.text(0.06, 0.945, "PAGE 5 — DELIVERY PERFORMANCE", fontsize=15, fontweight="bold", color=NAVY)
    fig.text(0.06, 0.916, f"Order grain (fact_delivery = {len(fact_del):,} total | {dq['delivered_orders']:,} delivered | {dq['canceled_orders']:,} canceled)", fontsize=9.5, color=SLATE)
    fig.text(0.97, 0.942, src_badge, fontsize=8.5, fontweight="bold", color="white", ha="right",
             bbox=dict(boxstyle="round,pad=0.35", facecolor=NAVY, edgecolor="none"))

    avg_real_ship = float(fact_del.loc[delivered_mask, "days_for_shipping_real"].mean())
    _draw_kpi_card(fig.add_subplot(gs[0, 0]), "DELIVERED ORDERS", f"{dq['delivered_orders']:,}", "Excludes canceled", NAVY)
    _draw_kpi_card(fig.add_subplot(gs[0, 1]), "LATE ORDERS", f"{dq['late_orders']:,}", f"{dq['late_delivery_rate_pct']:.1f}% of delivered", RED)
    _draw_kpi_card(fig.add_subplot(gs[0, 2]), "ON-TIME / ADVANCE", f"{dq['on_time_or_advance_share_pct']:.1f}%", f"{dq['on_time_or_advance_orders']:,} of delivered", GREEN)
    _draw_kpi_card(fig.add_subplot(gs[0, 3]), "CANCELLATION RATE", f"{dq['cancellation_rate_pct']:.1f}%", f"{dq['canceled_orders']:,} of total orders", AMBER)
    _draw_kpi_card(fig.add_subplot(gs[0, 4]), "AVG ACTUAL SHIPPING", f"{avg_real_ship:.2f} d", "Delivered orders only", BLUE)

    ax1 = fig.add_subplot(gs[1, :3])
    ax1.bar(ship_late["shipping_mode"], ship_late["late_pct"], color=[RED if p >= 60 else (AMBER if p >= 45 else TEAL) for p in ship_late["late_pct"]])
    ax1.set_title("Late Delivery Rate by Shipping Mode (% of Delivered Orders)")
    ax1.set_ylim(0, 105)
    for idx, p in enumerate(ship_late["late_pct"]):
        ax1.text(idx, p + 2, f"{p:.1f}%", ha="center", fontweight="bold", fontsize=8.5, color=NAVY)
    ax1.grid(True, axis="y", linestyle="--", alpha=0.5)

    ax2 = fig.add_subplot(gs[1, 3:])
    ax2.barh(reg_late["order_region"], reg_late["late_pct"], color=AMBER)
    ax2.set_title("Late Delivery Rate by Region (% of Delivered)")
    ax2.grid(True, axis="x", linestyle="--", alpha=0.5)

    ax3 = fig.add_subplot(gs[2, :3])
    ax3.plot(monthly_delay["month_start"], monthly_delay["avg_delay"], marker="o", markersize=3.5, color=RED)
    ax3.axhline(0, color=SLATE, linestyle="--", linewidth=0.9)
    ax3.set_title("Monthly Average Shipping Delay (Delivered Orders, Days)")
    ax3.grid(True, axis="y", linestyle="--", alpha=0.5)

    ax4 = fig.add_subplot(gs[2, 3:])
    x = np.arange(len(ship_late))
    ax4.bar(x - 0.18, ship_late["avg_real_days"], width=0.35, color=RED, label="Actual Days")
    ax4.bar(x + 0.18, ship_late["avg_sched_days"], width=0.35, color=BLUE, label="Scheduled Days")
    ax4.set_xticks(x)
    ax4.set_xticklabels(ship_late["shipping_mode"], rotation=12)
    ax4.set_title("Actual vs Scheduled Duration (Delivered)")
    ax4.legend(fontsize=8)
    ax4.grid(True, axis="y", linestyle="--", alpha=0.5)

    fig.savefig(screenshots_dir / "05_delivery_logistics.png", dpi=140)
    plt.close(fig)

    # Save measured metrics summary JSON for report writing
    metrics = {
        "is_demo_data": is_demo,
        "source_filename": dq["source_filename"],
        "date_min": dq["date_min"],
        "date_max": dq["date_max"],
        "distinct_orders": dq["distinct_orders"],
        "distinct_order_items": dq["distinct_order_items"],
        "total_sales": dq["total_sales"],
        "total_profit": dq["total_profit"],
        "profit_margin_pct": dq["profit_margin_pct"],
        "total_discounts": round(total_disc, 2),
        "discount_profit_corr": round(corr, 3),
        "delivered_orders": dq["delivered_orders"],
        "canceled_orders": dq["canceled_orders"],
        "on_time_or_advance_orders": dq["on_time_or_advance_orders"],
        "late_orders": dq["late_orders"],
        "late_delivery_rate_pct": dq["late_delivery_rate_pct"],
        "cancellation_rate_pct": dq["cancellation_rate_pct"],
        "on_time_or_advance_share_pct": dq["on_time_or_advance_share_pct"],
        "avg_actual_shipping_days": round(avg_real_ship, 2),
        "top_category": cat_perf.iloc[-1].to_dict(),
        "top_region_by_profit": reg_perf.iloc[-1].to_dict(),
        "lowest_region_by_profit": reg_perf.iloc[0].to_dict(),
        "shipping_mode_breakdown": ship_late.round(2).to_dict(orient="records"),
        "region_late_breakdown": reg_late.round(2).to_dict(orient="records"),
        "top_product_by_revenue": {
            "product_name": str(top_prods_rev.iloc[0]["product_name"]),
            "sales": round(float(top_prods_rev.iloc[0]["sales"]), 2),
            "qty": int(top_prods_rev.iloc[0]["qty"]),
        },
        "top_product_by_demand": {
            "product_name": str(top_prods_qty.iloc[0]["product_name"]),
            "order_item_quantity": int(top_prods_qty.iloc[0]["order_item_quantity"]),
        },
        "sim_suppliers_breakdown": sup_summary.round(2).to_dict(orient="records"),
        "sim_stock_status_counts": {k: int(v) for k, v in st_counts.to_dict().items()},
        "sim_summary": sim_sum,
    }
    with open(PROJECT_ROOT / "reports" / "metrics_summary.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)

    return metrics


if __name__ == "__main__":
    res = generate_eda_and_previews()
    print(f"Generated 10 EDA charts and 5 dashboard previews. Top category: {res['top_category']['category_name']}")
