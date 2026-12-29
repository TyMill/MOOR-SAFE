"""Regression checks for deterministic, read-only cost diagnostic."""
import csv
import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("cost_diagnostic", ROOT / "tools/cost_diagnostic_v091.py")
cost = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cost)


class CostDiagnosticTests(unittest.TestCase):
    def test_exact_reproducibility(self):
        actual = cost.calculate(ROOT)
        expected = json.loads((ROOT / "docs/cost_diagnostic_v091.json").read_text())
        self.assertEqual(actual, expected)
        self.assertEqual(actual["accepted"], 67)
        self.assertEqual(actual["deferred"], 53)
        self.assertEqual(actual["illustrative_break_even_future_cases_fit_and_calibration_only"], 138)
        self.assertEqual(actual["illustrative_break_even_future_cases_including_validation"], 354)
        self.assertAlmostEqual(actual["accepted_solver_hours"] + actual["deferred_solver_hours"],
                               actual["test_solver_hours"])

    def test_tampered_wall_time_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for path in ("docs/audit_v091_tabular.json",
                         "results/test_eval_v091/cases.csv",
                         "results/test_v091/report.json"):
                dst = root / path
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / path, dst)
            p = root / "results/test_eval_v091/cases.csv"
            with p.open(newline="") as f:
                rows = list(csv.DictReader(f))
            rows[0]["wall_s"] = "1.0"
            with p.open("w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=rows[0].keys())
                writer.writeheader()
                writer.writerows(rows)
            with self.assertRaisesRegex(ValueError, "Wall time mismatch"):
                cost.calculate(root)


if __name__ == "__main__":
    unittest.main()
