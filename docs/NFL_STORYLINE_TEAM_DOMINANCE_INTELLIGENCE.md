# D.N.A. NFL Storyline & Team Dominance Intelligence

## Purpose

Capture each team's preseason storylines as a point-in-time evidence record, then preserve that record so later season outcomes can be evaluated without hindsight. The 32-team comparison is intended to help identify which teams have the strongest evidence-backed paths to outperform expectations and sustain high-level performance.

## Required storyline categories

Every team assessment covers:

1. Quarterback stability, health, development and competition.
2. Head-coach/coordinator continuity, scheme fit and play-calling changes.
3. Offensive-line quality, depth, injuries and continuity.
4. Skill-position roles, additions/departures, depth and target/carry competition.
5. Defensive roster strength, coordinator/scheme and front-seven/secondary depth.
6. Roster additions, departures, returning starters and overall continuity.
7. Known injuries, rehabilitation, availability and depth behind key players.
8. Schedule strength, rest, travel, short weeks and difficult stretches.
9. Prior performance and efficiency trends, with opponent and sample context.
10. Market-implied expectations, kept separate from independent team-quality evidence.

## Point-in-time and anti-hindsight rules

- Each assessment declares a preseason cutoff for its season.
- Every non-unknown signal carries both observation time and first-known/available time.
- Neither timestamp may occur after the cutoff. A story learned after the cutoff cannot be inserted into the preseason assessment, even if the underlying event occurred earlier.
- Verified evidence requires a source. Projected, assumed and unknown signals remain separately labeled.
- Preserve original snapshots. Later corrections or new information belong in a new dated assessment, not by rewriting the historical preseason view.
- Team identities use canonical IDs, never name-only joins.

## 32-team cohort

A leaguewide preseason cohort requires 32 unique canonical team IDs, one season, and one common cutoff. Missing teams or missing required categories keep the cohort incomplete. The report does not silently fill missing teams or evidence.

## Decision and calibration boundary

The current module reports coverage and descriptive counts of verified positive/negative signals. It does not convert raw storyline counts into a dominance score, team ranking, win probability, or fantasy projection. Those outputs require a separately specified model with pre-registered feature weights, historical point-in-time backtests, opponent/schedule adjustment, calibration, uncertainty intervals and out-of-sample validation.

The main D.N.A. decision report can embed team storyline assessments. An incomplete assessment supplied to a decision report blocks human-review readiness.

## Current implementation status

Implemented in `dna/team_storyline.py`:
- Timezone-aware cutoff validation and explicit lookahead rejection.
- Separate observed and available timestamps.
- Ten required team-storyline evidence categories.
- Verified/projected/assumption/unknown status and source provenance.
- A 32-team cohort completeness check.
- Integration into `Recommendation.team_storyline_assessments` and the standard decision report.

Not yet implemented or verified:
- Automated collection from licensed NFL news, roster, injury, depth-chart, schedule and market feeds.
- Canonical team/provider identity adapter wiring for these storyline records.
- Immutable persistent preseason snapshot storage and outcome linkage.
- A calibrated team-dominance probability/ranking model.
- Retrospective and prospective validation against complete 32-team season outcomes.

No live monitoring or predictive superiority is claimed by this module.
