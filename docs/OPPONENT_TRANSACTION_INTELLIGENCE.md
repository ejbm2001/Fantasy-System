# Opponent Transaction Intelligence

## Purpose
D.N.A. must analyze the entire league's transaction activity, not just the user's waiver wire. The engine tracks each opponent's adds, drops, waiver activity, failed bids and trades; identifies the players opponents release; and connects those events to current league-specific availability before suggesting a response.

## Required evidence
- Provider transaction rows with league identity, transaction ID/type/status, source, event timestamp and retrieval timestamp.
- Team attribution and complete player sides for adds, drops and trades where the provider supplies them.
- Current roster/availability state for every released player before calling that player available.
- League-specific roster, scoring, waiver and acquisition rules before a counter-move is recommended.
- Fresh player role, injury/practice, depth-chart, matchup, schedule and projection evidence before evaluating player value.

## Opponent behavior analysis
For each opponent, maintain a time-ordered history of:
- Adds and drops by position, including add/drop pairings and repeated churn.
- Waiver claims, waiver priority and FAAB bids where the provider supplies them.
- Trades proposed, accepted, declined, vetoed or completed, preserving both sides when available.
- Repeated positional investment, handcuff acquisition, injury replacement, playoff schedule preparation and matchup-specific streaming as hypotheses—not facts.
- Roster vacancies, depth changes and newly exposed players.

The engine must distinguish observable action from inferred motive. Position trends can generate low-confidence questions (for example, whether a team is building RB depth); they cannot be represented as proof of a strategy, player evaluation or injury concern.

## Dropped-player response
A historical drop is never treated as proof that the player remains available. D.N.A. must check the current league-specific player pool or roster state. Then:
1. If confirmed available, evaluate the player against the user's roster, all competing waiver needs, scoring, schedule, role, injury status, opponent context and acquisition cost.
2. If rostered by another team, identify the current owner and monitor only if strategically relevant.
3. If availability is unknown, flag it and do not recommend a claim.
4. If release details or event status are incomplete, fail closed and request/await better evidence.

## Counter-move planning
For every material opponent move, generate a response assessment:
- Threat to the user's matchup or playoff path.
- Whether the opponent created a positional advantage, handcuff, depth upgrade or schedule edge.
- Whether to block, claim, hold, trade, stream, or make no move.
- Best counter-option and alternatives, opportunity cost, risk, confidence and evidence timestamp.
- Whether the opponent's move is temporary (injury/bye/matchup) or supported by a lasting role change.

Never recommend a move solely to mirror an opponent. A counter-move must improve the user's expected lineup strength or win probability after accounting for roster cost and waiver priority/FAAB. No roster transaction may be executed without explicit user authorization.

## Integration and monitoring
- Keep every league's transactions, rosters, player availability, scoring and decision history isolated.
- Poll league-wide activity on the existing daily monitoring cadence and re-check after meaningful provider updates; Tuesday waiver reporting includes opponent transaction intelligence.
- Maintain a last-successful-check timestamp and provider cursor where supported. Do not pretend bounded provider history is complete.
- Alert only on material changes: opponent acquisition of a likely starter/handcuff, meaningful trade, high-value release, positional concentration, or an action that changes the user's best response.
- Each alert includes source, event/retrieval time, evidence status, confidence, before/after roster impact, suggested response and unresolved facts.

## Current implementation boundary
`dna/opponent_transaction_intelligence.py` is a provider-neutral evidence processor. It validates league scope and chronology, summarizes opponent adds/drops/trades, creates low-confidence roster-focus hypotheses, and identifies dropped-player opportunities only when a current league-specific availability record confirms availability. It does not fetch Yahoo/ESPN/Sleeper data, persist polling cursors, generate player projections, calculate win-probability changes or execute roster moves. Provider adapters, durable event history and alert delivery remain separate integration work.


## Flaim snapshot normalization bridge

`dna/flaim_snapshot_adapter.py` converts already-retrieved Flaim transaction and all-team roster snapshots into the typed records consumed by `dna/opponent_transaction_intelligence.py`. The caller must pass the exact same provider-native team IDs in the transaction snapshot, roster snapshot, and user-team selector.

The adapter only marks a dropped player available when the all-team roster response explicitly reports `complete=true` and no missing teams. If the roster snapshot is incomplete, an absent player remains unknown. It also refuses to mark transaction history complete when the provider reports truncation, a warning, invalid timestamps, or non-empty limitation flags.

This is a normalization bridge, not an authenticated network client. Flaim retrieval, refresh scheduling, persistent cursors, and push notifications remain external integration responsibilities. A live report must preserve the provider's window and limitations rather than implying full historical coverage.
