# NFL Player-Game Statistics Ingestion

## Implementation
`dna/football_ingestion.py` defines a provider-neutral adapter contract, normalized immutable player-game records, a validation/ingestion runner, and a host-driven interval scheduler.

Supported player usage and production metrics include offensive snaps, snap share, routes, route participation, targets, receptions, carries, rushing/receiving/air yards, red-zone touches/targets, goal-line carries, passing production, touchdowns and fumbles lost.

## Provider adapter contract
An authorized provider adapter implements:
- A stable `provider_id`.
- `fetch_player_game_stats(as_of=...)`, returning `PlayerGameStats` records.
- Stable provider event IDs and source URLs.
- Actual event and retrieval timestamps with time zones.
- Canonical player/team/opponent/game IDs and season/week.
- Normalized metric names and units.

This is an integration contract, not a connected data vendor. No provider API is called by this package. Provider credentials, terms, rate limits, identity crosswalks and source quality must be handled by each adapter and deployment.

## Ingestion guarantees
- Adapter identity must match every record's provider identity.
- Unknown metrics, negative values, duplicate metrics, invalid percentages, invalid weeks, naive timestamps and future retrieval times are rejected.
- A retry with the same provider/source-event ID and identical payload is idempotent.
- Changed content under the same provider/source-event ID is rejected as a conflict. A corrected source event must use a new event ID and retain explicit correction linkage in the adapter's source payload.
- Player-game facts remain league-neutral. Fantasy-point scoring must be calculated and stored separately with the exact league and scoring configuration.

## Scheduling
`IntervalScheduler` is a host-driven scheduler. A worker process must call `run_due(now=...)`. Failed jobs are retried on the next call; successful jobs respect their configured interval. It does not spawn a background process, persist schedules, or guarantee continuous polling. Production scheduling needs a supervised worker, durable job state, backoff, jitter, alerting and operational monitoring.

## Related event ingestion\nInjury, practice, transaction, depth-chart and coaching events use the companion [NFL Football Event Ingestion](NFL_FOOTBALL_EVENT_INGESTION.md) pipeline.\n\n## First production adapter
Select a licensed/authorized NFL statistics source and implement its adapter against this contract. Do not claim live player usage or automatic updates until credentials, mapping, rate limits, ingestion, and source reconciliation have been tested against real provider responses.
