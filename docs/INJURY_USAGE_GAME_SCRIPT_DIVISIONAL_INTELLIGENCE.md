# D.N.A. Injury, Usage, Game-Script & Divisional Intelligence

## Scope
This document specifies four connected evidence modules. They are available as pure report builders in `dna/contextual_intelligence.py` and are embedded in the standard recommendation report through `Recommendation.context_assessments` in `dna/intelligence.py`.

## Injury Domino Effect Intelligence
Trace an initiating injury or availability change through:
- Confirmed player status and timing.
- Depth-chart replacement and coaching response.
- Affected player roles, snaps, routes, carries, targets and high-value opportunities.
- Unit-level effects on teammates and opposing matchup.
- Practice/inactive confirmation and timing of the update.

List impacted entities explicitly. Do not assume every backup benefits: role fit, pass protection, blocking, defensive attention, coaching preference and competition can reduce or reverse an apparent opportunity.

## Player Usage Prediction
Separate and assess snap share, route participation, target share, carries, touch share, red-zone and other high-value usage, role trends, coaching intent, competition, availability and health. Distinguish observed usage from projected future usage. A one-game spike is not automatically a stable role change.

## Game Script Prediction
Evaluate team and opponent strength, efficiency, spread and total as market context, pace and play-calling tendencies, personnel/injury context, and plausible lead/trail/neutral scripts. Translate scenarios into role-specific opportunity and downside (for example, rushing volume, pass volume, target distribution, sacks, turnovers and kicker opportunities). Market lines are supplemental inputs, not certainty or primary player truth.

## Divisional Pattern & Regression Intelligence
Review divisional performance and possible sweep/regression context, home/away splits, rivalry familiarity, current roster/injuries, opponent strength and standings/playoff implications. Divisional sweeps can happen. Historical rarity must never be treated as proof that a loss is due; estimate current probability from the present evidence and disclose sample limits.

## Integration and safety
Each assessment uses timestamped, sourced signals with explicit positive, negative, neutral, projected, assumed or unknown status. Required category gaps are carried into the main decision report and block `ready_for_human_review`. This is an evidence-coverage gate, not a fantasy projection or win-probability calculation.

Coaching-change assessments remain a separate optional component and can be combined with these four context assessments. The modules do not independently fetch live injury reports, depth charts, play-by-play, coaching news, market data or league settings. Production use requires authorized, timestamped adapters and integration tests. Never claim live monitoring until those adapters are connected and verified.
