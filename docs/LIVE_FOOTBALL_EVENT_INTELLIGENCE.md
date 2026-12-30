# D.N.A. Live Football Event Intelligence

## Scope delivered
`dna/event_intelligence.py` implements a provider-neutral, deterministic event intake and routing layer. It accepts normalized football events and emits auditable refresh requests for dependent intelligence modules.

Supported event types:
- Injury and inactive status
- Transactions and depth-chart changes
- Player usage changes
- Coaching changes
- Weather and market movement
- Team performance changes

## Event contract
Each event includes a stable event ID, event type, subject and team identity, headline, evidence status, severity, source and source event ID, observation and receipt timestamps, optional effective time, affected entities, provider-normalized payload and optional confidence.

All timestamps must be timezone-aware. The event's source observation time—not the time D.N.A. received it—drives freshness. Provider retries with the same normalized content are idempotently deduplicated. Reusing an event ID with changed content is surfaced as a conflict; the intake layer never silently overwrites it.

## Refresh routing
- Injury/inactive -> injury domino, player usage, player-to-team cascade and lineup safety.
- Transaction -> depth chart, usage, cascade and waiver intelligence.
- Depth chart -> usage, injury domino, cascade and lineup safety.
- Usage -> usage, game script, cascade and prediction ledger.
- Coaching change -> coaching change, usage, game script and cascade.
- Weather -> weather, game script, kicker gate and cascade.
- Market -> market movement, game script and prediction ledger.
- Team performance -> game script, divisional pattern, opponent weakness and prediction ledger.

Routes request a downstream reassessment; they do not claim that a projection or lineup decision changed. High/critical severity and non-verified events require human confirmation.

## Decision safety
When events are supplied to `Recommendation.football_events`, `event_intake_as_of` is mandatory. Event conflicts, stale observations or future-dated observations add a decision-readiness blocker. Unknown/projected/assumed reports are never promoted to verified facts. Event intake does not calculate player points or win probability.

## Not yet live-connected
This commit does not create external provider adapters, polling, webhooks, persistent queues, retry/dead-letter infrastructure, alert delivery or credentials. No NFL news, injury, transaction, depth-chart, tracking, weather or market feed is being fetched. Those require selected licensed/authorized sources, provider terms, credentials, identity mapping, deployment secrets and operational infrastructure. The present layer is the normalized contract and safety-aware routing foundation for those integrations.
