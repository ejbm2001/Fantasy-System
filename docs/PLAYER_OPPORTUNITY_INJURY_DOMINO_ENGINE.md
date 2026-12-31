# D.N.A. Player Opportunity and Injury Domino Engine

## Purpose
`dna/opportunity_engine.py` links confirmed-out player injury events to explicitly recorded same-team, same-position depth-chart promotions, then summarizes the replacement's recent historical usage from warehouse facts.

## Evidence requirements
- Initiating injury must be an `injury_status` event with status `out`, `injured_reserve` or `physically_unable_to_perform`.
- Replacement must have a `depth_chart_change` event with a promoted/elevated status.
- The promotion must explicitly reference the unavailable player's ID through `related_entity_id`.
- Both events must share team identity and the same normalized position.
- Both the underlying event time and the system retrieval time must be no later than the requested `as_of` cutoff. If a source-observation timestamp is available, it must also be no later than the cutoff.
- Historical usage is summarized over at most three games. Game event time, source-observation time and system retrieval time must all precede the cutoff. Facts without `observed_at` are excluded.
- Multiple metrics for one player and NFL week must agree on the game event timestamp; inconsistent timestamps fail closed rather than splitting one game into multiple observations.
- Conflicting duplicate values for the same player/game/metric fail closed. Non-finite and negative usage values are rejected.
- Missing metrics remain unknown, never zero.

## Opportunity and risk review
The report identifies a candidate for human review, not a guaranteed beneficiary. It highlights pass protection, route participation, goal-line usage, competition, current availability, opponent matchup, game script, offensive-line health and league-specific waiver alternatives as required follow-up evidence.

Potential teammate and opponent effects are deliberately not fabricated. They must be represented by separately sourced Player-to-Team Cascade links. A promotion may shift workload, but it does not prove the backup will inherit every vacated touch or snap.

## Limitations
This is a deterministic evidence-processing engine. It does not fetch provider data, verify live actives, forecast future workload, rank waiver players, assign fantasy points or calculate matchup win probability. A missing explicit replacement link blocks readiness rather than guessing.
