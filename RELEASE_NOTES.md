# MOOR-SAFE v1.0.0

[Zenodo archive](https://doi.org/10.5281/zenodo.25759730) · [GitHub tag](https://github.com/TyMill/MOOR-SAFE/tree/v1.0.0)

MOOR-SAFE screens floating wind simulation cases using significant wave height and peak period. The software combines linear regression with a one-sided split-conformal margin to decide which cases to retain for detailed mooring analysis.

## Reference campaign

The campaign comprises 204 OpenFAST 5.0.0 simulations of the OC4-DeepCwind semisubmersible with MoorDyn, steady 8 m/s wind and a fixed wave heading of 0°. We used 24 pilot runs for model fitting, 60 separate runs for calibration and 120 held-out runs for evaluation.

## Screening results

For the maximum force across three fairleads over 60–300 s, the fixed rule accepted 67 of 120 cases (55.83%) and deferred all 11 exceedances of the illustrative 1700 kN threshold. With zero false acceptances among 67 accepted cases, the one-sided exact 95% upper confidence limit was 4.37% under independent sampling from the specified synthetic distribution.

The result depends on the observation window. Including the first minute raised four of the same 67 accepted cases above the threshold. The study evaluates a numerical screening decision for one configuration. It does not establish structural capacity, field performance or long-term extreme loads.

## Reproducibility

Start with [README_PUBLICATION.md](README_PUBLICATION.md) to reproduce the analysis and all seven figures from the archived tables using Python. The v0.9.1 campaign is described by the [scenario design](design_v091.json) and [frozen policy](frozen_policy_v091.json).

Local audits verified all 204 binary outputs, matched the OpenFAST executable and source archive by SHA-256, and checked 76 base input files, 204 case manifests, 612 patched files and the listed inputs in all 204 working directories. See the [input verification](docs/input_verification.json) and [binary output audit](docs/audit_v091_raw_local.json). Repeating the file-level checks requires the original simulation files.
