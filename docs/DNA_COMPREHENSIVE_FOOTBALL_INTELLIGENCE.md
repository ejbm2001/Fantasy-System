# D.N.A. Comprehensive Football Intelligence & Decision Explanation

## Purpose

Every start/sit, add/drop, waiver, trade, ranking, and lineup recommendation must explain its rationale, advantages, disadvantages, uncertainty, and alternatives. A recommendation is not complete merely because a player has a higher point projection.

## Required decision context

Before a recommendation can be marked ready for human review, the caller must supply evidence (or an explicit unknown) for:

- `player_usage`: snaps, routes, targets, carries, red-zone work, role trend, depth-chart competition.
- `opponent_defense`: positional production allowed, pressure, run/pass efficiency, coverage, red-zone performance, scheme and matchup.
- `offense_availability`: QB, offensive line, skill-position teammates, practice reports, designations and confirmed inactives.
- `defense_availability`: opponent front seven, linebackers, corners and safeties; injuries, replacements and availability.
- `league_context`: scoring and roster rules, team record, standings, playoff odds/seeding/byes, opponent, schedule and roster needs.
- `waiver_wire`: league-specific available players, add/drop candidates and transaction context.
- `weather` when relevant: stadium/roof, kickoff forecast, sustained wind, gusts, precipitation and temperature.

The weather requirement may be marked not relevant for an indoor/roof-controlled or otherwise weather-insensitive decision, but the reason should be recorded by the caller in its supporting context.

## Explanation contract

Each evidence item must state:

- `category`: one of the categories above (or a documented extension).
- `finding`: concise, decision-relevant observation.
- `impact`: `advantage`, `disadvantage`, or `neutral`.
- `status`: `verified`, `projected`, `assumption`, or `unknown`.
- `source`: required for verified facts.
- `observed_at`: timezone-aware timestamp when available.
- `confidence`: optional value from 0 to 1.
- `relevance`: optional explanation of how the fact affects the decision.

Every report must show advantages, disadvantages/risks, neutral context, explicit unknowns, alternatives, league implications, and evidence counts. Missing required categories or an unreviewed waiver candidate/activity check results in `incomplete_evidence`, not a ready recommendation.

## Waiver intelligence

The waiver review must be league-specific and continuously refreshable through a connected provider integration. Review both current availability and recent adds/drops when the provider exposes them. Evaluate opportunity changes, injuries ahead of a player, role changes, upcoming schedule, short- and long-term roster value, replacement value, and the cost of the suggested drop. Never imply background monitoring or transaction access unless a configured integration has actually refreshed the data. Store provider, retrieval time, league identity, and transaction identifiers where available.

## Recommendation safety and data integrity

1. Never turn an unknown into a favorable assumption.
2. Separate verified facts from projections and assumptions.
3. Reject verified evidence without a named source.
4. Preserve timestamps and source provenance.
5. Do not mix league configurations, rosters, waiver pools, or standings across leagues.
6. Re-evaluate after material injury, inactive, weather, depth-chart, transaction, or game-status changes.
7. Present confidence as calibrated uncertainty, not a guarantee.
8. Keep the user in control of lineup and roster changes unless explicit authorization for automation exists.
9. Keep external betting/prop markets supplemental; they are not primary league or player truth.
10. Log the recommendation, inputs, timestamp, confidence, alternatives, actual outcome, and later correction in the Prediction Ledger.

## Initial implementation boundary

`dna/intelligence.py` is a pure, evidence-first report builder. It does not scrape or fetch NFL news, forecasts, fantasy provider accounts, rosters, standings, or waiver transactions. Those require separately configured and tested data adapters. This module must not be described as live or autonomous until those adapters, refresh scheduling, access controls, and integration tests exist.

## Acceptance criteria

- A report with all required evidence categories and waiver reviews can be marked `ready_for_human_review`.
- Missing any required category or waiver review produces `incomplete_evidence`.
- Explicit unknowns remain visible and are not silently treated as facts.
- Advantages and disadvantages are displayed separately.
- Alternative players and their evidence are retained.
- Verified facts require a source; timestamps must include a timezone; confidence must be in [0, 1].
- League position and roster implications are represented in the report.
- No recommendation claims live freshness without source and retrieval metadata.


## Connected context modules

The optional `Recommendation.context_assessments` collection accepts evidence assessments for injury domino effects, player usage, game script, and divisional patterns. These reports are included in the main decision report. Missing required evidence categories in any supplied assessment block overall human-review readiness. See [the context intelligence specification](INJURY_USAGE_GAME_SCRIPT_DIVISIONAL_INTELLIGENCE.md). Coaching-change intelligence remains available as a separate optional assessment.


## Player-to-Team Cascade Engine

The optional `Recommendation.cascade_assessments` collection models sourced direct and downstream effects across players, position groups, offenses, defenses, special teams and opponents. The engine validates graph structure, preserves unknowns and assumptions, and blocks decision readiness when a supplied assessment has no reachable impact links. It does not calculate fantasy points or win-probability changes. See [the Player-to-Team Cascade Engine specification](PLAYER_TO_TEAM_CASCADE_ENGINE.md).
