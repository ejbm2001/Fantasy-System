# Competitive Urgency vs. Injury Preservation Index (CUIPI)

## Purpose
CUIPI estimates how team-level competitive incentives may change the likelihood that an injured player is used in an upcoming game. It is a context modifier, not a medical clearance engine and not a replacement for injury reports, player statements, practice participation, or coach comments.

## Inputs
- Current-game stakes: must-win, division swing, seeding swing, elimination risk.
- Team state: explicit playoff-clinched and seed-locked markers.
- Forward schedule: importance of the next opponent/game.
- Player readiness context: an independently sourced baseline availability estimate, explicit medical-clearance state, injury severity, practice readiness, and contact tolerance.

Unknown values remain unknown. No missing field is silently converted to false or zero.

## Outputs
- Competitive urgency score (0–100).
- Injury-preservation pressure score (0–100).
- A bounded probability adjustment (maximum +/- 12 percentage points).
- An adjusted estimate only when a baseline probability and explicit medical clearance are both supplied.
- Medical gate, evidence completeness, explanation, and limitations.

## Safety rules
1. Competitive urgency never overrides explicit medical non-clearance.
2. The module never infers clearance from practice participation or coaching optimism.
3. Clinching a playoff berth is not the same as locking a seed.
4. A locked seed or important following-week opponent can increase preservation pressure, but neither proves a player will sit.
5. Probability adjustments are heuristic and uncalibrated until timestamped historical backtesting and calibration are completed.
6. If source inputs conflict, are stale, or lack provenance, upstream evidence gates must hold the assessment rather than produce a confident recommendation.

## Integration contract
The injury/news evidence layer supplies the baseline availability estimate and medical-clearance state. The standings/schedule layer supplies competitive context. CUIPI returns a context adjustment for the injury decision engine and downstream fantasy projection/lineup risk engine. It must not directly set a player active/inactive status or alter a Yahoo roster.

## Validation plan
- Unit tests cover high urgency, high preservation, unknown clearance, explicit non-clearance, missing baseline, invalid inputs, and adjustment bounds.
- Historical evaluation must use only information available at each timestamp; postgame outcomes must never leak into pregame inputs.
- Report Brier score, log loss, calibration by probability bucket, and sample size before calling the output calibrated.
