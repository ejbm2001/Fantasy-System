# D.N.A. Open-Pool-First Lineup Optimization

## Required decision order

1. Retrieve the complete, current, provider-verified league roster and free-agent pool.
2. Verify exact owner/league scope, league scoring hash, lineup settings, and every starting assignment.
3. Validate player identity, availability, game status, source provenance, and evidence freshness.
4. Exclude players marked out, inactive, on bye, already played, IR, or otherwise unavailable.
5. Rank the top two available candidates at each position using current-week expected points under the league's scoring configuration.
6. Preserve conditional role scenarios (for example, a receiver's role when a teammate is inactive versus when that teammate returns). The engine accepts upstream scenario probabilities; it never invents them.
7. Compare each candidate against every rostered player who can fill the same eligible lineup slot, including starters, bench players, and FLEX eligibility.
8. Calculate the advantage over the weakest eligible current starter. Only a real starting-lineup upgrade can produce an add-and-start recommendation.
9. Identify a possible drop candidate only after a starting upgrade is established, accounting for bench value and roster priority.
10. Return a review-only recommendation with evidence, uncertainty, comparisons, and a reason to hold when no candidate improves the lineup.

## Safety rules

- An incomplete roster, free-agent pool, or starting-lineup snapshot blocks an exhaustive ranking.
- Missing or stale roster/pool/settings snapshots block the evaluation.
- Unknown game status or stale/missing player evidence withholds recommendations.
- Current roster players are not presumed superior to available players.
- Available-player rankings are calculated before any roster comparison.
- Role-dependent players are not treated as having a fixed projection when verified scenario inputs exist.
- The system compares candidates against the full roster, not just the current starters.
- A player who only improves the bench is not automatically recommended as a starter.
- A waiver add, drop, or lineup change is never executed automatically.
- The result is not a calibrated win probability; team win probability must be computed by the separate matchup scenario engine.

## Integration contract

The provider adapter must supply the authenticated owner, exact provider/league/team scope, season/week, complete roster, complete free-agent pool, verified lineup slots, scoring-configuration hash, and fresh evidence records. The output's `best_two_available_by_position` is the candidate board; `comparisons_to_current_roster` shows every eligible roster comparison; `comparisons_to_current_starters` shows the direct starting-slot test; and `recommendations` contains only positive expected lineup upgrades for human review.
