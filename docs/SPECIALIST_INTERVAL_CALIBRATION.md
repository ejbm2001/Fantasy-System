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


## Five-season chronological holdout

The completed five-season replay covered 90 weeks across 2021-2025. The original specialist interval coverage and conformal challenger coverage were:

| Position | Original specialist coverage | Conformal coverage | Mean conformal width |
|---|---:|---:|---:|
| QB | 53.8% | 81.4% | 21.74 |
| RB | 62.4% | 77.3% | 10.16 |
| WR | 61.9% | 78.4% | 10.69 |
| TE | 68.3% | 78.9% | 7.60 |
| K | 43.3% | 80.8% | 12.76 |
| DEF | 67.0% | 76.3% | 15.90 |
| FLEX | 63.7% | 78.2% | 9.76 |

Point MAE, RMSE and bias are unchanged from the specialist in every cohort. The conformal layer improves interval coverage by widening the ranges based only on earlier finalized errors. The five-season result supports retaining this as a calibration challenger, not promoting it as a universally calibrated production model: RB/WR/TE/DEF/FLEX remain below the nominal 80% target, and future season distribution shift remains possible.

## Full 2016-2026 chronological replay

The completed 2016-2026 replay covers 191 regular-season weeks across ten completed historical seasons plus 16 completed 2026 weeks. The specialist conformal challenger achieved:

| Position | Original specialist coverage | Conformal coverage | Mean conformal width |
|---|---:|---:|---:|
| QB | 52.8% | 81.8% | 22.51 |
| RB | 59.1% | 77.3% | 10.88 |
| WR | 59.4% | 77.1% | 10.81 |
| TE | 65.7% | 78.9% | 8.23 |
| K | 44.2% | 80.2% | 12.59 |
| DEF | 65.6% | 76.7% | 16.24 |
| FLEX | 60.8% | 77.6% | 10.18 |

The point MAE, RMSE and bias are exactly unchanged from the specialist model for every position. The conformal layer improves interval coverage without altering the point prediction. RB/WR/TE/DEF/FLEX remain modestly below the nominal 80% target; QB and K are at or above it. FLEX overlaps RB/WR/TE and is not a separate position cohort.

## Interpretation and guardrails

- This is a 16-week 2026 holdout result, not proof of stable calibration across all seasons or future distributions.
- The 80% target is a calibration objective, not a guarantee of 80% coverage on every finite sample.
- Coverage must be evaluated with interval width and proper interval scores; wider intervals can improve coverage while reducing usefulness.
- Do not tune target coverage on the same holdout used for final reporting.
- Do not promote the challenger to production until the full 2016-2026 chronological replay, untouched future weeks, and position-level calibration diagnostics are reviewed.
- Continue to report WR and DEF undercoverage explicitly; do not label all position intervals as calibrated merely because the overall aggregate is close to 80%.

## Reproducibility

- 2026 blind replay and conformal scorecard artifact: https://github.com/ejbm2001/Fantasy-System/actions/runs/52975762361
- Five-season replay and pooled conformal scorecard artifact: https://github.com/ejbm2001/Fantasy-System/actions/runs/52975762482
- Full 2016-2026 chronological replay and conformal scorecard artifact: https://github.com/ejbm2001/Fantasy-System/actions/runs/52975769614
- Code: `dna/position_meta_ensemble.py`
- Tests: `tests/test_position_meta_ensemble.py`
- Multi-season integration: `scripts/run_five_year_backtest.py` and `scripts/run_meta_ensemble_backtest.py`
