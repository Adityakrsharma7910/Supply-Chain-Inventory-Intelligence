"""Dedicated unit tests for src/compare_powerbi_results.py using temporary CSV fixtures."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.compare_powerbi_results import compare_kpis


def _write_csv(path: Path, rows: list[dict]) -> Path:
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


class TestComparePowerBIResults(unittest.TestCase):
    def test_all_values_match_within_tolerance(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            exp = _write_csv(
                tmp / "expected.csv",
                [
                    {"measure": "Total Revenue", "filter_context": "Overall", "expected_value": 1000.00},
                    {"measure": "Late Delivery Rate", "filter_context": "Overall", "expected_value": 0.5501},
                ],
            )
            act = _write_csv(
                tmp / "actual.csv",
                [
                    {"[measure]": "Total Revenue", "[filter_context]": "Overall", "[actual_value]": 1000.009},
                    {"[measure]": "Late Delivery Rate", "[filter_context]": "Overall", "[actual_value]": 0.55015},
                ],
            )
            df, passed = compare_kpis(exp, act, tolerance=0.01)
            self.assertTrue(passed)
            self.assertTrue((df["status"] == "PASS").all())

    def test_numerical_mismatch_flags_fail(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            exp = _write_csv(tmp / "expected.csv", [{"measure": "Late Delivery Rate", "filter_context": "Region: East", "expected_value": 0.55}])
            act = _write_csv(tmp / "actual.csv", [{"measure": "Late Delivery Rate", "filter_context": "Region: East", "actual_value": 0.58}])
            df, passed = compare_kpis(exp, act, tolerance=0.01)
            self.assertFalse(passed)
            self.assertEqual(df.iloc[0]["status"], "FAIL")

    def test_missing_actual_row_flags_missing(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            exp = _write_csv(tmp / "expected.csv", [{"measure": "Profit Margin", "filter_context": "Overall", "expected_value": 0.15}])
            act = _write_csv(tmp / "actual.csv", [{"measure": "Total Revenue", "filter_context": "Overall", "actual_value": 1000.0}])
            df, passed = compare_kpis(exp, act)
            self.assertFalse(passed)
            statuses = dict(zip(df["measure"], df["status"]))
            self.assertEqual(statuses["Profit Margin"], "MISSING")
            self.assertEqual(statuses["Total Revenue"], "UNEXPECTED")

    def test_unexpected_actual_row_flags_unexpected(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            exp = _write_csv(tmp / "expected.csv", [{"measure": "Total Revenue", "filter_context": "Overall", "expected_value": 100.0}])
            act = _write_csv(
                tmp / "actual.csv",
                [
                    {"measure": "Total Revenue", "filter_context": "Overall", "actual_value": 100.0},
                    {"measure": "Unknown Measure", "filter_context": "Overall", "actual_value": 42.0},
                ],
            )
            df, passed = compare_kpis(exp, act)
            self.assertFalse(passed)
            statuses = dict(zip(df["measure"], df["status"]))
            self.assertEqual(statuses["Unknown Measure"], "UNEXPECTED")

    def test_duplicate_actual_rows_flag_duplicate(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            exp = _write_csv(tmp / "expected.csv", [{"measure": "Total Orders", "filter_context": "Region: East", "expected_value": 10}])
            act = _write_csv(
                tmp / "actual.csv",
                [
                    {"measure": "Total Orders", "filter_context": "Region: East", "actual_value": 10},
                    {"measure": "Total Orders", "filter_context": "Region: East", "actual_value": 10},
                ],
            )
            df, passed = compare_kpis(exp, act)
            self.assertFalse(passed)
            self.assertEqual(df.iloc[0]["status"], "DUPLICATE")

    def test_duplicate_expected_rows_flag_duplicate(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            exp = _write_csv(
                tmp / "expected.csv",
                [
                    {"measure": "Total Orders", "filter_context": "Overall", "expected_value": 100},
                    {"measure": "Total Orders", "filter_context": "Overall", "expected_value": 100},
                ],
            )
            act = _write_csv(tmp / "actual.csv", [{"measure": "Total Orders", "filter_context": "Overall", "actual_value": 100}])
            df, passed = compare_kpis(exp, act)
            self.assertFalse(passed)
            self.assertEqual(df.iloc[0]["status"], "DUPLICATE")

    def test_invalid_numerical_values_text_nan_inf(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            exp = _write_csv(
                tmp / "expected.csv",
                [
                    {"measure": "M1", "filter_context": "Overall", "expected_value": 1.0},
                    {"measure": "M2", "filter_context": "Overall", "expected_value": 2.0},
                    {"measure": "M3", "filter_context": "Overall", "expected_value": 3.0},
                ],
            )
            act = _write_csv(
                tmp / "actual.csv",
                [
                    {"measure": "M1", "filter_context": "Overall", "actual_value": "bad_text"},
                    {"measure": "M2", "filter_context": "Overall", "actual_value": float("nan")},
                    {"measure": "M3", "filter_context": "Overall", "actual_value": float("inf")},
                ],
            )
            df, passed = compare_kpis(exp, act)
            self.assertFalse(passed)
            self.assertTrue((df["status"] == "INVALID").all())

    def test_missing_columns_raises_and_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            exp = _write_csv(tmp / "expected.csv", [{"measure": "Total Revenue", "expected_value": 100.0}])
            act = _write_csv(tmp / "actual.csv", [{"measure": "Total Revenue", "filter_context": "Overall", "actual_value": 100.0}])
            with self.assertRaises(ValueError):
                compare_kpis(exp, act)
            proc = subprocess.run(
                [sys.executable, str(PROJECT_ROOT / "src" / "compare_powerbi_results.py"), "--expected", str(exp), "--actual", str(act)],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)

    def test_empty_input_files_raise_and_exit_nonzero(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            exp = tmp / "expected.csv"
            act = tmp / "actual.csv"
            exp.write_text("", encoding="utf-8")
            act.write_text("measure,filter_context,actual_value\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                compare_kpis(exp, act)
            proc = subprocess.run(
                [sys.executable, str(PROJECT_ROOT / "src" / "compare_powerbi_results.py"), "--expected", str(exp), "--actual", str(act)],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)

    def test_invalid_tolerance_raises_and_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            exp = _write_csv(tmp / "expected.csv", [{"measure": "Total Revenue", "filter_context": "Overall", "expected_value": 100.0}])
            act = _write_csv(tmp / "actual.csv", [{"measure": "Total Revenue", "filter_context": "Overall", "actual_value": 100.0}])
            for bad_tol in (-0.01, float("nan"), float("inf")):
                with self.assertRaises(ValueError):
                    compare_kpis(exp, act, tolerance=bad_tol)
            proc = subprocess.run(
                [sys.executable, str(PROJECT_ROOT / "src" / "compare_powerbi_results.py"), "--expected", str(exp), "--actual", str(act), "--tolerance", "-1"],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
