# Coaching Change & Organizational Shock Intelligence

## Purpose
Evaluate whether a head-coach, coordinator, or key staff change creates a measurable positive, negative, or uncertain impact on team and fantasy outcomes. A coaching change is a context signal, not an automatic motivational boost or automatic downgrade.

## Required evidence
The pure report builder in `dna/coaching_change.py` requires explicit coverage of:
- Leadership change and effective date.
- Interim staff, play-calling authority, and staff continuity.
- Scheme, terminology, and personnel changes.
- Player usage response (snaps, routes, targets, carries, red-zone roles).
- Team performance before and after the change, with comparison window, sample size, and opponent quality where available.
- Opponent preparation, matchup, and divisional familiarity.
- Motivation/standings context. Treat morale and motivation as unknown unless supported by observable evidence.

## Decision rules
1. Evaluate positive and negative effects symmetrically.
2. Compare pre-change and post-change performance; disclose small samples and avoid causal claims from correlation.
3. Track player-level beneficiaries and losers, including changes in play-calling and personnel.
4. Incorporate injuries, depth-chart changes, opponent strength, home/away, divisional context, weather, and game script through their existing evidence categories.
5. Use Vegas spreads, totals, and market movement only as supplemental evidence.
6. Keep unknowns visible; never convert missing information into a positive motivational narrative.
7. The module's verified-evidence balance is descriptive only. It is not a win-probability adjustment.
8. Reassess after new staff announcements, practice reports, usage changes, inactives, and game results.

## Implementation boundary
This is a pure evidence-reporting module. It does not fetch news, infer locker-room sentiment, or monitor teams in the background. Live use requires authorized news, play-by-play, depth-chart, injury, standings, and market adapters with timestamps and provenance.

## Acceptance tests
- Complete evidence coverage permits human review; missing categories block readiness.
- Verified observations require a source and timezone-aware timestamp.
- Positive, negative, neutral, and unknown signals remain separately visible.
- Assumptions and projections do not count as verified directional evidence.
- The output explicitly prevents a coaching change from being treated as automatically positive or negative.
- No win-probability adjustment is emitted by this module.

## Decision-report integration

`Recommendation.coaching_change` in `dna/intelligence.py` accepts an optional `CoachingChangeAssessment`. When supplied, the standard decision report embeds the coaching-change assessment and carries its missing required categories into the overall decision coverage gate. An incomplete coaching-change assessment therefore prevents the overall report from reaching `ready_for_human_review`. When no coaching-change event is relevant, the field remains `None` and the existing report path is unchanged. This is a human-review readiness gate only; it does not apply a fantasy projection or win-probability adjustment.
