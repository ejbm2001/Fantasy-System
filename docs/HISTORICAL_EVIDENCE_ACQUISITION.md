# D.N.A. Historical Evidence Acquisition and Point-in-Time Audit

## Purpose

The 2016-2026 replay now acquires and audits four additional nflverse evidence families per season: weekly injury reports, timestamped depth charts, player transactions, and game-level snap counts. It also acquires prior-season participation data only. The audit stores SHA-256 hashes, byte counts, row counts, schemas, per-week coverage and the exact forecast cutoff used for eligibility.

## Source policy

| Source | Historical coverage | Allowed use |
|---|---|---|
| Weekly injuries | 2009+ | Use only records with `date_modified <= forecast cutoff`; 2025 onward has no `date_modified`, so fail closed |
| Depth charts | 2001+ | 2016-2024 files are week-labelled but have no publication timestamp, so proxy only; 2025+ files have `dt` snapshots filtered to `dt <= forecast cutoff` |
| Transactions | 1990+ | Date-only events strictly before forecast calendar day; incomplete source, never rebuild roster solely from it |
| Snap counts | 2012+ | Postgame usage; prior-week lagged proxy only, not strict PIT until publication timestamps exist |
| Participation | 2016+ | Prior-season only because data is released after season/postseason; never use target-season participation in same-season forecast |
| NOAA GFS historical forecasts | UCAR archive begins 2015-01-15; 4 forecast cycles/day and 3-hourly lead times through 240h | Reconstruct only from forecast initialization <= cutoff and valid-time lead at kickoff; extraction and stadium interpolation still need implementation |
| NOAA NDFD forecasts | Historical products from 2004; online archive varies by product | Candidate independent point forecast; verify issue/valid timestamps and archive completeness |
| Weather observations | Archive begins 2000 | Postgame explanatory use only; observations during a game are not pregame forecasts |
| Odds snapshots | The Odds API from 2020-06-06 | Use only snapshots and bookmaker `last_update` no later than forecast cutoff; requires paid key |
| Closing market lines | EndzoneAPI since 1999 | Benchmark only unless timestamp proves availability before cutoff |
| FantasyPros ECR | Archived scrape dates since 2019-12-27 | External rank benchmark only, filtered by scrape date; licensing review required |
| SportsDataIO Vault | 10+ years, licensed coverage | Final-stat cross-check only; provider says it does not retain point-in-time revision trails, historical injury status is game-start only, and depth charts are current-state |
| Sportradar Weekly Injuries | Season/week endpoint; contract-dependent | Candidate corroboration only after historical availability and observation timestamps are verified |
| NFL Game Books | Per-game official PDFs | Independent postgame score/stat verification |

## Run

```bash
python scripts/build_historical_evidence.py \
  --input artifacts/dna-2016-2026-input.json \
  --output artifacts/dna-2016-2026-evidence-audit.json
```

The CI workflow runs this after the core inputs are built and retains the audit beside the replay report.

## Accuracy and leakage safeguards

- A missing timestamp means unknown, not healthy/available/active/zero.
- A source record after the forecast cutoff is never included.
- Same-day date-only transactions are excluded because intraday order is unknown.
- Current-week snap counts, game-time weather observations, and closing market lines are not pregame features.
- Market, injury, depth, weather and usage features are promoted into model candidates only after a feature-specific point-in-time test, position-specific walk-forward validation, and subgroup regression review.
- No paid source is silently assumed or queried without credentials. No unlicensed external archive is copied into the repository.

## License and provenance

nflverse states most nflverse-data releases are CC-BY 4.0; FTN data is CC-BY-SA 4.0 and must be attributed accordingly. Verify the license of every non-nflverse source independently before persistent storage or redistribution. Each downloaded source is hashed in the machine-readable audit.
