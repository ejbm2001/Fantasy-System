# D.N.A. 2016-2026 Historical Walk-Forward Backtest

## Scope

This workflow evaluates ten completed NFL regular seasons (2016-2025) plus every fully completed 2026 regular-season week available when the workflow acquires its source snapshot. 2015 is prior-only data used to initialize the 2016 preseason prior. The current 2026 season is explicitly partial, never treated as a completed season.

The same Return of the Masters scoring profile is applied to QB, RB, WR, TE, K, DEF/ST and pooled RB/WR/TE FLEX. Each season is replayed independently; preseason priors use only the immediately preceding season, and in-season model updates use only earlier finalized weeks before the next weekly forecast cutoff.

## Run

```bash
python scripts/build_ten_year_backtest_input.py --output artifacts/dna-2016-2026-input.json
python scripts/run_ten_year_backtest.py --input artifacts/dna-2016-2026-input.json --output artifacts/dna-2016-2026-report.json
```

GitHub Actions runs the acquisition, annual replay, regression guards and immutable artifact upload. The report preserves annual scorecards, pooled position scorecards, model comparisons, year-to-year consistency and source hashes.

## Position accuracy improvement loop

The replay compares preseason-only, rolling mean, adaptive shrinkage, position calibration, position specialist, walk-forward position champion and meta-ensemble. Point accuracy, top-12 ranking, interval calibration and annual consistency remain separate metrics. No challenger is promoted merely because it wins a pooled average. Regressions by position or season remain visible.

## Franchise identity and position coverage

Historical franchise IDs are normalized before joining schedule and team-defense results. Raiders stats `LV` map to schedule ID `OAK` through 2019. Chargers stats use `LAC` mapped to schedule ID `SD` in 2016, then historical `SD` stats map to schedule ID `LAC` from 2017-2019; modern `LAC` is retained from 2020 onward. These mappings are covered by regression tests and applied to both prior-season defense baselines and weekly defensive outcomes. Weekly D/ST coverage is reported explicitly; missing team outcomes are never imputed as zero.

## Uncertainty calibration

Position-champion and meta-ensemble prediction intervals use a finite-sample split-conformal absolute-error radius when the minimum prior finalized sample count is met. The meta-ensemble radius is learned only from its own earlier locked predictions whose actual outcomes were final by the next forecast cutoff. Until the sample gate is met, the model interval is retained and explicitly labeled as an uncalibrated fallback. Interval coverage and width are scored separately from point MAE/RMSE and ranking quality.

## Data integrity limits

- nflverse weekly roster snapshots do not publish exact capture timestamps. Candidate eligibility is a labeled proxy, not an exact historical waiver/player pool.
- nflverse result rows lack verified publication/finality timestamps. Kickoff plus six hours is an explicit estimated finality rule.
- Timestamp-complete historical injuries, inactive reports, weather, betting lines, depth charts, transaction/waiver availability and opponent roster snapshots are not reconstructed and must not be represented as model inputs.
- The replay measures player projections and rankings. It does not establish historical matchup win probability, roster-constrained lineup regret, waiver success, trade value or championship probability.
- 2026 includes only complete weeks in the acquired data. Future/incomplete weeks are excluded.
- Public source availability, source hashes, schema, coverage and row counts are recorded in the machine-readable input manifest.

A successful workflow proves reproducible execution on the captured inputs. It does not prove predictive superiority over every fantasy platform. Retain 2026 remaining weeks and future seasons as prospective holdouts; do not tune on them and then relabel them untouched.
