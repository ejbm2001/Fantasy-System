# D.N.A. Counterfactual Decision Regret

The counterfactual regret evaluator audits a completed lineup decision against alternatives that were verifiably feasible when the original decision was made.

## Required evidence

- Exact owner, league, season, week, scoring-configuration hash, lineup slot, and model version.
- A pre-lock decision timestamp and fresh projection evidence captured before the original decision.
- Exactly one recorded selected player.
- A trusted League Truth feasibility set and a matching feasibility scope for the same owner/league/week/scoring hash/slot.
- A verified projection-claim mapping for every alternative, bound to the player, exact decision scope, model version, projected points, and retrieval timestamp.
- A verified actual-result claim for every alternative, bound to the player, league, week, scoring hash, actual fantasy points, source, and retrieval timestamp after the event cutoff.

The evaluator accepts already-verified claim mappings from the trusted evidence layer. It does not treat request-supplied booleans or IDs alone as proof of eligibility or actual results.

## Metrics

- **Actual regret:** best verified feasible alternative's actual points minus the selected player's actual points, floored at zero.
- **Projected regret:** best projected alternative's forecast points minus the selected player's forecast points, floored at zero.
- **Selected actual rank:** the selected player's rank among the supplied feasible alternatives.
- **Projection top-choice agreement:** whether the model's top projected alternative was also the best actual alternative.

## Interpretation

This is a hindsight-only audit of the alternatives included in the verified feasible set. It does not prove that the eventual outcome was knowable at decision time, account for omitted alternatives, or establish causal impact. It must not automatically retrain models or adjust probabilities.
