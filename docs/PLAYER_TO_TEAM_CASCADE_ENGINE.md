# D.N.A. Player-to-Team Cascade Engine

## Purpose
The Player-to-Team Cascade Engine represents how a triggering event may affect connected players, position groups, offenses, defenses, special teams and opponents. It is implemented in `dna/player_team_cascade.py` and connected to the main decision report through `Recommendation.cascade_assessments`.

## Graph model
- **Nodes** identify a player, position group, offense, defense, special-teams unit, opponent or team.
- **Links** identify a mechanism and directional effect from one entity to another.
- Each link labels effect as positive, negative, neutral or unknown; evidence status as verified, projected, assumption or unknown; and propagation as direct or downstream.
- Verified links require a named source. Confidence must be between 0 and 1. Timestamps, when supplied, must include a timezone.
- The graph must be directed and acyclic. Unknown or disconnected entities are not silently presented as reachable impacts.

## Football use cases
- Offensive-line absence -> quarterback pressure risk -> receiver route/depth and target distribution -> running-back blocking and efficiency.
- Starting running-back absence -> replacement workload -> pass-protection and receiving-role changes -> quarterback checkdowns and red-zone usage.
- Defensive-front injury -> pressure and run-fit changes -> opposing quarterback time/efficiency and opposing RB opportunity.
- Secondary injury -> coverage changes -> opposing receiver and tight-end opportunities.
- Offensive inefficiency -> stalled drives -> kicker attempt context and opposing defense opportunities.

These are examples of pathways to investigate, not guaranteed outcomes. An apparent backup beneficiary may lose work because of pass protection, blocking, role fit, coaching preference or added defensive attention.

## Decision integration
The main decision report includes every supplied cascade assessment. A supplied assessment with no reachable impact links blocks overall `ready_for_human_review`. The report preserves direct and downstream relationships, impacted entities, unreachable nodes, unknowns and assumptions.

## Safety and limitations
- A graph edge is a sourced observation or labeled hypothesis, not proof of causation.
- Do not double-count a player's opportunity when several paths reach the same node.
- Do not convert graph size, edge counts or confidence into fantasy points or win probability.
- Trace both benefits and costs across team units and opposing entities.
- Reassess after official injury, inactive, depth-chart, transaction or usage updates.
- The engine accepts caller-supplied evidence only; live NFL, tracking, play-by-play, injury and provider feeds are not connected by this module.
- Human review is required for magnitude, timing, overlapping pathways and alternative explanations.
