# Probability Forecast Contract

Status: partially implemented and CI-verified on draft PR #9. Durable binary forecast/outcome tables, a tenant-scoped calibration report endpoint, and automatic start/sit event-probability capture are implemented. Matchup-win capture and authoritative final-outcome ingestion remain outstanding.

## Purpose

D.N.A. must measure event probabilities independently from point projections and general confidence. A confidence score is not an event probability and must never be converted into one.

## Forecast record

Each probability forecast is append-only and tenant-scoped. Required fields:

- forecast ID and idempotency key
- owner ID; optional league ID where the event is league-specific
- event type and a stable event definition/version
- subject type and stable subject ID (for example, a fantasy matchup, team, or player)
- human-readable event description with explicit success condition
- probability as a finite number in [0, 1]
- forecast issue timestamp, decision lock timestamp, and event cutoff timestamp (all timezone-aware)
- model version and evidence snapshot/digest
- optional season, week, and season type for football reporting

A forecast is valid only when issued before its lock and event cutoff. Caller-supplied metadata must not override source-authoritative event timing.

## Outcome contract

Outcomes are stored separately from forecasts and are immutable. Each outcome includes:

- forecast ID
- status: verified, unknown, or disputed
- for verified binary events, exactly one boolean result
- source/provider and stable source record ID
- source retrieval timestamp and scoring timestamp
- finality policy/version

Unknown or disputed outcomes are not scored. A verified outcome must be observed after the forecast issue time and after the event cutoff. A later source correction must be represented through an explicit correction/reconciliation workflow; it must not silently overwrite an immutable outcome.

## Event definitions

Initial event types should be narrow and objectively resolvable:

1. **Fantasy matchup win** — whether the user's team finishes with more league-scored points than the opponent after the provider's matchup is final. A tie must be represented as a separate outcome state or excluded from binary scoring under a documented policy; it must not be arbitrarily counted as a win or loss.
2. **Start/sit decision win** — whether the recommended eligible player outscores the named eligible alternative under the exact league scoring configuration. The current implementation captures this event from the existing uncalibrated projection-uncertainty scenarios. A tie means the strict “outscores” event did not occur; it is not described as a player loss. This is distinct from matchup win probability.
3. **Player threshold event** — whether a player reaches a named fantasy-point or statistical threshold under a specified scoring format and week.
4. **Playoff/qualification event** — whether a team qualifies under the league's actual tiebreaker and playoff configuration.

Every event type must specify its outcome source, tie/void handling, cutoff, and finality requirements before production capture is enabled.

## Calibration and safety

- Binary probabilities are evaluated with Brier score, log loss, and descriptive reliability bins.
- Reports must include sample counts, unresolved/disputed counts, model version, time window, and source provenance.
- Results must be segmented by event type; unrelated event classes must not be pooled.
- Calibration reports are diagnostic only until sample-size policy, temporal holdout validation, and source-finality controls are independently established.
- No automatic model-weight, projection, confidence, or recommendation changes may be driven by these metrics yet.
- Confidence, provider agreement, projected points, and market odds are not substitutes for the model's explicit event probability.
- Tenant isolation applies to forecast reads, outcome writes, and all reports.

## Acceptance tests required before enabling capture

- Reject NaN, infinity, probabilities outside [0, 1], naive timestamps, and forecasts issued at/after lock or cutoff.
- Reject a forecast whose owner or league scope is not authorized.
- Verify immutable forecast and outcome rows at the database layer.
- Verify tenant isolation for reads and reports.
- Reject duplicate outcomes and conflicting source replays.
- Exclude unknown/disputed/tied/void events according to the event-specific policy.
- Verify source identity, retrieval time, and finality provenance.
- Verify that point-projection confidence is never exposed as event probability.

## Current implementation boundary

The repository now has durable `probability_forecasts` and `probability_outcomes` tables created by migration `0011_probability_forecasts`. Forecast rows and outcome rows are immutable in SQLite and PostgreSQL. The authenticated report endpoint is `GET /v1/accuracy/probability-calibration?event_type=...`; event type is required so unrelated event classes are never pooled. Reports include Brier score, log loss, reliability bins, unresolved forecasts, source provenance and model-version breakdowns.

Start/sit decision capture automatically records a separate `start_sit_win` forecast when scenario analysis is available. This is an uncalibrated probability derived from the current bounded two-point projection uncertainty scenarios; it is not a matchup win probability. Probability outcomes can be recorded only through the owner-scoped service with source identity, retrieval time and finality-policy metadata. That service is not yet connected to an authoritative final-results/stat-correction workflow, so live outcomes remain unresolved. The existing confidence field is never treated as probability. Matchup-win forecast generation still requires lineup-level team scenarios and is not implemented.
