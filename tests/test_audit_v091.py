"""Tests for the independent, non-destructive v0.9.1 audit."""
import importlib.util
import json
import shutil
import struct
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("audit_v091", ROOT / "tools/audit_v091.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class AuditTests(unittest.TestCase):
    def test_exact_risk_limits(self):
        self.assertAlmostEqual(module.cp_upper(0, 67), 0.043727554781889444, places=14)
        self.assertAlmostEqual(module.cp_upper(1, 89), 0.052193770838550535, places=14)
        self.assertLess(module.cp_upper(0, 59), .05)
        self.assertGreater(module.cp_upper(0, 58), .05)
        self.assertEqual(module.cp_upper(0, 0), 1.)

    def test_full_metadata_audit(self):
        r = module.audit(ROOT)
        self.assertEqual(r["partition_counts"], {"train": 24, "calibration": 60, "test": 120})
        self.assertEqual(r["unique_seeds"], 204)
        self.assertEqual(r["test"]["accepted"], 67)
        self.assertEqual(r["test"]["false_accepts"], 0)
        self.assertTrue(r["test"]["criterion_met"])
        self.assertAlmostEqual(r["conformal"]["margin_kN"], 78.69136782492387)
        self.assertAlmostEqual(r["exploratory_leave_one_group_out_cv"]["ols"]["rmse_kN"], 77.5193352788045)
        self.assertEqual(r["audit_level"], "tabular_only")

    def test_tampered_calibration_lock_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("frozen_policy_v091.json", "design_v091.json", "surrogate_campaign_v091.py",
                         "results/cal_lock_v091/calibration_lock.json",
                         "results/test_eval_v091/test_report.json"):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, root / name)
            lock_path = root / "results/cal_lock_v091/calibration_lock.json"
            lock = json.loads(lock_path.read_text())
            lock["margin_kN"] -= 1
            lock_path.write_text(json.dumps(lock))
            with self.assertRaisesRegex(module.AuditError, "Calibration lock hash mismatch"):
                module.audit(root)

    def test_tampered_test_decision_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = ["frozen_policy_v091.json", "design_v091.json", "surrogate_campaign_v091.py",
                     "results/cal_lock_v091/calibration_lock.json", "results/cal_lock_v091/cases.csv",
                     "results/test_eval_v091/test_report.json", "results/test_eval_v091/cases.csv"]
            files += [f"results/{folder}/{file}" for folder in module.TRAIN + module.CAL + module.TEST
                      for file in ("report.json", "targets.csv", "design.csv")]
            for name in files:
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, root / name)
            cases = root / "results/test_eval_v091/cases.csv"
            rows = module.read_csv(cases)
            rows[0]["pass"] = "True" if rows[0]["pass"] == "False" else "False"
            import csv
            with cases.open("w", newline="") as f:
                out = csv.DictWriter(f, fieldnames=list(rows[0]))
                out.writeheader()
                out.writerows(rows)
            with self.assertRaisesRegex(module.AuditError, "Decision mismatch"):
                module.audit(root)

    def test_raw_mode_fails_when_archive_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                module.audit(ROOT, verify_raw=True, raw_root=Path(tmp))

    def test_raw_peak_reader_and_corruption(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("NumPy required for raw-binary reader")
        # Deterministic non-experimental fixture, not a simulator result.
        names = ["Time"] + [f"FAIRTEN{i}" for i in range(1,4)] + [f"ANCHTEN{i}" for i in range(1,4)]
        units = ["(s)"] + ["(N)"]*6
        strings = lambda seq: b"".join(s.encode().ljust(10, b" ") for s in seq)
        matrix = np.zeros((24001, 6), dtype="<f8")
        matrix[:, :] = [1.,2.,3.,4.,5.,6.]
        matrix[1, 0] = 100.
        matrix[4801, 1] = 200.
        matrix[9601, 2] = 300.
        header = struct.pack("<hiiddi", 3, 6, 24001, 0., .0125, 0) + strings(names) + strings(units)
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp)/"fixture.outb"
            file.write_bytes(header + matrix.tobytes())
            peaks = module.read_binary_peaks(file)
            self.assertEqual(peaks[0]["fairlead_1_peak_N"], 100.)
            self.assertEqual(peaks[60]["fairlead_1_peak_N"], 1.)
            self.assertEqual(peaks[60]["fairlead_2_peak_N"], 200.)
            self.assertEqual(peaks[120]["fairlead_2_peak_N"], 2.)
            self.assertEqual(peaks[120]["fairlead_system_peak_N"], 300.)
            self.assertEqual(peaks[120]["anchor_system_peak_N"], 6.)
            file.write_bytes(file.read_bytes()[:-1])
            with self.assertRaisesRegex(module.AuditError, "Unexpected binary size"):
                module.read_binary_peaks(file)


if __name__ == "__main__":
    unittest.main()
