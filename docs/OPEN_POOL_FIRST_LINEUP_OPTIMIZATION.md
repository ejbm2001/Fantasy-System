# D.N.A. Open-Pool-First Lineup Optimization

## Required decision order

1. Retrieve a complete, current, provider-verified league roster and free-agent pool.
2. Validate league settings, eligible lineup slots, player identity, availability, game state, and evidence freshness.
3. Exclude players marked out, inactive, on bye, already played, or otherwise unavailable.
4. Rank the top two available candidates at each roster position using current-week expected points.
5. Preserve conditional role scenarios (for example, a receiver's role when a teammate is inactive versus when that teammate returns). The engine accepts upstream scenario probabilities; it never invents them.
6. Compare each candidate against every current starter whose lineup slot the candidate is eligible to fill, including FLEX.
7. Calculate the expected point advantage and identify a potential drop candidate only when a genuine lineup upgrade exists.
8. Return a review-only recommendation with evidence, uncertainty, and the reason to hold when no candidate improves the lineup.

## Safety rules

- An incomplete roster or free-agent pool blocks a claim that the ranking is exhaustive.
- Unknown game status or stale/missing evidence withholds recommendations.
- Current roster players are not presumed superior to available players.
- Available-player rankings are calculated before any roster comparison.
- Role-dependent players are not treated as having a fixed projection when verified scenario inputs exist.
- A waiver add, drop, or lineup change is never executed automatically.
- The result is not a calibrated win probability; team win probability must be computed by the separate matchup scenario engine.

## Integration contract

The API/provider adapter must supply exact owner, league, season, week, complete roster, complete available pool, verified lineup slots, and fresh evidence records. The output's `best_two_available_by_position` is the candidate board; `comparisons_to_current_starters` exposes the head-to-head roster comparisons; `recommendations` contains only positive expected lineup upgrades for human review.
