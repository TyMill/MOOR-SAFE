# MOOR-SAFE

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25759730.svg)](https://doi.org/10.5281/zenodo.25759730)

MOOR-SAFE uses significant wave height and peak period to screen proposed floating wind simulations for high mooring loads. A linear model with a one-sided conformal margin identifies cases that can be set aside under a fixed decision rule. The remaining cases are deferred for full simulation.

[Reproduce the analysis](README_PUBLICATION.md) · [Release notes](RELEASE_NOTES.md) · [Archived source](https://github.com/TyMill/MOOR-SAFE/tree/v1.0.0)

## Reference result

The campaign used 204 OpenFAST simulations of the OC4-DeepCwind semisubmersible, with 24 cases for fitting, 60 for calibration and 120 for testing.

| Held-out result | Value |
| --- | ---: |
| Cases accepted for screening out | 67/120 (55.83%) |
| Cases deferred for simulation | 53/120 |
| Threshold exceedances among accepted cases | 0/67 |
| Threshold exceedances deferred | 11/11 |
| One-sided 95% upper confidence limit on risk among accepted cases | 4.37% |

These results apply to the peak across three fairleads over **60–300 s** under the specified synthetic sampling assumptions. Including the first minute raises four accepted peaks above 1700 kN. The threshold is illustrative and does not establish structural capacity.

## Reproduce the results

Start in the directory containing `SHA256SUMS.txt`. Follow the [Python 3.12 instructions](README_PUBLICATION.md#replay) to check the files, reproduce the analysis, regenerate seven figures and run the tests. The replay uses archived tables and requires no OpenFAST installation.

- [Scenario design](design_v091.json) and [frozen screening rule](frozen_policy_v091.json)
- [Tabular audit](docs/audit_v091_tabular.json) and [figures](docs/figures/)
- [Original input verification](docs/input_verification.json) and [binary output audit](docs/audit_v091_raw_local.json)

Repeating the original file-level checks requires the simulation files described in the [verification instructions](README_PUBLICATION.md#checks-requiring-original-files).

## Cite the software

Miller, T. (2026). *TyMill/MOOR-SAFE: Publication release* (v1.0.0) [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.25759730

The [Zenodo record](https://zenodo.org/records/25759730) lists CC BY 4.0 for the archived deposit. Third-party inputs are excluded from this package.
