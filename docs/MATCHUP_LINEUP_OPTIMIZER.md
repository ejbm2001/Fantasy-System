# D.N.A. scenario-based lineup optimizer

## Purpose

`app.services.matchup_lineup_optimizer.optimize_matchup_lineup` selects a legal lineup by maximizing scenario-weighted head-to-head win probability, not expected fantasy points. It is separate from the legal expected-points assignment optimizer.

## Required inputs

- Exact league ID, user team ID, opponent team ID, season, week, and SHA-256 scoring-configuration hash. User and opponent team identities must differ.
- Verified league-truth flag and timezone-aware issue/lineup-lock timestamps.
- Exact active roster-slot counts.
- Every roster candidate with canonical player ID, verified eligible positions, and verified availability.
- The complete opponent starting lineup with verified eligible positions for every opponent starter.
- Fresh joint player-outcome scenarios containing every user-roster candidate and every opponent starter, with finite points (including negative fantasy scores) and probabilities summing to one. The scenario set requires a model version, SHA-256 source-snapshot hash, source record IDs and a generation timestamp no more than 15 minutes before the decision cutoff.
- Explicit locked slot-to-player assignments.

Out, bye, inactive, injured-reserve and other unavailable candidates cannot start. Already-played players cannot enter a new slot; they may remain only in an already locked assignment. Questionable and doubtful players may be considered only when availability is verified; their risk must be represented in the supplied outcome scenarios. Locked players are preserved.

## Search and objective

The current supported slots are QB/RB/WR/TE/K/DEF, RB/WR/TE FLEX and QB/RB/WR/TE SUPERFLEX. IDP slot types are not yet supported by this component. The optimizer enumerates distinct starter sets, then finds a legal one-to-one slot assignment for each set. Slot assignment does not change player points; eligibility only determines whether the set can legally fill every configured slot. Each feasible lineup is evaluated against the opponent in every supplied joint scenario.

Primary objective: maximize probability of a strict win. Ties are separate and do not count as wins. Ties in win probability are resolved by expected point margin, then expected user points. The response also reports the expected-points-optimal alternative so decision value can be compared directly.

The search is exhaustive up to configurable candidate-set and total scenario-evaluation budgets. If either limit is exceeded, it fails closed and returns no possibly suboptimal answer. It never silently truncates the search.

## Evidence and calibration limits

This component does not fetch league data, authenticate player status, build player distributions, or calibrate win odds. The scenario hash, model version and source record IDs are caller-supplied audit metadata here; they do not authenticate the payload or replace registered source-claim verification. It consumes supplied scenarios and labels the result uncalibrated. Joint scenarios must preserve shared game-script and player correlations upstream; the quality of the optimizer cannot exceed the quality of those distributions.

The output is a research/decision-engine component, not yet a production recommendation route. No Yahoo lineup or roster write is performed.

## Acceptance coverage

Tests cover:
- A case where win-probability-optimal and expected-points-optimal choices differ.
- Locked-player preservation and slot eligibility.
- Verified league truth and player availability.
- Out/bye exclusion and unique-player assignment.
- Complete joint scenario identity coverage and normalized probabilities.
- FLEX/SUPERFLEX eligibility and fail-closed candidate-set and scenario-evaluation limits.
- Negative fantasy scores, fractional-scoring tie tolerance, already-played player locks, and scenario provenance freshness.

## Promotion criteria

Before enabling live recommendations, connect the optimizer only after authenticated League Truth, governed source evidence and a validated joint outcome generator are enforced in the central orchestrator. Evaluate chronological matchup Brier score, log loss, reliability, expected calibration error, decision regret and paired win-rate lift against rolling-score, expected-points and market/consensus baselines. Use full regular-season and playoff paths with untouched future weeks. A successful unit test or player-projection backtest is not proof of calibrated matchup odds.
