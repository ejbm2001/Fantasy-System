# Strategic Blocking & Game-Theory Roster Management

## Purpose
D.N.A. must evaluate unconventional opponent-aware roster moves, including acquiring a player to deny a meaningful upgrade to a likely competitor. Consider positional scarcity, opponent need, schedule, playoffs, waiver priority, FAAB, roster space and league rules.

## Required evidence
- Exact league/scoring configuration, user's roster capacity and legal acquisition/drop rules.
- Current league-scoped candidate availability; unknown or stale availability blocks a claim recommendation.
- Opponent rosters, positional depth, starters, injuries, bye weeks and playoff schedule.
- Evidence supporting opponent need and probability the opponent would acquire/use the candidate.
- Candidate's own roster value, role, upside, downside and horizon.
- Roster-slot, drop, waiver/FAAB and alternative-opportunity costs.

## Strategy space
Evaluate ordinary adds, proactive handcuffs, positional depth, injury insurance, schedule/streaming preparation, playoff matchup denial, blocking a likely opponent acquisition, preserving scarce positions, trade/counter-trade options, and deliberate no-move decisions. Explore unconventional options but label hypotheses; never present opponent intent as fact.

## Decision rule
Compare direct user roster value and expected opponent harm avoided (weighted by evidence-based acquisition probability) against roster-slot, drop, waiver/FAAB and foregone-alternative costs. A blocking-only claim requires confirmed availability, verified league rules and roster capacity, verified opponent need, a high likelihood of opponent acquisition, and positive net strategic value. Speculative opponent intent triggers monitoring, not an aggressive claim. Explicitly compare claim-for-own-value, claim-to-block, alternative target, hold and no-move paths.

## Safety
Keep leagues isolated. Never invent opponent intent, availability, projections, waiver rules or roster space. Distinguish verified facts, estimates and hypotheses. Explain benefits, downside, confidence, assumptions, alternatives, drop candidate and acquisition cost. No transaction without explicit user authorization.

## Implementation boundary
The strategic decision engine is implemented in `dna/strategic_roster_decision.py`. It compares direct roster value plus probability-weighted opponent denial value against roster-slot, waiver and alternative costs. Blocking-only moves require verified opponent need, high acquisition likelihood, confirmed player availability, verified roster capacity and verified league rules. It consumes caller-supplied evidence; it does not fetch provider data, generate player projections, calculate calibrated win-probability changes or execute moves. Flaim snapshot normalization is implemented separately in `dna/flaim_snapshot_adapter.py`; scheduled provider polling, durable cursors and validated value calibration remain dependencies.


## Always-on matchup planning horizon

Every recommendation and roster transaction review must explain why and evaluate both the current matchup and upcoming matchups. The planning horizon should include the next scheduled matchup, the remaining regular-season schedule, and playoff matchups when applicable. Assess roster value over the full horizon rather than optimizing only for the immediate week. Explicitly compare act now, wait, preserve flexibility, block a rival, and do nothing. Revisit plans when injuries, depth-chart changes, coaching decisions, transactions, weather, market context, opponent rosters, standings, or schedule conditions materially change. Every plan needs a source/as-of timestamp, evidence status, confidence, risks, and a clear explanation. Incomplete or stale evidence must be disclosed and cannot be presented as a verified plan.
