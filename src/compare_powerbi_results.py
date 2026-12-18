"""Compare Power BI exported KPI results against Python expected_kpis.csv.

Validations performed:
  - Input files exist and are non-empty.
  - Required columns present in both files (handles bracketed DAX Studio headers).
  - Duplicate (measure, filter_context) pairs flagged as DUPLICATE (non-zero exit).
  - Missing actual KPI rows flagged as MISSING.
  - Unexpected actual KPI rows flagged as UNEXPECTED.
  - Non-numeric or non-finite values (text, NaN, inf) flagged as INVALID.
  - Numerical mismatch exceeding tolerance (default 0.01) flagged as FAIL.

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

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_EXPECTED = PROJECT_ROOT / "powerbi" / "verification" / "expected_kpis.csv"
DEFAULT_ACTUAL = PROJECT_ROOT / "powerbi" / "verification" / "actual_kpis.csv"


def _normalise_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Handle bracketed DAX Studio CSV headers like '[measure]', '[actual_value]'."""
    out = df.copy()
    out.columns = [str(c).strip().strip("[]").lower() for c in out.columns]
    return out


def _read_non_empty_csv(path: Path, label: str) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"{label} CSV not found: {path}")
    if path.stat().st_size == 0:
        raise ValueError(f"{label} CSV is empty: {path}")
    try:
        df = pd.read_csv(path)
    except pd.errors.EmptyDataError as exc:
        raise ValueError(f"{label} CSV has no readable data: {path}") from exc
    if df.empty:
        raise ValueError(f"{label} CSV contains zero data rows: {path}")
    return _normalise_columns(df)


def compare_kpis(
    expected_path: Path = DEFAULT_EXPECTED,
    actual_path: Path = DEFAULT_ACTUAL,
    tolerance: float = 0.01,
) -> Tuple[pd.DataFrame, bool]:
    if tolerance is None or not np.isfinite(float(tolerance)) or float(tolerance) < 0:
        raise ValueError(f"Invalid tolerance value: {tolerance!r}. Must be a finite number >= 0.")
    tolerance = float(tolerance)

    exp_df = _read_non_empty_csv(expected_path, "Expected")
    act_df = _read_non_empty_csv(actual_path, "Actual")

    for col in ("measure", "filter_context", "expected_value"):
        if col not in exp_df.columns:
            raise ValueError(f"Expected CSV missing required column '{col}'.")
    for col in ("measure", "filter_context", "actual_value"):
        if col not in act_df.columns:
            raise ValueError(f"Actual CSV missing required column '{col}'.")

    for df in (exp_df, act_df):
        df["measure"] = df["measure"].astype(str).str.strip()
        df["filter_context"] = df["filter_context"].astype(str).str.strip()

    # Check for duplicate keys in expected & actual before merging
    dup_rows = []
    for label, frame, val_col in (
        ("expected", exp_df, "expected_value"),
        ("actual", act_df, "actual_value"),
    ):
        dups = frame[frame.duplicated(subset=["measure", "filter_context"], keep=False)]
        if not dups.empty:
            for (m, ctx), grp in dups.groupby(["measure", "filter_context"]):
                dup_rows.append(
                    {
                        "measure": m,
                        "filter_context": ctx,
                        "expected_value": np.nan,
                        "actual_value": np.nan,
                        "abs_diff": np.nan,
                        "status": "DUPLICATE",
                        "detail": f"{len(grp)} rows in {label} ({val_col})",
                    }
                )

    exp_dedup = exp_df.drop_duplicates(subset=["measure", "filter_context"], keep="first")
    act_dedup = act_df.drop_duplicates(subset=["measure", "filter_context"], keep="first")

    merged = exp_dedup[["measure", "filter_context", "expected_value"]].merge(
        act_dedup[["measure", "filter_context", "actual_value"]],
        on=["measure", "filter_context"],
        how="outer",
        indicator=True,
    )

    exp_num = pd.to_numeric(merged["expected_value"], errors="coerce")
    act_num = pd.to_numeric(merged["actual_value"], errors="coerce")
    merged["expected_value_num"] = exp_num
    merged["actual_value_num"] = act_num
    merged["abs_diff"] = (act_num - exp_num).abs()

    dup_pair_set = {(r["measure"], r["filter_context"]) for r in dup_rows}

    def _status(row) -> str:
        if (row["measure"], row["filter_context"]) in dup_pair_set:
            return "DUPLICATE"
        side = row["_merge"]
        if side == "right_only":
            return "UNEXPECTED"
        if side == "left_only":
            return "MISSING"
        ev = row["expected_value_num"]
        av = row["actual_value_num"]
        if pd.isna(ev) or not np.isfinite(ev) or pd.isna(av) or not np.isfinite(av):
            return "INVALID"
        return "PASS" if row["abs_diff"] <= tolerance else "FAIL"

    merged["status"] = merged.apply(_status, axis=1)
    out = merged[
        ["measure", "filter_context", "expected_value_num", "actual_value_num", "abs_diff", "status"]
    ].rename(columns={"expected_value_num": "expected_value", "actual_value_num": "actual_value"})

    all_passed = bool((out["status"] == "PASS").all()) and not dup_rows and not out.empty
    return out, all_passed


def main() -> int:
    parser = argparse.ArgumentParser(description="Diff Power BI actual_kpis.csv against expected_kpis.csv")
    parser.add_argument("--expected", type=Path, default=DEFAULT_EXPECTED)
    parser.add_argument("--actual", type=Path, default=DEFAULT_ACTUAL)
    parser.add_argument("--tolerance", type=float, default=0.01)
    args = parser.parse_args()

    try:
        results, all_passed = compare_kpis(args.expected, args.actual, tolerance=args.tolerance)
    except FileNotFoundError as exc:
        print(
            f"[PENDING / ERROR] {exc}\n"
            "Run powerbi/verification/validate_dax.dax in Power BI Desktop / DAX Studio "
            "and export results to powerbi/verification/actual_kpis.csv first."
        )
        return 2
    except ValueError as exc:
        print(f"[ERROR] Invalid input: {exc}")
        return 2

    for _, r in results.iterrows():
        diff_str = f"{r['abs_diff']:.6f}" if pd.notna(r["abs_diff"]) else "N/A"
        exp_str = f"{r['expected_value']:.4f}" if pd.notna(r["expected_value"]) else "N/A"
        act_str = f"{r['actual_value']:.4f}" if pd.notna(r["actual_value"]) else "N/A"
        print(f"{r['status']} | {r['measure']} | {r['filter_context']} | expected={exp_str} | actual={act_str} | diff={diff_str}")

    counts = results["status"].value_counts().to_dict()
    print(
        f"\nSummary: {counts.get('PASS', 0)} PASS, {counts.get('FAIL', 0)} FAIL, "
        f"{counts.get('MISSING', 0)} MISSING, {counts.get('UNEXPECTED', 0)} UNEXPECTED, "
        f"{counts.get('DUPLICATE', 0)} DUPLICATE, {counts.get('INVALID', 0)} INVALID "
        f"(tolerance={args.tolerance})"
    )
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
