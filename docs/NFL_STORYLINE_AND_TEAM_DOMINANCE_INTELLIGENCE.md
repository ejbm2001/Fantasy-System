# NFL Storyline and Team Dominance Intelligence

## Product requirement

D.N.A. must build a pre-draft and preseason evidence timeline for all 32 NFL teams, then identify which teams have the strongest evidence of improved team quality, role stability, and fantasy opportunity before draft day. Narratives are hypotheses to verify, not proof that media attention predicts results.

## Storylines to monitor

Track attributable, timestamped developments from offseason through preseason:

1. Quarterback: health, development, contract status, competition, new scheme fit, and backup readiness.
2. Coaching and scheme: head coach/coordinator changes, play-calling history, scheme fit, pace, pass/run tendencies, and demonstrated practice/preseason usage.
3. Offensive line: additions/departures, continuity, injuries, position battles, protection and run-blocking evidence.
4. Skill positions: target/carry competition, role changes, depth-chart movement, rookie integration, and red-zone usage.
5. Defense: front-seven and secondary changes, coordinator/scheme, pressure/coverage capability, and game-script implications.
6. Roster construction/depth: free-agent signings, trades, draft capital, cuts, replacements, and backup quality.
7. Health and availability: injuries, recovery timelines, practice participation, and verified return-to-play updates.
8. Schedule/environment: opponent strength, travel, rest, weather exposure, division path, and bye timing.
9. Team continuity: returning starters, coaching continuity, front-office actions, and organizational stability.
10. Market expectations: win totals, spreads, implied team totals, and movement as a benchmark—not as truth.

## Source accountability

Reuse the source identity and claim ledger in HYPE_VERSUS_REALITY_AND_SOURCE_TRACKING.md. Preserve publisher, named author where attributable, URL, original publication time, capture time, claim type, evidence category, source track record, and corrections. Keep original reports immutable; append corrections. Separate verified facts, attributed reports, projections, opinions, and rumors. Deduplicate repeated coverage without losing provenance.

## Team dominance assessment

- Build evidence-backed profiles for all 32 teams.
- Score categories separately and show supporting and contradicting evidence.
- Weight source reliability by claim category and enforce minimum sample sizes.
- Include objective indicators: quarterback, coaching/scheme, trenches, defense, health, depth, continuity, schedule, and market-implied expectations.
- Keep media hype separate from objective team evidence. Show a hype gap only when both inputs are measured defensibly.
- Output a transparent evidence index and confidence level, never a win probability or guaranteed ranking.
- Separate real-football team strength from fantasy opportunity concentration.

## Fantasy draft translation

Translate team assessments into player-level implications:
- team scoring environment, touchdowns, pass/run volume, and game scripts;
- target/carry distribution, role security, and red-zone opportunity;
- offensive-line and quarterback effects on skill players;
- defense-driven positive/negative scripts;
- schedule and bye-week context;
- depth-chart competition, injury contingencies, and replacement value.

Do not automatically draft more players from a strong team. Evaluate individual opportunity, ADP/cost, positional replacement value, correlation/stacking, schedule, roster construction, and downside.

## Timeline and prediction locks

1. Post-free-agency baseline.
2. Post-NFL Draft update.
3. OTAs/minicamp update.
4. Training-camp update.
5. Preseason game-by-game update.
6. Final pre-draft forecast lock.
7. Weekly regular-season update.

At each lock, preserve timestamped team and player forecasts. Later information creates a new version and never overwrites the old prediction. Backtests must use only information available at each historical lock date.

## Validation

Compare storyline-enhanced forecasts against a football-only baseline, market-implied team expectations, and consensus fantasy ADP/ECR where licensed. Evaluate out of sample using calibration, team win totals/division/playoff outcomes, player opportunity and fantasy production, draft value over ADP, and decision value. Report sample sizes and uncertainty. Do not increase storyline weights until they add measurable value.

## Implementation status

| Component | Status |
|---|---|
| Research requirements | Documented |
| Evidence scoring primitives | Implemented in Python |
| Unit tests | Added |
| Automated CI execution | Pending for this commit |
| News/source collection and licensing audit | Not implemented |
| Persistent 32-team storyline database | Not implemented |
| Scheduled monitoring and alerts | Not implemented |
| Team/player dominance dashboard | Not implemented |
| Historical backtests | Not implemented |
| Draft integration and Yahoo league context | Not implemented |
| Merge/deployment | Not authorized |
