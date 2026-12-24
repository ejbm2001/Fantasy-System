# Competitive Urgency vs. Injury Preservation Index (CUIPI)

## Purpose
CUIPI estimates how team-level competitive incentives may change the likelihood that an injured player is used in an upcoming game. It is a context modifier, not a medical clearance engine and not a replacement for injury reports, player statements, practice participation, or coach comments.

## Integrated API
Use `dna.injury_decision.assess_injury_decision` to join:
- normalized injury evidence, including nflverse injury-report snapshots;
- timestamped coaching statements represented by `EvidenceRecord` values;
- current ESPN standings for the matching team;
- explicitly supplied must-win, division, seeding, elimination, and next-opponent context;
- separately sourced expected workload fraction.

The integrated result reports availability and workload separately, plus competitive urgency, preservation pressure, evidence statuses, timestamps, provenance IDs, hold reasons, and limitations.

## Safety gates
1. Injury and coaching evidence must be present, fresh, and not explicitly unknown.
2. Standings must match the player's team and be fresh.
3. Medical clearance must be explicitly true before the competitive modifier emits an adjusted probability.
4. Explicit medical non-clearance cannot be overridden by urgency.
5. Practice readiness and contact tolerance are inputs, not automatic medical clearance.
6. Workload is not inferred from active status. Unknown workload remains unknown.
7. Clinched playoff status is used only when explicitly supplied by standings; a current seed is not treated as locked.
8. This API does not set a lineup, alter a Yahoo roster, or make a start/sit recommendation.

## Probability calibration
The competitive adjustment is a bounded heuristic, not validated odds. Before production probability claims, run timestamped historical backtests with no postgame leakage and report sample size, Brier score, log loss, and calibration by probability bucket.


## Lineup proposal safety boundary
The `dna.injury_lineup_gate.gate_lineup_proposal` adapter is the mandatory
boundary for injury-sensitive lineup proposals. It checks player/team identity,
the integrated evidence gate, explicit medical clearance, an emitted
availability estimate, and a separately known workload estimate. A failed
check returns `hold_for_review` and suppresses the proposed action and
probability from downstream ranking.

A passed result is only `eligible_for_downstream_ranking`; it is not a
start/sit recommendation. The active repository branch does not yet contain a
production lineup orchestrator, so this adapter is a tested integration
contract for that future orchestrator, not a claim that production lineup
recommendations already invoke it.
