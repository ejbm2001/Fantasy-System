# D.N.A. Injury Domino Integration

## Purpose
`dna/injury_cascade.py` composes the Player Opportunity and Injury Domino Engine with the Player-to-Team Cascade Engine. It joins an explicitly promoted replacement to a supplied cascade graph rooted at the same canonical ID as the confirmed-out player.

## Acceptance rules
- The root must be a player with a confirmed-out status (`out`, `injured_reserve`, or `physically_unable_to_perform`) retrieved by the requested `as_of` timestamp.
- The opportunity engine must identify an explicitly linked same-team, same-position promotion.
- The cascade root must match the unavailable player's canonical ID.
- The promoted replacement must be reachable in the supplied cascade graph.
- Every downstream edge retains its original verified/projected/assumption/unknown label, source, timestamp, confidence and caveat.
- A candidate without a matching cascade, an unmatched root, or an unresolved injury blocks readiness.

## Output
The report returns joined chains with the replacement candidate, downstream entities, explicit unknowns, assumptions and projections, plus unmatched roots and candidates lacking cascade coverage.

## Non-goals and safeguards
This is a composition and evidence-linking layer, not a predictive model. It does not infer causal links, estimate future workload, award fantasy points, rank waiver players or calculate matchup win probability. It never treats graph reachability as proof of causation. Human review remains mandatory.
