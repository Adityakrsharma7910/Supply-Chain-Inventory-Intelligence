"""Generate a synthetic DataCo-schema-compatible demo CSV for local testing.

IMPORTANT:
    This script creates SYNTHETIC DEMO DATA only so the pipeline can run end-to-end
    before downloading the real Kaggle DataCo SMART Supply Chain dataset.
    Never present outputs from this demo CSV as real DataCo or real company results.
"""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd

SEED = 42
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "raw" / "sample_dataco_demo.csv"


def generate_demo_dataset(output_path: Path = DEFAULT_OUTPUT, seed: int = SEED) -> Path:
    rng = np.random.default_rng(seed)

    # Product catalog (24 products across 6 categories, 4 departments)
    products = [
        # (product_card_id, product_name, category_id, category_name, department_name, base_price, base_demand_wt)
        (101, "Field & Stream Sportsman 16 Gun Safe", 1, "Fishing", "Fan Shop", 399.98, 2.2),
        (102, "Perfect Fitness Perfect Rip Deck", 2, "Cleats", "Apparel", 59.99, 4.5),
        (103, "Diamondback Women's Classic Cruiser", 3, "Camping & Hiking", "Fan Shop", 299.98, 2.0),
        (104, "Nike Men's CJ Elite 2 TD Football Cleat", 2, "Cleats", "Apparel", 129.99, 3.8),
        (105, "Pelican Sunstream 100 Kayak", 4, "Water Sports", "Fan Shop", 199.99, 2.6),
        (106, "Nike Men's Dri-FIT Victory Golf Polo", 5, "Men's Footwear", "Apparel", 50.00, 4.2),
        (107, "O'Brien Men's Neoprene Life Vest", 4, "Water Sports", "Fan Shop", 49.98, 3.5),
        (108, "Nike Men's Free 5.0+ Running Shoe", 5, "Men's Footwear", "Footwear", 99.99, 3.6),
        (109, "Under Armour Girls' Toddler Spine Surge", 6, "Women's Apparel", "Footwear", 39.99, 3.0),
        (110, "Columbia Men's PFG Anchor Tough Short", 1, "Fishing", "Apparel", 44.99, 2.7),
        (111, "Garmin Approach S3 Golf GPS Watch", 3, "Camping & Hiking", "Outdoors", 249.99, 1.8),
        (112, "Marmot Precip Eco Rain Jacket", 3, "Camping & Hiking", "Outdoors", 119.99, 2.5),
        (113, "YETI Tundra 45 Hard Cooler", 3, "Camping & Hiking", "Outdoors", 279.99, 1.9),
        (114, "Shimano Stradic Spinning Reel", 1, "Fishing", "Outdoors", 189.99, 2.1),
        (115, "Adidas Predator Edge Soccer Cleat", 2, "Cleats", "Footwear", 149.99, 3.3),
        (116, "Speedo Hydrospex Swim Goggles", 4, "Water Sports", "Outdoors", 24.99, 4.4),
        (117, "Patagonia Better Sweater Fleece", 6, "Women's Apparel", "Apparel", 139.00, 2.8),
        (118, "Lululemon Align High-Rise Pant", 6, "Women's Apparel", "Apparel", 98.00, 3.4),
        (119, "Brooks Ghost 15 Running Shoe", 5, "Men's Footwear", "Footwear", 139.95, 3.1),
        (120, "Salomon Speedcross Trail Shoe", 5, "Men's Footwear", "Footwear", 135.00, 2.4),
        (121, "Ugly Stik GX2 Spinning Rod", 1, "Fishing", "Outdoors", 54.95, 3.2),
        (122, "Puma Future Match FG Cleat", 2, "Cleats", "Footwear", 89.99, 3.0),
        (123, "Hydro Flask 32oz Wide Mouth Bottle", 4, "Water Sports", "Fan Shop", 44.95, 4.8),
        (124, "The North Face Resolve 2 Parka", 6, "Women's Apparel", "Apparel", 109.99, 2.3),
    ]
    prod_weights = np.array([p[6] for p in products], dtype=float)
    prod_weights /= prod_weights.sum()

    # Regions & markets
    regions = [
        ("LATAM", "Central America", "Mexico", 0.16),
        ("LATAM", "South America", "Brazil", 0.13),
        ("Europe", "Western Europe", "Germany", 0.16),
        ("Europe", "Southern Europe", "Spain", 0.10),
        ("USCA", "West of USA", "United States", 0.15),
        ("USCA", "East of USA", "United States", 0.12),
        ("Pacific Asia", "Southeast Asia", "Thailand", 0.10),
        ("Africa", "North Africa", "Morocco", 0.08),
    ]
    region_weights = np.array([r[3] for r in regions], dtype=float)

    segments = ["Consumer", "Corporate", "Home Office"]
    seg_weights = [0.52, 0.30, 0.18]

    # Shipping modes: (name, scheduled_days, late_prob, delay_mean, delay_sd)
    shipping_modes = [
        ("Standard Class", 4, 0.38, 0.4, 1.4),
        ("Second Class", 2, 0.72, 1.5, 1.2),
        ("First Class", 1, 0.88, 1.1, 0.6),
        ("Same Day", 0, 0.42, 0.4, 0.6),
    ]
    ship_weights = [0.59, 0.20, 0.15, 0.06]

    # Build 300 synthetic customers
    customers = []
    for cid in range(1001, 1301):
        seg = rng.choice(segments, p=seg_weights)
        r_idx = int(rng.choice(len(regions), p=region_weights))
        customers.append((cid, seg, regions[r_idx][0], regions[r_idx][1], regions[r_idx][2]))

    # Generate 2,400 distinct orders over 2024-01-01 to 2025-12-31 (731 days)
    start_date = pd.Timestamp("2024-01-01")
    num_days = 731
    # Slight Q4 seasonality & gentle YoY growth
    day_offsets = np.arange(num_days)
    dates_pool = start_date + pd.to_timedelta(day_offsets, unit="D")
    month_factor = np.where(dates_pool.month.isin([11, 12]), 1.35, np.where(dates_pool.month.isin([6, 7]), 1.12, 1.0))
    trend_factor = 1.0 + 0.15 * (day_offsets / num_days)
    date_probs = (month_factor * trend_factor)
    date_probs /= date_probs.sum()

    n_orders = 2400
    rows: list[dict] = []
    order_item_id = 1

    # Add 2 "no-sales" catalog items later? Keep all 24 active so simulation is rich;
    # SQL "products with no sales" query works against dim_product / catalog table.

    for oid in range(50001, 50001 + n_orders):
        order_day_idx = int(rng.choice(num_days, p=date_probs))
        order_hour = int(rng.integers(0, 24))
        order_min = int(rng.integers(0, 60))
        order_dt = dates_pool[order_day_idx] + pd.Timedelta(hours=order_hour, minutes=order_min)

        cid, seg, market, region, country = customers[int(rng.integers(0, len(customers)))]
        sm_idx = int(rng.choice(len(shipping_modes), p=ship_weights))
        ship_mode, sched_days, late_prob, delay_mean, delay_sd = shipping_modes[sm_idx]

        # Regional adjustment: Southeast Asia & Central America have slightly higher late risk
        reg_bump = 0.08 if region in ("Southeast Asia", "Central America") else (-0.05 if region == "West of USA" else 0.0)
        eff_late_prob = float(np.clip(late_prob + reg_bump, 0.10, 0.96))

        is_canceled = rng.random() < 0.035
        if is_canceled:
            order_status = "CANCELED"
            delivery_status = "Shipping canceled"
            real_days = int(max(0, sched_days + rng.integers(-1, 2)))
        else:
            order_status = str(rng.choice(["COMPLETE", "CLOSED", "PENDING", "PROCESSING"], p=[0.48, 0.28, 0.14, 0.10]))
            if rng.random() < eff_late_prob:
                delay = max(1, int(round(abs(rng.normal(delay_mean, delay_sd)) + 0.5)))
                real_days = sched_days + delay
                delivery_status = "Late delivery"
            else:
                delta = int(rng.choice([-1, 0], p=[0.55, 0.45]))
                real_days = max(0, sched_days + delta)
                delivery_status = "Advance shipping" if real_days < sched_days else "Shipping on time"

        shipping_dt = order_dt + pd.Timedelta(days=real_days, hours=int(rng.integers(1, 12)))

        # 1 to 3 items per order (~1.9 avg -> ~4,560 order items)
        n_items = int(rng.choice([1, 2, 3], p=[0.38, 0.36, 0.26]))
        chosen_indices = rng.choice(len(products), size=n_items, replace=False, p=prod_weights)

        for p_idx in chosen_indices:
            pid, pname, cat_id, cat_name, dept_name, unit_price, _ = products[int(p_idx)]
            qty = int(rng.choice([1, 2, 3, 4, 5], p=[0.42, 0.25, 0.16, 0.11, 0.06]))
            gross_sales = round(unit_price * qty, 2)
            discount_rate = float(rng.choice([0.0, 0.05, 0.10, 0.15, 0.20, 0.25], p=[0.22, 0.18, 0.20, 0.18, 0.14, 0.08]))
            discount_amt = round(gross_sales * discount_rate, 2)
            net_total = round(gross_sales - discount_amt, 2)

            # Profit margin decreases nonlinearly with discount (realistic retail erosion)
            base_margin = rng.normal(0.28, 0.06)
            profit_margin = base_margin - 1.15 * discount_rate
            profit = round(net_total * profit_margin, 2)

            late_risk_flag = 1 if delivery_status == "Late delivery" else 0

            rows.append({
                "Type": str(rng.choice(["DEBIT", "TRANSFER", "PAYMENT", "CASH"], p=[0.38, 0.28, 0.22, 0.12])),
                "Days for shipping (real)": real_days,
                "Days for shipment (scheduled)": sched_days,
                "Benefit per order": profit,
                "Sales per customer": net_total,
                "Delivery Status": delivery_status,
                "Late_delivery_risk": late_risk_flag,
                "Category Id": cat_id,
                "Category Name": cat_name,
                "Customer City": f"{country} City {cid % 12 + 1}",
                "Customer Country": country,
                "Customer Id": cid,
                "Customer Segment": seg,
                "Department Name": dept_name,
                "Market": market,
                "Order City": f"{country} Hub {cid % 8 + 1}",
                "Order Country": country,
                "Order Customer Id": cid,
                "order date (DateOrders)": order_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "Order Id": oid,
                "Order Item Discount": discount_amt,
                "Order Item Discount Rate": discount_rate,
                "Order Item Id": order_item_id,
                "Order Item Product Price": unit_price,
                "Order Item Profit Ratio": round(profit_margin, 4),
                "Order Item Quantity": qty,
                "Sales": gross_sales,
                "Order Item Total": net_total,
                "Order Profit Per Order": profit,
                "Order Region": region,
                "Order Status": order_status,
                "Product Card Id": pid,
                "Product Category Id": cat_id,
                "Product Name": pname,
                "Product Price": unit_price,
                "shipping date (DateOrders)": shipping_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "Shipping Mode": ship_mode,
            })
            order_item_id += 1

    df = pd.DataFrame(rows)

    # Inject intentional, realistic data-quality quirks so clean_data.py demonstrates QA rules:
    # 1. Exact duplicate rows (8 rows)
    dup_sample = df.sample(n=8, random_state=seed)
    df = pd.concat([df, dup_sample], ignore_index=True)

    # 2. Trailing whitespace / casing inconsistencies in Category Name (20 rows)
    ws_idx = df.sample(n=20, random_state=seed + 1).index
    df.loc[ws_idx[:10], "Category Name"] = df.loc[ws_idx[:10], "Category Name"].astype(str) + "  "
    df.loc[ws_idx[10:], "Category Name"] = df.loc[ws_idx[10:], "Category Name"].astype(str).str.lower()

    # 3. Missing optional descriptive fields (12 missing Customer City values)
    miss_idx = df.sample(n=12, random_state=seed + 2).index
    df.loc[miss_idx, "Customer City"] = np.nan

    # 4. Two invalid / unparseable shipping dates (for QA counting, NOT silent dropping)
    bad_dt_idx = df.sample(n=2, random_state=seed + 3).index
    df.loc[bad_dt_idx, "shipping date (DateOrders)"] = "INVALID_DATE"

    # 5. Three delivery_status vs numeric days disagreements (highlighted in guide p.12!)
    disagree_idx = df[df["Delivery Status"] == "Shipping on time"].head(3).index
    if len(disagree_idx) > 0:
        df.loc[disagree_idx, "Days for shipping (real)"] = df.loc[disagree_idx, "Days for shipment (scheduled)"] + 2

    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_path, index=False, encoding="utf-8")
    return output_path


if __name__ == "__main__":
    out = generate_demo_dataset()
    print(f"Generated synthetic demo dataset: {out}")
