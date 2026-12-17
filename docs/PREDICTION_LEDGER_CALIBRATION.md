# D.N.A. Historical Data & Prediction Calibration Engine

## Purpose
Preserve forecasts as issued and score them against sourced outcomes. This provides a foundation for the Prediction Ledger, accuracy proof center and later calibration work.

## Record contract
- `ForecastRecord` is immutable and includes a unique ID, issue timestamp, subject, category, binary or numeric forecast, event description, horizon, decision ID, model version and optional evidence snapshot.
- `OutcomeObservation` references exactly one forecast and includes a resolution timestamp, status, source and a type-appropriate actual outcome.
- The pure `build_calibration_report` validates records, rejects duplicate/orphan/future outcomes, excludes unknown outcomes and computes metrics.

## Metrics
- Binary probabilities: Brier score and log loss.
- Calibration: observed frequency versus mean predicted probability in probability bins.
- Numeric projections: mean absolute error and signed mean error.
- Slices: metrics by forecast category.

Lower Brier, log loss and MAE are better. Signed numeric error reveals systematic over- or under-prediction.

## Non-negotiable safeguards
1. Forecasts are append-only and immutable; corrections create a new linked forecast, never overwrite the original.
2. Record issue time and model version before the event cutoff.
3. Only sourced, verified outcomes are scored.
4. Never count unknown, orphan, duplicate or future-dated outcomes.
5. Do not treat small-sample calibration bins as meaningful.
6. Do not automatically tune provider reliability or model weights from this report.
7. Use time-ordered train/validation/test splits and compare champion versus challenger before any model change.
8. Keep scoring settings and fantasy league identity attached to fantasy-point outcomes; never mix scoring formats or Yahoo leagues.

## Integration status
The calibration module is a deterministic metric engine. Durable append-only storage, automated outcome feeds, scoring-format-specific actuals, minimum sample-size policies, dashboards and controlled model retraining remain future work.
