# D.N.A. matchup decision and evidence feature layers

## Existing integrated matchup forecast path

The repository already has an authenticated matchup-forecast path:

1. `app.services.dna_orchestrator.orchestrate_matchup_win_forecast` verifies tenant, exact Yahoo league/team scope, current authenticated roster snapshots, both sides' roster completeness, slot eligibility, scoring configuration and pre-lock timing.
2. `app.services.joint_scenario_generator.generate_joint_matchup_scenarios` builds complete weighted outcomes for both lineups. When empirical joint player samples are supplied, it samples complete rows and preserves their represented cross-player dependence. Its fallback samples player outcomes conditionally independently within explicit environment regimes.
3. `app.services.matchup_scenarios.analyze_matchup_scenarios` scores the complete lineups and separates win, tie and loss probabilities.
4. The orchestrator persists the event probability in the append-only forecast ledger before lineup lock. It never writes to a fantasy roster.

The matchup analyzer now normalizes scenario weights within the accepted tolerance and reports a weighted effective scenario sample size plus 95% Wilson-style Monte Carlo sampling intervals for win/tie/loss probabilities. Those intervals quantify sampling error only. They do not account for source error, model misspecification, opponent behavior or uncertainty in the supplied scenario distributions.

This path remains explicitly uncalibrated until enough representative pre-kickoff matchup forecasts have verified final outcomes and pass time-separated Brier/log-loss and reliability analysis.

## Experimental candidate-lineup simulator

`dna.matchup_simulator.simulate_matchup_decisions` is a separate research utility that evaluates multiple already-legal candidate lineups against a weighted distribution of opponent lineups. It uses normal marginal approximations and one-factor game correlations; it is not wired into the authenticated Yahoo path and must not replace the empirical joint-scenario path without comparative backtesting. It estimates win, tie and loss probabilities, expected points, expected margin, margin volatility and a Wilson 95% interval for each candidate. It separately identifies the expected-points-optimal lineup and reports the win-probability lift from choosing a different lineup.

The simulator requires:
- an explicit `evidence_status="verified"`;
- timezone-aware decision timestamp and SHA-256 scoring-configuration identity;
- verified availability and verified forecast distributions for every player;
- legal own and opponent lineup candidates using the same scored slots;
- a weighted opponent lineup distribution (uniform weights only when no weights are supplied);
- a reproducible random seed and bounded simulation count.

The simulation draws each player's marginal outcome from a normal distribution. Players assigned to the same `correlation_group` share a standard-normal game factor, with `correlation_loading` specifying the common-factor share of variance. Residual variance is sampled independently. Optional floors and ceilings clamp outcomes. This is an explicitly experimental approximation, not a learned distribution or a production-calibrated dependence model.

**Important:** candidate lineup legality is an upstream responsibility. This engine does not infer league roster rules, validate Yahoo roster ownership, discover opponent lineups, or authorize transactions. It rejects shared player identities between the two sides. The opponent lineup weights must be grounded in verified roster and decision evidence; arbitrary weights produce arbitrary win probabilities.

The output sets `is_production_validated=false`. The Monte Carlo confidence interval reflects simulation sampling error only; it does not include model, data, opponent-behavior or distribution uncertainty.

## Point-in-time evidence feature materializer

`dna.evidence_features.materialize_point_in_time_features` is a separate evidence gate. It requires source-observed/published time, retrieval time, source hash, authorized trust tier and confirmed license status. Both observation and retrieval must be no later than the forecast cutoff. It does not infer observation time from retrieval time.

Proxy/unknown timestamp evidence is excluded by default. If explicitly requested for a separate research/ablation track, it remains labelled `proxy` and the returned `model_consumption_allowed` flag remains false. Conflicting values from different sources are preserved rather than silently overwritten.

This layer validates evidence eligibility; it does not establish factual correctness or predictive value. It is not yet a replacement for the audited historical-source extractor, and its output is not automatically injected into the current position-specialist model. A feature must first be materialized from source rows with verified player identity and timestamp semantics, then pass leakage tests and position-specific walk-forward ablation before any model can consume it.

## Promotion gates

Neither module is production-ready based on unit tests. Before promotion:
1. Connect the simulator to the legal lineup optimizer and exact league scoring/roster configuration.
2. Generate candidate lineups from verified player-level predictive distributions, including covariance estimated from point-in-time data.
3. Reconstruct historical fantasy matchup pairs, actual opponent roster decisions and league playoff rules without leakage.
4. Compare win-probability calibration, Brier/log loss, expected decision regret and realized win rate against expected-points optimization and simple baselines.
5. Validate probability calibration and decision lift prospectively with immutable pre-kickoff prediction locks.
6. Run feature ablations on strictly point-in-time materialized features; do not promote proxies into the verified path.
7. Keep champion/challenger rollback and user override controls.

## Current implementation status

- Implemented: authenticated, league-scoped joint-scenario matchup forecast path with immutable pre-lock probability persistence.
- Implemented: normalized scenario weights, effective sample size and sampling-only confidence intervals.
- Experimental: normal-marginal Monte Carlo evaluation for supplied candidate lineups and opponent lineup mixtures.
- Implemented: strict source provenance/time/license/trust materialization gate.
- Unit tests authored and CI-verified: deterministic simulation, high-variance decision case, shared-game factor path, invalid evidence, duplicate player identity, scenario-weight normalization and point-in-time exclusion cases.
- Not yet proven: production integration, learned player outcome distributions, calibrated correlations, historical matchup replay, Yahoo live end-to-end flow or prospective performance.


## Latest verification

The commit containing these changes passed the GitHub Actions Python quality workflow on Python 3.11 and 3.12, including the full test suite, migrations, live API health/OpenAPI smoke checks, Ruff lint/format checks, dependency audit, PostgreSQL immutability tests and backup/restore verification.

- Push quality: https://github.com/ejbm2001/Fantasy-System/actions/runs/52979302650
- Pull-request quality: https://github.com/ejbm2001/Fantasy-System/actions/runs/52979310342
- Test suite result: 1,646 passed, 9 skipped (database-specific tests run in the dedicated PostgreSQL job), 44 subtests passed.
