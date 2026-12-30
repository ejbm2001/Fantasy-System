# Source and Analyst Reliability Scorecards — Phase 3

## Implemented
- Immutable outcome evaluations linked to probability-bearing source claims.
- Source, publisher, author, category, outcome-definition version, target/resolution times, and forecast horizon are retained.
- Scorecards segment by source or analyst, category, and horizon.
- Metrics: accuracy, Brier score, log loss, fixed 10-bin expected calibration error, and paired Brier improvement over a supplied baseline.
- Default minimum sample is 20; smaller samples are explicitly marked insufficient.
- Duplicate outcome writes are idempotent only when outcome details match; conflicting re-scoring is rejected.

## Safeguards
- Horizon buckets: 0–1d, 2–7d, 8–30d, and 31d+.
- Baseline comparisons use only forecasts for which both source and baseline probabilities exist.
- No baseline is fabricated. Scores measure performance, not honesty or universal expertise.
- Outcome definitions are versioned. Evaluations are append-only.
- No crawler or source polling is enabled; scorecards remain empty until approved-source forecasts are locked and outcomes verified.

## Remaining work
Calibration confidence intervals, per-bin sample thresholds, multiple-testing controls, disputed-outcome adjudication, and a scorecard API/UI remain future work.
