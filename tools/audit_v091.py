#!/usr/bin/env python3
"""Read-only, independent audit of MOOR-SAFE v0.8.1/v0.9.1.

Default mode checks tabular evidence without importing the original evaluator.
--raw additionally verifies each archived OpenFAST binary and recomputes all
fairlead/anchor peaks. It requires NumPy, but never starts the solver.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import struct
import sys
from pathlib import Path
from statistics import median

TRAIN = ("surrogate_smoke_v081", "surrogate_remaining_v081")
CAL = ("cal_smoke_v091", "cal_rest_v091")
TEST = ("test_v091",)
WINDOWS = (0, 60, 120)
DESIGN_FIELDS = ("case", "group", "hs_m", "tp_s", "heading_deg", "wind_mps", "seed")


class AuditError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise AuditError(message)


def near(a, b, label, atol=1e-8):
    a, b = float(a), float(b)
    require(math.isfinite(a) and math.isfinite(b) and abs(a - b) <= atol,
            f"{label}: {a!r} != {b!r}")


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def unique(rows, key, label):
    result = {}
    for row in rows:
        k = key(row)
        require(k not in result, f"Duplicate {label}: {k}")
        result[k] = row
    return result


def compare_design(a, b, label, prospective=True):
    fields = DESIGN_FIELDS + (("partition",) if prospective else ())
    for k in fields:
        if k in ("hs_m", "tp_s", "heading_deg", "wind_mps"):
            near(a[k], b[k], f"{label}/{k}")
        elif k == "seed":
            require(int(a[k]) == int(b[k]), f"{label}/{k}")
        else:
            require(a[k] == b[k], f"{label}/{k}")


def cp_upper(events, n, confidence=0.95):
    """One-sided exact binomial upper limit, from CDF inversion."""
    require(0 <= events <= n and 0 < confidence < 1, "Invalid binomial arguments")
    if n == 0 or events == n:
        return 1.0
    if events == 0:
        return -math.expm1(math.log1p(-confidence) / n)
    lo, hi = 0.0, 1.0
    for _ in range(80):
        p = (lo + hi) / 2
        cdf = math.fsum(math.comb(n, k) * p**k * (1-p)**(n-k)
                        for k in range(events + 1))
        if cdf > 1 - confidence:
            lo = p
        else:
            hi = p
    return (lo + hi) / 2


def fit_ols(rows):
    """Independent two-feature OLS with intercept via centered normal equations."""
    n = len(rows)
    require(n >= 3, "Too few training rows")
    xs = [(float(r["hs_m"]), float(r["tp_s"]),
           float(r["fairlead_system_peak_N"]) / 1000) for r in rows]
    mx, mz, my = (math.fsum(r[i] for r in xs) / n for i in range(3))
    centered = [(x-mx, z-mz, y-my) for x, z, y in xs]
    xx = math.fsum(x*x for x, z, y in centered)
    zz = math.fsum(z*z for x, z, y in centered)
    xz = math.fsum(x*z for x, z, y in centered)
    xy = math.fsum(x*y for x, z, y in centered)
    zy = math.fsum(z*y for x, z, y in centered)
    det = xx*zz-xz*xz
    require(det > 0, "Training design is singular")
    bx, bz = (xy*zz-zy*xz)/det, (zy*xx-xy*xz)/det
    return my-bx*mx-bz*mz, bx, bz


def grouped_cv(rows):
    groups = sorted({r["group"] for r in rows})
    require(len(groups) == 12 and all(sum(r["group"] == g for r in rows) == 2 for g in groups),
            "Expected 12 pilot groups with two replicates each")
    errors = {"mean": [], "ols": []}
    for group in groups:
        train = [r for r in rows if r["group"] != group]
        hold = [r for r in rows if r["group"] == group]
        b0, b1, b2 = fit_ols(train)
        mean = math.fsum(float(r["fairlead_system_peak_N"])/1000 for r in train)/len(train)
        for r in hold:
            y = float(r["fairlead_system_peak_N"])/1000
            errors["mean"].append(y-mean)
            errors["ols"].append(y-(b0+b1*float(r["hs_m"])+b2*float(r["tp_s"])))
    return {name: {"rmse_kN": math.sqrt(math.fsum(e*e for e in errs)/len(errs)),
                   "mae_kN": math.fsum(abs(e) for e in errs)/len(errs)}
            for name, errs in errors.items()}


def read_binary_peaks(path):
    """Read uncompressed little-endian OpenFAST ID=3; no solver import."""
    import numpy as np
    raw = path.read_bytes()
    require(len(raw) >= 30, f"Short output: {path}")
    fmt, nc, nt = struct.unpack_from("<hii", raw)
    require(fmt == 3 and 1 <= nc <= 10000 and nt == 24001, f"Unexpected header: {path}")
    t0, dt, dl = struct.unpack_from("<ddi", raw, 10)
    near(t0, 0, "time origin")
    near(dt, 0.0125, "time step", 1e-12)
    pos = 30 + dl
    require(dl >= 0 and pos + 20*(nc+1) + 8*nt*nc == len(raw),
            f"Unexpected binary size: {path}")
    names = [raw[pos+10*i:pos+10*(i+1)].decode("ascii").strip() for i in range(nc+1)]
    pos += 10*(nc+1)
    units = [raw[pos+10*i:pos+10*(i+1)].decode("ascii").strip() for i in range(nc+1)]
    pos += 10*(nc+1)
    require(len(set(names)) == len(names) and names[0] == "Time" and units[0] == "(s)",
            f"Invalid channel table: {path}")
    matrix = np.frombuffer(raw, dtype="<f8", offset=pos).reshape(nt, nc)
    require(bool(np.isfinite(matrix).all()), f"Nonfinite binary output: {path}")
    t = t0 + dt*np.arange(nt)
    require(bool(np.allclose(t, .0125*np.arange(nt), rtol=0, atol=1e-8)),
            f"Time grid mismatch: {path}")
    output = {w: {} for w in WINDOWS}
    scale = {"(N)": 1, "[N]": 1, "(kN)": 1000, "[kN]": 1000}
    for quantity, prefix in (("fairlead", "FAIRTEN"), ("anchor", "ANCHTEN")):
        channels = []
        for i in range(1, 4):
            k = f"{prefix}{i}"
            require(k in names, f"Missing {k}: {path}")
            j = names.index(k)
            require(units[j] in scale, f"Unexpected units for {k}: {path}")
            col = matrix[:, j-1] * scale[units[j]]
            require(bool((col >= 0).all()), f"Negative tension: {path}/{k}")
            channels.append(col)
        for w in WINDOWS:
            mask = t >= w
            for i, col in enumerate(channels, 1):
                output[w][f"{quantity}_{i}_peak_N"] = float(col[mask].max())
            output[w][f"{quantity}_system_peak_N"] = max(
                output[w][f"{quantity}_{i}_peak_N"] for i in range(1, 4))
    return output


def audit(root, verify_raw=False, raw_root=None):
    raw_root = root if raw_root is None else raw_root
    policy_path = root / "frozen_policy_v091.json"
    design_path = root / "design_v091.json"
    script_path = root / "surrogate_campaign_v091.py"
    lock_path = root / "results/cal_lock_v091/calibration_lock.json"
    policy, design, lock = map(read_json, (policy_path, design_path, lock_path))
    report = read_json(root / "results/test_eval_v091/test_report.json")
    require(policy["features"] == ["hs_m", "tp_s"] and policy["model"] == "linear OLS"
            and policy["target"] == "fairlead_system_peak_N" and policy["target_scale"] == "kN"
            and (policy["start_s"], policy["end_s"]) == (60, 300),
            "Unexpected frozen model")
    require(policy["calibration_n"] == 60 and policy["test_n"] == 120
            and policy["alpha_marginal"] == .05 and policy["conditional_risk_target"] == .05
            and policy["confidence"] == .95 and policy["illustrative_threshold_kN"] == 1700,
            "Unexpected frozen protocol")
    require(sha(policy_path) == lock["policy_sha256"], "Policy hash mismatch")
    require(sha(design_path) == policy["design_sha256"] == lock["design_sha256"], "Design hash mismatch")
    require(sha(lock_path) == report["calibration_lock_sha256"], "Calibration lock hash mismatch")
    require(lock["threshold_kN"] == policy["illustrative_threshold_kN"], "Threshold mismatch")
    design_by_id = unique(design, lambda x: x["case"], "prospective design case")
    require(len(design_by_id) == 180, "Prospective design count")
    require({d["partition"] for d in design} == {"calibration", "test"}, "Prospective design partition")
    for d in design:
        require(1.5 <= d["hs_m"] <= 4.5 and 8 <= d["tp_s"] <= 14
                and d["heading_deg"] == 0 and d["wind_mps"] == 8,
                f"Out-of-domain design {d['case']}")

    all_runs, tables, raw_checked, report_dirs = {}, {}, 0, {}
    for folder in TRAIN + CAL + TEST:
        prospective = folder in CAL + TEST
        phase = "train" if folder in TRAIN else "calibration" if folder in CAL else "test"
        rel = Path("results") / folder
        base = root / rel
        r = read_json(base / "report.json")
        require(r["status"] == "completed" and r["duration_s"] == 300
                and tuple(r["windows_s"]) == WINDOWS, f"Invalid report {folder}")
        require(r["exe_sha256"] == lock["exe_sha256"] and r["archive_sha256"] == lock["archive_sha256"],
                f"Reference provenance mismatch: {folder}")
        if prospective:
            require(r["campaign_version"] == "0.9.1"
                    and r["script_sha256"] == sha(script_path)
                    and r["design_sha256"] == sha(design_path), f"Prospective provenance {folder}")
        else:
            require(r["campaign_version"] == "0.8.1", f"Training version {folder}")
        rr = unique(r["runs"], lambda x: x["case"], folder + " run")
        dd = unique(r["design"], lambda x: x["case"], folder + " report design")
        cc = unique(read_csv(base / "design.csv"), lambda x: x["case"], folder + " csv design")
        tt = unique(read_csv(base / "targets.csv"), lambda x: (x["case"], int(x["start_s"])),
                    folder + " target")
        require(set(rr) == set(dd) == set(cc), f"Case set mismatch in {folder}")
        require(set(tt) == {(case, w) for case in rr for w in WINDOWS}, f"Target window set mismatch in {folder}")
        for case, run in rr.items():
            require(case not in all_runs, f"Overlapping case: {case}")
            require(run["status"] == "completed" and run["returncode"] == 0
                    and run["ic_convergence_reported"] is True and run["samples"] == 24001,
                    f"Incomplete run {case}")
            require(math.isfinite(run["wall_s"]) and run["wall_s"] > 0, f"Invalid wall time: {case}")
            compare_design(run, dd[case], case, prospective)
            compare_design(run, cc[case], case, prospective)
            if prospective:
                require(case in design_by_id and run["partition"] == phase,
                        f"Unexpected prospective case {case}")
                compare_design(run, design_by_id[case], case)
            else:
                require(run["heading_deg"] == 0 and run["wind_mps"] == 8, f"Training domain mismatch: {case}")
            for w in WINDOWS:
                target = tt[case, w]
                compare_design(run, target, case, prospective)
                require(int(target["end_s"]) == 300 and int(target["samples"]) == 24001-80*w,
                        f"Invalid window: {case}/{w}")
                for q in ("fairlead", "anchor"):
                    values = [float(target[f"{q}_{i}_peak_N"]) for i in range(1, 4)]
                    require(all(math.isfinite(v) and v >= 0 for v in values), f"Invalid force: {case}/{w}")
                    near(max(values), target[f"{q}_system_peak_N"], f"System max {case}/{w}")
            if verify_raw:
                binary = raw_root / rel / case / "local.outb"
                require(sha(binary) == run["output_sha256"], f"Raw SHA-256 mismatch: {case}")
                for w, peaks in read_binary_peaks(binary).items():
                    for key, v in peaks.items():
                        near(v, tt[case, w][key], f"Raw peak {case}/{w}/{key}", 1e-6)
                raw_checked += 1
            all_runs[case] = run
            tables[case] = tt[case, 60]
            report_dirs[case] = phase

    phases = {p: sorted(c for c, phase in report_dirs.items() if p == phase)
              for p in ("train", "calibration", "test")}
    require({p: len(ids) for p, ids in phases.items()} == {"train": 24, "calibration": 60, "test": 120},
            "Unexpected partition sizes")
    require(set(phases["calibration"] + phases["test"]) == set(design_by_id), "Incomplete prospective cases")
    require(len({r["seed"] for r in all_runs.values()}) == len(all_runs), "Repeated wave seed across phases")
    require(len({r["output_sha256"] for r in all_runs.values()}) == len(all_runs), "Repeated output hash across phases")
    train_rows = [tables[c] for c in phases["train"]]
    fit = fit_ols(train_rows)
    cv = grouped_cv(train_rows)
    for a, b in zip(fit, [policy["intercept_kN"]] + policy["coefficients"]):
        near(a, b, "Reconstructed OLS coefficient")
    def predicted(c):
        return policy["intercept_kN"] + sum(float(tables[c][k])*v
                                            for k, v in zip(policy["features"], policy["coefficients"]))
    def observed(c):
        return float(tables[c]["fairlead_system_peak_N"]) / 1000
    residual = {c: observed(c)-predicted(c) for c in phases["calibration"]+phases["test"]}
    rank = math.ceil((len(phases["calibration"])+1)*(1-policy["alpha_marginal"]))
    margin = max(0., sorted(residual[c] for c in phases["calibration"])[rank-1])
    require(lock["n"] == len(phases["calibration"]) and lock["rank"] == rank, "Calibration rank or count")
    near(margin, lock["margin_kN"], "Recomputed conformal margin")
    require(lock["calibration_output_hashes"] == [all_runs[c]["output_sha256"] for c in phases["calibration"]],
            "Calibration hash list mismatch")

    threshold = policy["illustrative_threshold_kN"]
    accepted = []
    false_accept = []
    misses = []
    for phase, folder in (("calibration", "cal_lock_v091"), ("test", "test_eval_v091")):
        rows = unique(read_csv(root / "results" / folder / "cases.csv"), lambda x: x["case"], phase+" cases")
        require(set(rows) == set(phases[phase]), f"{phase} evaluation case mismatch")
        for c, row in rows.items():
            run = all_runs[c]
            for k in ("hs_m", "tp_s", "seed", "wall_s"):
                near(row[k], run[k], f"{phase}/{c}/{k}")
            require(row["output_sha256"] == run["output_sha256"], f"Evaluation hash mismatch: {c}")
            near(row["observed_kN"], observed(c), f"Observed {c}")
            near(row["predicted_kN"], predicted(c), f"Predicted {c}")
            near(row["residual_kN"], residual[c], f"Residual {c}")
            if phase == "test":
                upper = predicted(c)+margin
                decision = upper <= threshold
                fa = decision and observed(c) > threshold
                miss = observed(c) > upper
                near(row["upper_kN"], upper, f"Upper {c}")
                for key, value in (("pass", decision), ("false_accept", fa), ("bound_miss", miss)):
                    require(row[key] == str(value), f"Decision mismatch {c}/{key}")
                if decision: accepted.append(c)
                if fa: false_accept.append(c)
                if miss: misses.append(c)
    n = len(phases["test"])
    a, f = len(accepted), len(false_accept)
    upper = cp_upper(f, a, policy["confidence"])
    for k, v in (("n", n), ("accepted", a), ("false_accepts", f),
                 ("marginal_bound_misses", len(misses))):
        require(report[k] == v, f"Test report mismatch {k}")
    for k, v in (("coverage", a/n), ("conditional_risk_upper", upper),
                 ("confidence", policy["confidence"]), ("risk_target", policy["conditional_risk_target"])):
        near(report[k], v, f"Test report {k}")
    require((report["conditional_risk_estimate"] is None if a == 0
             else abs(report["conditional_risk_estimate"]-f/a) < 1e-12), "Risk estimate mismatch")
    met = bool(a > 0 and upper <= policy["conditional_risk_target"])
    require(report["criterion_met"] is met, "Risk criterion flag mismatch")
    baseline = [c for c in phases["test"] if predicted(c) <= threshold]
    baseline_fa = sum(observed(c) > threshold for c in baseline)
    below = sum(observed(c) <= threshold for c in phases["test"])
    return {
        "status": "PASS",
        "scope": "fixed synthetic input distribution, illustrative threshold, 60–300 s window; not structural certification",
        "audit_level": "raw_binary_and_tabular" if verify_raw else "tabular_only",
        "raw_binary_cases_verified": raw_checked,
        "partition_counts": {p: len(ids) for p, ids in phases.items()},
        "unique_seeds": len({r["seed"] for r in all_runs.values()}),
        "unique_output_hashes": len({r["output_sha256"] for r in all_runs.values()}),
        "reconstructed_ols": list(fit),
        "exploratory_leave_one_group_out_cv": cv,
        "conformal": {"n": len(phases["calibration"]), "rank": rank, "margin_kN": margin},
        "test": {"n": n, "accepted": a, "coverage": a/n, "false_accepts": f,
                 "conditional_risk_upper_95": upper, "criterion_met": met,
                 "marginal_bound_misses": len(misses), "observed_at_or_below_threshold": below,
                 "observed_at_or_below_threshold_deferred": below - (a-f)},
        "diagnostic_ungated_ols": {"accepted": len(baseline), "false_accepts": baseline_fa,
                                  "coverage": len(baseline)/n,
                                  "conditional_risk_upper_95": cp_upper(baseline_fa, len(baseline))},
        "solver_wall_hours_sum": {p: math.fsum(all_runs[c]["wall_s"] for c in ids)/3600
                                  for p, ids in phases.items()},
        "test_median_solver_wall_seconds": median(all_runs[c]["wall_s"] for c in phases["test"]),
        "warning_counts_per_run": sorted({r["warnings"] for r in all_runs.values()}),
        "training_reused_runs": sum(bool(all_runs[c].get("reused")) for c in phases["train"]),
        "unverified": ["physical validation; real-site or extreme-load generalization",
                       "time of freeze relative to testing is not proven by a later repository commit",
                       "original executable and source archive bytes; full input-deck manifest verification",
                       "PRNG stream construction is not reconstructed; archived design and seeds are preserved"]
                      + ([] if verify_raw else ["raw binary SHA-256 and force peaks; run with --raw locally"]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--raw", action="store_true", help="Verify all 204 local.outb files; requires NumPy")
    parser.add_argument("--raw-root", type=Path, help="Alternative root containing results/ directories")
    parser.add_argument("--json", type=Path, help="Write new JSON report; refuses to overwrite")
    args = parser.parse_args()
    if args.raw_root and not args.raw:
        parser.error("--raw-root requires --raw")
    try:
        result = audit(args.root, args.raw, args.raw_root)
        rendered = json.dumps(result, indent=2, allow_nan=False) + "\n"
        if args.json:
            with args.json.open("x", encoding="utf-8") as f:
                f.write(rendered)
        print(rendered, end="")
        return 0
    except (AuditError, OSError, ValueError, KeyError, TypeError, ImportError, struct.error) as error:
        print(f"AUDIT FAILED: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
