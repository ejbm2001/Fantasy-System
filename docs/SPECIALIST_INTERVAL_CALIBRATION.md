# D.N.A. specialist interval calibration challenger

## Method

`build_specialist_conformal_ledger` retains every specialist point forecast unchanged and replaces only its uncertainty interval once at least 30 earlier specialist forecast errors have final outcomes by the target week's issue cutoff. The interval radius is the finite-sample split-conformal quantile of prior absolute errors, with an 80% target. If the sample gate is not met, the original interval is retained and explicitly labeled uncalibrated.

This is separate from point-model selection: the conformal interval challenger cannot improve MAE, RMSE or ranking because its point forecasts are identical to the specialist.

## 2026 blind holdout

The completed 2026 blind replay included 16 fully completed regular-season weeks. It scored the following specialist conformal intervals:

| Position | n | Coverage | Mean interval width | MAE |
|---|---:|---:|---:|---:|
| QB | 1,685 | 79.3% | 19.94 | 5.000 |
| RB | 2,934 | 79.6% | 11.57 | 3.064 |
| WR | 4,855 | 75.4% | 8.79 | 2.890 |
| TE | 2,769 | 82.1% | 9.55 | 2.324 |
| K | 571 | 79.3% | 13.18 | 3.855 |
| DEF | 480 | 75.4% | 15.06 | 5.022 |
| FLEX | 10,559 | 78.3% | 9.76 | 2.790 |

The specialist conformal point MAE and bias are exactly the same as the underlying specialist model for every position, as designed. Coverage is near the nominal target for QB/RB/TE/K/FLEX but WR and DEF remain under target. FLEX is a pooled, overlapping RB/WR/TE cohort, not an independent position.

## Interpretation and guardrails

- This is a 16-week 2026 holdout result, not proof of stable calibration across all seasons or future distributions.
- The 80% target is a calibration objective, not a guarantee of 80% coverage on every finite sample.
- Coverage must be evaluated with interval width and proper interval scores; wider intervals can improve coverage while reducing usefulness.
- Do not tune target coverage on the same holdout used for final reporting.
- Do not promote the challenger to production until the full 2016-2026 chronological replay, untouched future weeks, and position-level calibration diagnostics are reviewed.
- Continue to report WR and DEF undercoverage explicitly; do not label all position intervals as calibrated merely because the overall aggregate is close to 80%.

## Reproducibility

- 2026 blind replay and conformal scorecard artifact: https://github.com/ejbm2001/Fantasy-System/actions/runs/52975762361
- Code: `dna/position_meta_ensemble.py`
- Tests: `tests/test_position_meta_ensemble.py`
- Multi-season integration: `scripts/run_five_year_backtest.py` and `scripts/run_meta_ensemble_backtest.py`
