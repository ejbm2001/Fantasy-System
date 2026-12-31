# Feature Ablation and Promotion Gate

## Purpose

A feature must not be promoted because it sounds plausible or improves an in-sample score. Every feature-enabled candidate is compared with a frozen baseline on the same eligible player-week cohort.

## Implemented gate

The dna.feature_ablation.evaluate_feature_ablation function uses paired whole-week bootstrap comparisons and requires:
- Explicit week-to-season mapping.
- At least two distinct temporal holdout seasons.
- A minimum number of evaluated weeks.
- The exact intersection of baseline and candidate players with final outcomes.
- A 95% MAE difference interval entirely below zero.
- A 95% top-K hit-rate interval that rules out a ranking regression larger than the configured tolerance.

Missing season mappings, insufficient holdout coverage, or failed criteria produce a hold. They never count as a pass. Results are separated by position.

## Important limits

This gate tests predictive contribution, not whether a provider is licensed, trustworthy, point-in-time correct, or semantically valid. Those remain mandatory source-governance and feature-quality gates. A pass is necessary but not sufficient for promotion: retain a later untouched holdout, run a live read-only shadow period, and obtain independent review. Do not tune thresholds on the same holdout used for the final claim.
