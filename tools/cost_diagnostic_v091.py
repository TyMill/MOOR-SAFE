#!/usr/bin/env python3
"""Read-only post hoc solver-cost accounting; no simulation or policy changes."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def need(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def calculate(root):
    root = Path(root)
    audit_path = root / "docs/audit_v091_tabular.json"
    cases_path = root / "results/test_eval_v091/cases.csv"
    report_path = root / "results/test_v091/report.json"
    audit = load(audit_path)
    need(audit["status"] == "PASS", "Independent tabular audit must pass")
    report = load(report_path)
    with cases_path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    runs = {r["case"]: r for r in report["runs"]}
    need(len(runs) == len(report["runs"]) == len(rows) == audit["test"]["n"],
         "Case count/uniqueness mismatch")
    need({r["case"] for r in rows} == set(runs), "Case IDs mismatch")
    accepted, deferred = [], []
    for row in rows:
        run = runs[row["case"]]
        wall = float(row["wall_s"])
        need(math.isfinite(wall) and wall > 0, "Invalid wall time")
        need(run["status"] == "completed" and run["returncode"] == 0,
             "Incomplete solver run")
        need(math.isclose(wall, float(run["wall_s"]), abs_tol=1e-8, rel_tol=0),
             "Wall time mismatch")
        need(row["pass"] in ("True", "False"), "Invalid archived gate decision")
        (accepted if row["pass"] == "True" else deferred).append(wall)
    need(len(accepted) == audit["test"]["accepted"], "Accepted count mismatch")
    a, d = math.fsum(accepted) / 3600, math.fsum(deferred) / 3600
    full = a + d
    hours = audit["solver_wall_hours_sum"]
    need(math.isclose(full, hours["test"], abs_tol=1e-10, rel_tol=0),
         "Recorded test wall-time sum mismatch")
    setup = hours["train"] + hours["calibration"]
    validation = hours["test"]
    avoided_per_future_case = a / len(rows)

    def breakeven(investment):
        return math.floor(investment / avoided_per_future_case) + 1

    return {
        "scope": "post hoc counterfactual accounting; not measured deployment speedup",
        "inputs_sha256": {str(p.relative_to(root)): digest(p) for p in
                          (audit_path, cases_path, report_path)},
        "test_cases": len(rows),
        "accepted": len(accepted),
        "deferred": len(deferred),
        "test_solver_hours": full,
        "accepted_solver_hours": a,
        "deferred_solver_hours": d,
        "counterfactual_avoidable_solver_fraction": a / full,
        "pilot_plus_calibration_solver_hours": setup,
        "pilot_calibration_plus_validation_solver_hours": setup + validation,
        "illustrative_avoided_solver_hours_per_future_case": avoided_per_future_case,
        "illustrative_break_even_future_cases_fit_and_calibration_only": breakeven(setup),
        "illustrative_break_even_future_cases_including_validation": breakeven(setup + validation),
        "assumptions": [
            "Unchanged frozen policy and future cases with exactly the same aggregate cost/decision distribution as this held-out sample.",
            "Serial summed solver wall times are used as resource proxies, not elapsed parallel campaign time.",
            "Zero surrogate evaluation, data handling, monitoring, revalidation and orchestration costs; these are not measured.",
            "No new solver runs, seed draws, threshold selection or simulation avoidance occurred."
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    print(json.dumps(calculate(args.root), indent=2))
