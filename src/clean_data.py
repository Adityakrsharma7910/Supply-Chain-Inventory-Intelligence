"""Data cleaning, quality audit, and star-schema export pipeline.

Supports both:
  1. Real Kaggle DataCo CSV: data/raw/DataCoSupplyChainDataset.csv (latin1 encoding)
  2. Synthetic demo CSV:     data/raw/sample_dataco_demo.csv (auto-fallback)

Exports cleaned extracts into data/processed/:
  - orders_cleaned.csv
  - dim_product.csv
  - dim_customer.csv
  - dim_date.csv
  - fact_order_items.csv
  - fact_delivery.csv            (strictly one row per order_id)
  - data_quality_summary.json
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, Tuple

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

REAL_DATASET_NAME = "DataCoSupplyChainDataset.csv"
DEMO_DATASET_NAME = "sample_dataco_demo.csv"


DELIVERED_STATUSES = ("late delivery", "advance shipping", "shipping on time")
ON_TIME_OR_ADVANCE_STATUSES = ("advance shipping", "shipping on time")
CANCELED_STATUS = "shipping canceled"
LATE_STATUS = "late delivery"


# Deterministic priority when an order has conflicting delivery statuses across line items:
#   1. Late delivery     (highest risk — any late item flags the order late)
#   2. Shipping on time
#   3. Advance shipping
#   4. Shipping canceled (only if every line item in the order is canceled)
DELIVERY_STATUS_PRIORITY = {
    "late delivery": 0,
    "shipping on time": 1,
    "advance shipping": 2,
    "shipping canceled": 3,
}


def resolve_order_delivery_status(statuses: pd.Series) -> str:
    """Resolve one deterministic order-level delivery_status using priority order."""
    non_null = [str(s).strip() for s in statuses.dropna() if str(s).strip()]
    if not non_null:
        return ""
    return min(non_null, key=lambda s: (DELIVERY_STATUS_PRIORITY.get(s.lower(), 99), s.lower()))


def build_delivery_conflict_report(df: pd.DataFrame) -> pd.DataFrame:
    """Return a DataFrame documenting every order_id with conflicting delivery statuses."""
    cols = [
        "order_id",
        "item_count",
        "distinct_statuses_found",
        "resolved_delivery_status",
        "resolution_rule",
    ]
    if "delivery_status" not in df.columns or df.empty:
        return pd.DataFrame(columns=cols)

    work = df[["order_id", "delivery_status"]].copy()
    work["_ds_clean"] = work["delivery_status"].fillna("").astype(str).str.strip()
    work["_ds_norm"] = work["_ds_clean"].str.lower()

    rows = []
    for order_id, grp in work.groupby("order_id"):
        if grp["_ds_norm"].nunique() > 1:
            unique_statuses = sorted(set(grp["_ds_clean"].tolist()))
            resolved = resolve_order_delivery_status(grp["delivery_status"])
            rows.append(
                {
                    "order_id": order_id,
                    "item_count": int(len(grp)),
                    "distinct_statuses_found": " | ".join(unique_statuses),
                    "resolved_delivery_status": resolved,
                    "resolution_rule": "Late delivery > Shipping on time > Advance shipping > Shipping canceled",
                }
            )
    return pd.DataFrame(rows, columns=cols).sort_values("order_id").reset_index(drop=True) if rows else pd.DataFrame(columns=cols)


def aggregate_fact_delivery(df: pd.DataFrame) -> Tuple[pd.DataFrame, int]:
    """Collapse order-item rows to strictly one row per order_id with consistent flags.

    Returns (fact_delivery_df, conflicting_order_count).
    Flags (`is_late`, `is_delivered`, `is_on_time_or_advance`, `is_canceled`) are ALWAYS
    derived from the single resolved order-level `delivery_status` so Python, SQL, and DAX agree.
    """
    conflicting_orders = 0
    if "delivery_status" in df.columns:
        per_order_nuniq = (
            df.assign(_ds_norm=df["delivery_status"].fillna("").astype(str).str.strip().str.lower())
            .groupby("order_id")["_ds_norm"]
            .nunique()
        )
        conflicting_orders = int((per_order_nuniq > 1).sum())

    agg_spec = {
        "order_date_only": "min",
        "shipping_date": "max",
        "customer_id": "first",
        "market": "first",
        "order_region": "first",
        "order_country": "first",
        "shipping_mode": "first",
        "order_status": "first",
        "delivery_status": resolve_order_delivery_status,
        "days_for_shipping_real": "max",
        "days_for_shipment_scheduled": "max",
        "shipping_delay_days": "max",
        "is_demo_data": "max",
    }
    agg_spec = {k: v for k, v in agg_spec.items() if k in df.columns}

    fact_delivery = (
        df.groupby("order_id", as_index=False)
        .agg(agg_spec)
        .rename(columns={"order_date_only": "order_date"})
        .sort_values("order_id")
        .reset_index(drop=True)
    )

    if "delivery_status" in fact_delivery.columns:
        status_norm = fact_delivery["delivery_status"].fillna("").astype(str).str.strip().str.lower()
        fact_delivery["is_late"] = status_norm.eq(LATE_STATUS).astype(int)
        fact_delivery["is_delivered"] = status_norm.isin(DELIVERED_STATUSES).astype(int)
        fact_delivery["is_on_time_or_advance"] = status_norm.isin(ON_TIME_OR_ADVANCE_STATUSES).astype(int)
        fact_delivery["is_canceled"] = status_norm.eq(CANCELED_STATUS).astype(int)
    else:
        fact_delivery["is_late"] = 0
        fact_delivery["is_delivered"] = 0
        fact_delivery["is_on_time_or_advance"] = 0
        fact_delivery["is_canceled"] = 0

    assert fact_delivery["order_id"].is_unique, "fact_delivery grain violation: order_id must be unique"
    return fact_delivery, conflicting_orders


def calculate_delivery_kpis(fact_delivery: pd.DataFrame) -> Dict[str, object]:
    """Compute order-grain delivery KPIs using consistent business definitions.

    Definitions:
      - Delivered Orders          = Late delivery + Advance shipping + Shipping on time
      - Late Orders               = Late delivery
      - On-Time or Advance Orders = Advance shipping + Shipping on time
      - Cancelled Orders          = Shipping canceled
      - Late Delivery Rate (%)    = Late Orders / Delivered Orders * 100
      - Cancellation Rate (%)     = Cancelled Orders / Total Orders * 100
      - On-Time/Advance Share (%) = On-Time or Advance Orders / Delivered Orders * 100
    """
    total_orders = int(fact_delivery["order_id"].nunique()) if "order_id" in fact_delivery.columns and len(fact_delivery) else 0
    if total_orders == 0:
        return {
            "total_orders": 0,
            "delivered_orders": 0,
            "late_orders": 0,
            "on_time_orders": 0,
            "advance_orders": 0,
            "on_time_or_advance_orders": 0,
            "canceled_orders": 0,
            "late_delivery_rate_pct": 0.0,
            "cancellation_rate_pct": 0.0,
            "on_time_or_advance_share_pct": 0.0,
        }

    status_norm = fact_delivery["delivery_status"].fillna("").str.strip().str.lower()
    delivered_orders = int(status_norm.isin(DELIVERED_STATUSES).sum())
    late_orders = int(status_norm.eq(LATE_STATUS).sum())
    on_time_orders = int(status_norm.eq("shipping on time").sum())
    advance_orders = int(status_norm.eq("advance shipping").sum())
    on_time_or_advance_orders = on_time_orders + advance_orders
    canceled_orders = int(status_norm.eq(CANCELED_STATUS).sum())

    late_rate = round(100.0 * late_orders / delivered_orders, 2) if delivered_orders > 0 else 0.0
    cancel_rate = round(100.0 * canceled_orders / total_orders, 2) if total_orders > 0 else 0.0
    on_time_share = (
        round(100.0 * on_time_or_advance_orders / delivered_orders, 2)
        if delivered_orders > 0
        else 0.0
    )

    return {
        "total_orders": total_orders,
        "delivered_orders": delivered_orders,
        "late_orders": late_orders,
        "on_time_orders": on_time_orders,
        "advance_orders": advance_orders,
        "on_time_or_advance_orders": on_time_or_advance_orders,
        "canceled_orders": canceled_orders,
        "late_delivery_rate_pct": late_rate,
        "cancellation_rate_pct": cancel_rate,
        "on_time_or_advance_share_pct": on_time_share,
    }


def resolve_input_file(input_path: Path | None = None) -> Tuple[Path, bool]:
    """Return (csv_path, is_demo_data)."""
    if input_path is not None:
        is_demo = input_path.name == DEMO_DATASET_NAME
        return input_path, is_demo

    real_path = RAW_DIR / REAL_DATASET_NAME
    if real_path.exists():
        return real_path, False

    demo_path = RAW_DIR / DEMO_DATASET_NAME
    if demo_path.exists():
        return demo_path, True

    raise FileNotFoundError(
        f"No dataset found in {RAW_DIR}. Place {REAL_DATASET_NAME} there "
        f"or run src/generate_sample_data.py first."
    )


def standardise_columns(cols: pd.Index) -> list[str]:
    cleaned = []
    for col in cols:
        c = str(col).strip()
        c = re.sub(r"[^A-Za-z0-9]+", "_", c)
        c = c.strip("_").lower()
        cleaned.append(c)
    return cleaned


def load_raw_csv(path: Path) -> Tuple[pd.DataFrame, str]:
    """Try utf-8 first, then latin1 (commonly needed for DataCo CSV)."""
    for enc in ("utf-8", "latin1"):
        try:
            df = pd.read_csv(path, encoding=enc, low_memory=False)
            return df, enc
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError("utf-8/latin1", b"", 0, 1, f"Could not decode {path}")


def coalesce_column_aliases(df: pd.DataFrame) -> pd.DataFrame:
    """Normalise known DataCo column variants without silently losing meaning."""
    df = df.copy()
    alias_map = {
        "order_date": ["order_date_dateorders", "order_date"],
        "shipping_date": ["shipping_date_dateorders", "shipping_date"],
        "order_profit_per_order": ["order_profit_per_order", "benefit_per_order"],
        "product_card_id": ["product_card_id", "product_id"],
        "customer_id": ["customer_id", "order_customer_id"],
        "category_id": ["category_id", "product_category_id"],
        "order_item_product_price": ["order_item_product_price", "product_price"],
    }
    for target, candidates in alias_map.items():
        if target not in df.columns:
            for cand in candidates:
                if cand in df.columns:
                    df[target] = df[cand]
                    break
    return df


def clean_dataset(input_path: Path | None = None, output_dir: Path = PROCESSED_DIR) -> Dict:
    src_path, is_demo = resolve_input_file(input_path)
    df_raw, encoding_used = load_raw_csv(src_path)

    rows_before = int(len(df_raw))
    raw_columns = df_raw.columns.tolist()

    df = df_raw.copy()
    df.columns = standardise_columns(df.columns)
    df = coalesce_column_aliases(df)

    # 1. Exact duplicate audit & removal
    exact_dups = int(df.duplicated().sum())
    df = df.drop_duplicates().reset_index(drop=True)

    # 2. Check and resolve repeated order_item_id after exact-dup removal
    #    (Ensures fact_order_items satisfies PRIMARY KEY(order_item_id) in MySQL)
    repeated_item_ids = 0
    if "order_item_id" in df.columns:
        repeated_item_ids = int(df["order_item_id"].duplicated().sum())
        if repeated_item_ids > 0:
            df = df.drop_duplicates(subset=["order_item_id"], keep="first").reset_index(drop=True)

    # 3. Text trimming & category standardisation (only whitespace/case normalisation)
    text_cols = [
        "category_name",
        "department_name",
        "market",
        "order_region",
        "order_country",
        "customer_segment",
        "customer_city",
        "delivery_status",
        "shipping_mode",
        "order_status",
        "product_name",
    ]
    cat_before = int(df["category_name"].nunique(dropna=True)) if "category_name" in df.columns else 0
    for col in text_cols:
        if col in df.columns:
            df[col] = df[col].astype("string").str.strip()
    if "category_name" in df.columns:
        # Preserve apostrophes nicely while unifying case variants (e.g. "women's apparel" -> "Women's Apparel")
        cat_map = (
            df.dropna(subset=["category_name"])
            .assign(_norm=lambda d: d["category_name"].str.lower())
            .groupby("_norm")["category_name"]
            .agg(lambda s: s.value_counts().index[0])
            .to_dict()
        )
        df["category_name"] = df["category_name"].map(
            lambda v: cat_map.get(v.lower(), v) if pd.notna(v) else v
        )
    cat_after = int(df["category_name"].nunique(dropna=True)) if "category_name" in df.columns else 0

    # 4. Date parsing (handles mixed US/ISO formats seen across DataCo CSV copies)
    invalid_dates: Dict[str, int] = {}
    for col in ("order_date", "shipping_date"):
        if col in df.columns:
            non_null_before = df[col].notna()
            parsed = pd.to_datetime(df[col], errors="coerce", format="mixed")
            invalid_count = int((non_null_before & parsed.isna()).sum())
            invalid_dates[col] = invalid_count
            df[col] = parsed

    # 5. Numeric coercion
    numeric_cols = [
        "sales",
        "order_item_total",
        "order_profit_per_order",
        "order_item_quantity",
        "order_item_product_price",
        "order_item_discount",
        "order_item_discount_rate",
        "days_for_shipping_real",
        "days_for_shipment_scheduled",
    ]
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # 6. Audit missing values in key columns vs optional descriptive columns
    key_cols = [
        c
        for c in [
            "order_id",
            "order_item_id",
            "product_card_id",
            "customer_id",
            "order_date",
            "sales",
            "order_item_quantity",
            "delivery_status",
            "shipping_mode",
        ]
        if c in df.columns
    ]
    missing_key_counts = {c: int(df[c].isna().sum()) for c in key_cols}
    missing_all_nonzero = {
        c: int(v) for c, v in df.isna().sum().to_dict().items() if int(v) > 0
    }

    # Audit negative quantities or prices
    neg_qty = int((df["order_item_quantity"] < 0).sum()) if "order_item_quantity" in df.columns else 0
    neg_price = int((df["order_item_product_price"] < 0).sum()) if "order_item_product_price" in df.columns else 0
    neg_profit = int((df["order_profit_per_order"] < 0).sum()) if "order_profit_per_order" in df.columns else 0

    # 7. Analytical derived fields (guide Section 5, Step 5)
    if {"days_for_shipping_real", "days_for_shipment_scheduled"}.issubset(df.columns):
        df["shipping_delay_days"] = (
            df["days_for_shipping_real"] - df["days_for_shipment_scheduled"]
        )
    else:
        df["shipping_delay_days"] = np.nan

    if "order_date" in df.columns:
        df["order_year"] = df["order_date"].dt.year
        df["order_month"] = df["order_date"].dt.month
        df["order_month_start"] = df["order_date"].dt.to_period("M").dt.to_timestamp()
        df["order_date_only"] = df["order_date"].dt.normalize()

    if "delivery_status" in df.columns:
        status_norm = df["delivery_status"].fillna("").str.strip().str.lower()
        df["is_late"] = status_norm.eq(LATE_STATUS).astype(int)
        df["is_delivered"] = status_norm.isin(DELIVERED_STATUSES).astype(int)
        df["is_on_time_or_advance"] = status_norm.isin(ON_TIME_OR_ADVANCE_STATUSES).astype(int)
        df["is_canceled"] = status_norm.eq(CANCELED_STATUS).astype(int)
    else:
        df["is_late"] = 0
        df["is_delivered"] = 0
        df["is_on_time_or_advance"] = 0
        df["is_canceled"] = 0

    # Check disagreement between delivery_status and numeric shipping_delay_days (guide p.12)
    status_numeric_disagreements = 0
    if {"delivery_status", "shipping_delay_days"}.issubset(df.columns):
        is_non_canceled = ~df["delivery_status"].fillna("").str.lower().eq("shipping canceled")
        status_late = df["delivery_status"].fillna("").str.lower().eq("late delivery")
        days_late = df["shipping_delay_days"] > 0
        status_numeric_disagreements = int((is_non_canceled & (status_late != days_late)).sum())

    # Optional descriptive imputation (flag missing Customer City as 'Unknown' rather than dropping rows)
    if "customer_city" in df.columns:
        df["customer_city"] = df["customer_city"].fillna("Unknown")

    # Add provenance flag so downstream layers never confuse demo vs real records
    df["is_demo_data"] = int(is_demo)

    # 8. Build star-schema extracts
    output_dir.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_dir / "orders_cleaned.csv", index=False)

    # dim_product (one row per product_card_id)
    dim_product_cols = [
        c
        for c in ["product_card_id", "product_name", "category_id", "category_name", "department_name", "product_price"]
        if c in df.columns
    ]
    dim_product = (
        df[dim_product_cols]
        .dropna(subset=["product_card_id"])
        .drop_duplicates(subset=["product_card_id"], keep="first")
        .rename(columns={"product_card_id": "product_id"})
        .sort_values("product_id")
        .reset_index(drop=True)
    )
    # Track catalog size; also export SQL-friendly naming
    dim_product.to_csv(output_dir / "dim_product.csv", index=False)

    # dim_customer (one row per customer_id)
    dim_customer_cols = [
        c
        for c in ["customer_id", "customer_segment", "customer_city", "customer_country", "market", "order_region"]
        if c in df.columns
    ]
    dim_customer = (
        df[dim_customer_cols]
        .dropna(subset=["customer_id"])
        .drop_duplicates(subset=["customer_id"], keep="first")
        .sort_values("customer_id")
        .reset_index(drop=True)
    )
    dim_customer.to_csv(output_dir / "dim_customer.csv", index=False)

    # dim_date (continuous daily calendar spanning observed order dates)
    min_date = df["order_date"].min().normalize()
    max_date = df["order_date"].max().normalize()
    full_dates = pd.date_range(min_date, max_date, freq="D")
    dim_date = pd.DataFrame({
        "date": full_dates,
        "date_key": full_dates.strftime("%Y%m%d").astype(int),
        "year": full_dates.year,
        "quarter": full_dates.quarter,
        "quarter_label": "Q" + full_dates.quarter.astype(str) + " " + full_dates.year.astype(str),
        "month": full_dates.month,
        "month_name": full_dates.strftime("%b"),
        "year_month": full_dates.strftime("%Y-%m"),
        "month_start": full_dates.to_period("M").to_timestamp(),
        "day_of_week": full_dates.dayofweek + 1,
        "day_name": full_dates.strftime("%a"),
        "is_weekend": full_dates.dayofweek.isin([5, 6]).astype(int),
    })
    dim_date.to_csv(output_dir / "dim_date.csv", index=False)

    # fact_order_items (one row per order_item_id)
    fact_oi_cols = [
        c
        for c in [
            "order_item_id",
            "order_id",
            "order_date",
            "order_date_only",
            "product_card_id",
            "category_id",
            "customer_id",
            "market",
            "order_region",
            "order_country",
            "shipping_mode",
            "order_status",
            "order_item_quantity",
            "order_item_product_price",
            "order_item_discount",
            "order_item_discount_rate",
            "sales",
            "order_item_total",
            "order_profit_per_order",
            "is_demo_data",
        ]
        if c in df.columns
    ]
    fact_order_items = (
        df[fact_oi_cols]
        .rename(
            columns={
                "product_card_id": "product_id",
                "order_profit_per_order": "profit",
            }
        )
        .sort_values("order_item_id")
        .reset_index(drop=True)
    )
    fact_order_items.to_csv(output_dir / "fact_order_items.csv", index=False)

    # fact_delivery (strictly ONE row per order_id with deterministic conflict resolution!)
    conflict_report = build_delivery_conflict_report(df)
    conflict_report.to_csv(output_dir / "delivery_status_conflicts.csv", index=False)

    fact_delivery, conflicting_delivery_orders = aggregate_fact_delivery(df)
    fact_delivery.to_csv(output_dir / "fact_delivery.csv", index=False)

    distinct_orders = int(df["order_id"].nunique()) if "order_id" in df.columns else 0
    distinct_order_items = int(df["order_item_id"].nunique()) if "order_item_id" in df.columns else 0
    distinct_products = int(dim_product["product_id"].nunique())
    distinct_customers = int(dim_customer["customer_id"].nunique())

    delivery_kpis = calculate_delivery_kpis(fact_delivery)
    late_orders = int(delivery_kpis["late_orders"])
    delivered_orders = int(delivery_kpis["delivered_orders"])
    canceled_orders = int(delivery_kpis["canceled_orders"])
    on_time_or_advance_orders = int(delivery_kpis["on_time_or_advance_orders"])
    late_rate_pct = float(delivery_kpis["late_delivery_rate_pct"])
    cancellation_rate_pct = float(delivery_kpis["cancellation_rate_pct"])
    on_time_share_pct = float(delivery_kpis["on_time_or_advance_share_pct"])

    summary = {
        "source_filename": src_path.name,
        "is_demo_data": is_demo,
        "encoding_used": encoding_used,
        "rows_before_cleaning": rows_before,
        "rows_after_cleaning": int(len(df)),
        "column_count": int(len(raw_columns)),
        "cleaned_column_count": int(len(df.columns)),
        "exact_duplicate_rows_removed": exact_dups,
        "repeated_order_item_ids_after_dedup": repeated_item_ids,
        "category_unique_before_std": cat_before,
        "category_unique_after_std": cat_after,
        "missing_values_in_key_columns": missing_key_counts,
        "missing_values_nonzero_before_impute": missing_all_nonzero,
        "invalid_dates_coerced_to_nat": invalid_dates,
        "negative_quantity_rows": neg_qty,
        "negative_price_rows": neg_price,
        "negative_profit_rows": neg_profit,
        "status_vs_shipping_days_disagreements": status_numeric_disagreements,
        "conflicting_order_delivery_statuses": conflicting_delivery_orders,
        "distinct_orders": distinct_orders,
        "distinct_order_items": distinct_order_items,
        "distinct_products": distinct_products,
        "distinct_customers": distinct_customers,
        "date_min": min_date.strftime("%Y-%m-%d"),
        "date_max": max_date.strftime("%Y-%m-%d"),
        "calendar_days": int(len(full_dates)),
        "total_sales": round(float(fact_order_items["sales"].sum()), 2),
        "total_net_sales": round(float(fact_order_items["order_item_total"].sum()), 2) if "order_item_total" in fact_order_items.columns else None,
        "total_profit": round(float(fact_order_items["profit"].sum()), 2),
        "profit_margin_pct": round(100.0 * float(fact_order_items["profit"].sum()) / float(fact_order_items["sales"].sum()), 2),
        "delivered_orders": delivered_orders,
        "canceled_orders": canceled_orders,
        "on_time_or_advance_orders": on_time_or_advance_orders,
        "late_orders": late_orders,
        "late_delivery_rate_pct": late_rate_pct,
        "cancellation_rate_pct": cancellation_rate_pct,
        "on_time_or_advance_share_pct": on_time_share_pct,
        "cleaning_decisions": [
            f"Loaded {src_path.name} with {encoding_used} encoding.",
            "Standardised all column names to lowercase snake_case and coalesced known DataCo date/profit aliases.",
            f"Removed {exact_dups} exact duplicate row(s); retained all unique order_item_id records ({repeated_item_ids} repeats left).",
            f"Trimmed whitespace and unified casing in text fields (category_name unique count: {cat_before} -> {cat_after}).",
            f"Parsed dates with errors='coerce' without silently deleting rows (invalid shipping_date: {invalid_dates.get('shipping_date', 0)}, invalid order_date: {invalid_dates.get('order_date', 0)}).",
            "Imputed missing optional Customer City values as 'Unknown' to preserve order revenue integrity.",
            f"Flagged {status_numeric_disagreements} row(s) where delivery_status disagrees with numeric shipping_delay_days for investigation rather than overwriting source values.",
            f"Enforced strict one-row-per-order grain in fact_delivery ({distinct_orders} rows) using deterministic priority rule (Late > On-Time > Advance > Canceled; {conflicting_delivery_orders} conflicting order(s) resolved) and derived all delivery flags directly from the resolved status.",
        ],
    }

    with open(output_dir / "data_quality_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    return summary


if __name__ == "__main__":
    result = clean_dataset()
    print(json.dumps(result, indent=2))
