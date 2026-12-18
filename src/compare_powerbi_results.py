"""Compare Power BI exported KPI results against Python expected_kpis.csv.

Usage:
    python src/compare_powerbi_results.py \
        --expected powerbi/verification/expected_kpis.csv \
        --actual powerbi/verification/actual_kpis.csv \
        --tolerance 0.01
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Tuple

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_EXPECTED = PROJECT_ROOT / "powerbi" / "verification" / "expected_kpis.csv"
DEFAULT_ACTUAL = PROJECT_ROOT / "powerbi" / "verification" / "actual_kpis.csv"


def _normalise_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Handle bracketed DAX Studio CSV headers like '[measure]', '[actual_value]'."""
    out = df.copy()
    out.columns = [str(c).strip().strip("[]").lower() for c in out.columns]
    return out


def compare_kpis(
    expected_path: Path = DEFAULT_EXPECTED,
    actual_path: Path = DEFAULT_ACTUAL,
    tolerance: float = 0.01,
) -> Tuple[pd.DataFrame, bool]:
    exp_df = _normalise_columns(pd.read_csv(expected_path))
    act_df = _normalise_columns(pd.read_csv(actual_path))

    for col in ("measure", "filter_context", "expected_value"):
        if col not in exp_df.columns:
            raise ValueError(f"Expected CSV missing required column '{col}'.")
    if "actual_value" not in act_df.columns:
        raise ValueError("Actual CSV missing required column 'actual_value'.")
    for col in ("measure", "filter_context"):
        if col not in act_df.columns:
            raise ValueError(f"Actual CSV missing required column '{col}'.")

    merged = exp_df.merge(
        act_df[["measure", "filter_context", "actual_value"]],
        on=["measure", "filter_context"],
        how="left",
    )
    merged["expected_value"] = pd.to_numeric(merged["expected_value"], errors="coerce")
    merged["actual_value"] = pd.to_numeric(merged["actual_value"], errors="coerce")
    merged["abs_diff"] = (merged["actual_value"] - merged["expected_value"]).abs()

    def _status(row) -> str:
        if pd.isna(row["actual_value"]):
            return "MISSING"
        return "PASS" if row["abs_diff"] <= tolerance else "FAIL"

    merged["status"] = merged.apply(_status, axis=1)
    all_passed = bool((merged["status"] == "PASS").all())
    return merged, all_passed


def main() -> int:
    parser = argparse.ArgumentParser(description="Diff Power BI actual_kpis.csv against expected_kpis.csv")
    parser.add_argument("--expected", type=Path, default=DEFAULT_EXPECTED)
    parser.add_argument("--actual", type=Path, default=DEFAULT_ACTUAL)
    parser.add_argument("--tolerance", type=float, default=0.01)
    args = parser.parse_args()

    if not args.actual.exists():
        print(
            f"[ERROR] Actual export not found: {args.actual}\n"
            "Run powerbi/verification/validate_dax.dax in Power BI Desktop / DAX Studio "
            "and export the results to that path first."
        )
        return 2

    results, all_passed = compare_kpis(args.expected, args.actual, tolerance=args.tolerance)
    for _, r in results.iterrows():
        diff_str = f"{r['abs_diff']:.6f}" if pd.notna(r["abs_diff"]) else "N/A"
        act_str = f"{r['actual_value']:.4f}" if pd.notna(r["actual_value"]) else "MISSING"
        print(
            f"[{r['status']:7s}] {r['measure']} | {r['filter_context']} | "
            f"expected={r['expected_value']:.4f} | actual={act_str} | diff={diff_str}"
        )

    passed = int((results["status"] == "PASS").sum())
    failed = int((results["status"] == "FAIL").sum())
    missing = int((results["status"] == "MISSING").sum())
    print(f"\nSummary: {passed} PASS, {failed} FAIL, {missing} MISSING (tolerance={args.tolerance})")
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
