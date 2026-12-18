# Probability Forecast Contract

Status: design contract; not yet implemented or exposed by the API.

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
2. **Start/sit decision win** — whether the recommended eligible player outscores the named eligible alternative under the exact league scoring configuration. This is distinct from matchup win probability.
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

The existing durable prediction ledger currently measures numeric player projection accuracy. Its `confidence` field is not an event probability. The existing pure calibration module supports binary metrics, but there is not yet a durable binary forecast/outcome table or API integration. This contract does not claim those capabilities are implemented.
