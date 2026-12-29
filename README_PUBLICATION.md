# MOOR-SAFE v1.0.0 — reproduction of the fixed mooring screening experiment

Run all commands from the repository root or the extracted directory containing `SHA256SUMS.txt`. In Supplementary material 2 this directory is named `publication`. The campaign protocol is v0.9.1. The earlier pilot was v0.8.1. Directory and script names retain these identifiers.

The case tables and decisions refer to OC4-DeepCwind, fixed geometry, steady 8 m/s wind, zero-degree waves, MD40, and sampled peak fairlead force over 60–300 s. The threshold is illustrative. No new solver run or threshold selection is required. This is a research reproducibility package. It does not certify engineering safety.

## Replay

Check the manifest from the same revision before regenerating any files. On macOS run `shasum -a 256 -c SHA256SUMS.txt`. On Linux run `sha256sum -c SHA256SUMS.txt`. Every listed file should pass. The archived release and the current branch have separate manifests because the documentation has changed.

Create an isolated Python 3.12 environment on macOS or Linux. Run without Python optimisation so consistency assertions remain enabled.

    python3.12 -m venv .venv
    source .venv/bin/activate

    python -m pip install -r requirements-replay.txt
    python tools/audit_v091.py
    python tools/cost_diagnostic_v091.py
    python tools/engineering_rc2.py > docs/engineering_rc2.json
    python tools/plot_publication.py
    python tools/plot_windows.py
    python -m unittest discover -s tests -v

These commands read the archived evidence and refresh the diagnostics and graphics. The first plotting script creates Figures 1–4 and S1–S2, the second Figure 5. Vector PDFs and SVGs and 600 dpi PNGs are accompanied by figure_provenance.json and figure5_provenance.json in docs/figures. Rendering bytes can depend on the operating system, fonts and dependency versions. The local raw audit JSON must remain byte-identical. Inspect the scientific values independently of rendering differences. The original campaign scripts at the root are included for provenance and are not needed as commands for this replay.

## Evidence and scope

The primary result is 0 false acceptances among 67 accepted of 120, upper one-sided 95% limit 4.3728%. The auxiliary window and motion analyses, analytical boundary and sample-size calculations, point-only comparison and cost accounting are descriptive. No tuning or new pseudorandom draws enter this package. The archived wave seeds are in the design tables. The pilot predictions derive from MOOR-SAFE_v0.9_analysis.zip (SHA-256 e6555e0e9e6cde58cff2d700ec1bdcbc569658c102b7fb4df5ea32bab96ca2df). The original oof_predictions.csv is named pilot_oof/predictions.csv. The archived Gaussian process, forest and XGBoost used random_state=42. The replay checks the seven sets of held-out pilot errors from predictions and refits OLS and the mean independently. It does not retrain the five remaining pilot estimators.

In the distributed copy of results/surrogate_smoke_v081/report.json only, the absolute local prefix of the reused_from path was removed for privacy. The original report SHA-256 was 4e4806176fbd0f72414a8b5ccd21cecb1eb817a998701557d2ecadc4f6f390b4. The record now uses the project-relative path. No labels, hashes of simulation outputs, scenario files, model parameters or gate decisions were edited.

## Checks requiring original files

For another raw binary check, use python tools/audit_v091.py --raw --raw-root "/path/to/original/project" from this package. It expects original results directories with local.outb files. The stored docs/audit_v091_raw_local.json records the 204-case check performed on the simulation machine. Peak reconstruction covers fairlead and anchor forces. Tabular motion summaries are not a new binary extraction of the motion channels.

For the other check run python3 tools/verify_moor_mac.py --project-root "/path/to/original/project". It expects the original MOOR-SAFE_results_v03.zip, executable, input manifests, patched files and work directories. See --help for overrides. This script uses the standard library only and writes a timestamped JSON to Downloads. It neither runs the simulator nor makes network requests. PASS requires every checked file. PARTIAL reports missing work trees. CHECK_REQUIRED or INCOMPLETE calls for examination of the JSON. The separate local report docs/input_verification.json records PASS for the executable and source archive digests, all 76 base files, 204 case manifests, 612 patched files and all listed inputs in 204 work directories. One reused pilot run was checked at its legacy location. The earlier raw and tabular reports retain their original scope and are preserved byte for byte. Their lists of outstanding items predate this separate check. File integrity at the time of inspection cannot establish when a simulation ran or when a decision was frozen.

This lightweight package omits the original binary output archive, executable, work trees and third-party model inputs. Availability of these inputs and applicable redistribution rights must be assessed separately.

## Archived version

The [v1.0.0 source tree](https://github.com/TyMill/MOOR-SAFE/tree/v1.0.0) corresponds to the [Zenodo software release](https://doi.org/10.5281/zenodo.25759730). The [scenario design](design_v091.json) and [frozen policy](frozen_policy_v091.json) record the inputs and decision parameters used in the replay.
