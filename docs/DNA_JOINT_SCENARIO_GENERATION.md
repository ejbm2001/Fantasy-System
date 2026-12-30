# D.N.A. Joint Full-Lineup Scenario Generation

The joint scenario generator creates complete point outcomes for every player in both starting lineups, under a shared set of game-environment regimes.

## Inputs

- Exact league ID, scoring configuration hash, scoring format, and active roster-slot counts.
- Both complete starting lineups, with provider-verified slot eligibility.
- Pregame issue time, lineup lock, and event cutoff.
- One or more game-environment regimes with probabilities summing to one.
- For every regime, a non-empty distribution of player point outcomes for every player in both lineups.
- Source, source-record ID, model version, retrieval timestamp, and confidence for each environment regime.

The generator rejects missing/extra player distributions, incomplete lineup coverage, stale/future environment data, invalid probabilities, invalid point values, and inconsistent lock/cutoff times.

## Generation method

A deterministic seeded random generator samples each player's conditional outcome distribution within each shared environment regime. The regime probability is divided across the samples generated for that regime. The output is a complete weighted `MatchupScenarioInput` plus per-scenario provenance suitable for the D.N.A. matchup orchestrator and immutable forecast ledger.

## Explicit statistical limitation

Within a regime, player residual outcomes are conditionally independent. Shared environment regimes introduce common game-script/pace/weather conditions, but this version does not estimate a learned cross-player covariance matrix or model every teammate/opponent dependence. It is a transparent Monte Carlo baseline, not a validated predictive distribution. Generated frequencies must remain labeled uncalibrated until chronological, representative holdout evaluation demonstrates otherwise.

## Safety boundary

The generator does not establish League Truth, provider identity, player availability, roster membership, scoring configuration, or eligibility. The central orchestrator must independently validate those facts against authenticated provider snapshots before a matchup forecast is persisted. The generated result is review-only and never changes a fantasy roster.
