"""One-command end-to-end runner for the Supply Chain & Inventory Intelligence pipeline.

Steps executed:
  1. Ensure an input dataset exists (uses real DataCoSupplyChainDataset.csv if present;
     otherwise generates data/raw/sample_dataco_demo.csv clearly marked synthetic demo).
  2. Clean data & export star-schema CSVs + data quality summary (src/clean_data.py).
  3. Run reproducible inventory & procurement simulation + validation (src/simulate_inventory.py).
  4. Reconcile Python vs SQLite SQL KPIs (src/verify_reconciliation.py).
  5. Generate EDA figures, dashboard preview screenshots & metrics JSON (src/run_eda.py).
"""

from __future__ import annotations

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.generate_sample_data import DEFAULT_OUTPUT as DEMO_CSV, generate_demo_dataset
from src.clean_data import RAW_DIR, REAL_DATASET_NAME, clean_dataset
from src.simulate_inventory import run_inventory_simulation
from src.verify_reconciliation import run_reconciliation
from src.run_eda import generate_eda_and_previews


def main() -> None:
    real_csv = RAW_DIR / REAL_DATASET_NAME
    if real_csv.exists():
        print(f"[1/5] Found real dataset: {real_csv.name}")
    elif not DEMO_CSV.exists():
        print(f"[1/5] Real dataset not found; generating synthetic demo dataset -> {DEMO_CSV}")
        generate_demo_dataset(DEMO_CSV)
    else:
        print(f"[1/5] Using existing synthetic demo dataset: {DEMO_CSV.name}")

    print("[2/5] Cleaning data & exporting star-schema CSVs...")
    dq = clean_dataset()
    source_tag = "SYNTHETIC DEMO" if dq["is_demo_data"] else "REAL DATACO"
    print(
        f"      Source: {source_tag} ({dq['source_filename']}) | Rows: {dq['rows_before_cleaning']:,} -> {dq['rows_after_cleaning']:,}"
    )
    print(
        f"      Orders: {dq['distinct_orders']:,} total ({dq['delivered_orders']:,} delivered, {dq['canceled_orders']:,} canceled) | "
        f"Late rate (of delivered): {dq['late_delivery_rate_pct']}% | Cancellation rate: {dq['cancellation_rate_pct']}%"
    )

    print("[3/5] Running reproducible inventory & procurement simulation...")
    sim = run_inventory_simulation()
    print(f"      Snapshots: {sim['snapshot_rows']:,} | Balance failures: {sim['balance_equation_failures']} | Repeatability verified: {sim['repeatability_verified']} (hash={sim['reproducibility_hash']})")

    print("[4/5] Reconciling Python vs SQLite SQL KPIs...")
    rec = run_reconciliation()
    print(f"      Reconciled {rec['checks_run']} KPI checks | All passed: {rec['all_reconciled']}")

    print("[5/5] Generating EDA charts and 5 Power BI preview screenshots...")
    generate_eda_and_previews()
    print("      Saved charts to reports/figures/ and previews to powerbi/screenshots/.")
    print("\nPipeline completed successfully!")


if __name__ == "__main__":
    main()
