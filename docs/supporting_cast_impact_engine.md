# Supporting Cast Impact & Dependency Engine

**Status:** Implemented as an isolated, deterministic assessment utility on a development branch. Integration into projections, matchup win probability, Yahoo roster context, and production feeds is not yet verified.

## Purpose

Measure how a player's supporting cast changes their opportunity and performance risk. Evaluate quarterback, running back, receiver, tight end, kicker, and defense dependencies. This first slice scores evidence-backed availability risk; it does not convert that score into fantasy points.

## Inputs

Each supporting player record requires:
- Canonical player ID and position.
- Explicit availability: out, doubtful, questionable, probable, active, not reported, or unknown.
- Evidence state: verified, inferred, not reported, or conflicted.
- Timezone-aware retrieval timestamp and source identifier.
- Dependency weight (0–1), reflecting how much the focal player's role depends on this teammate.
- Replacement quality (0–1), where 1 means a strong replacement and 0 means no credible replacement.

## Scoring

For each fresh, verified record:

`contribution = dependency_weight × (1 − replacement_quality) × availability_severity`

Availability severity: out=1.00, doubtful=0.75, questionable=0.45, probable=0.20, active=0.00. The aggregate is normalized by the total dependency weight of eligible records and bounded to [0,1].

Risk bands: low <0.25; moderate 0.25–0.59; high ≥0.60. These are initial engineering thresholds, not empirically calibrated fantasy-point or win-probability thresholds.

## Safety rules

- Not reported is not healthy.
- Inferred, conflicted, stale, and future-dated records are excluded from scoring and counted in coverage diagnostics.
- Missing or excluded evidence must be visible in the explanation.
- Duplicate player IDs, invalid weights, missing sources, and naive timestamps fail closed.
- The result deliberately sets `projection_adjustment_points = null`. No projection or lineup recommendation may consume this score as a point delta until position/role-specific calibration is trained and validated against the D.N.A. Prediction Ledger.
- Every refresh should recalculate the assessment. A material availability or replacement-quality change should trigger downstream scenario re-evaluation, not silently overwrite a locked decision.

## Next integration stages

1. Build position/role dependency profiles from verified routes, targets, carries, snap share, pass-protection usage, offensive-line continuity, and depth-chart data.
2. Add explicit coach/play-caller and scheme changes plus defensive matchup context.
3. Create calibrated conditional projection distributions for focal-player performance with/without each teammate.
4. Connect to the injury-domino graph and decision gate; require league/team identity and fresh Yahoo roster/settings evidence before lineup advice.
5. Record pregame assumptions, evidence snapshots, decision changes, and outcomes in the Prediction Ledger; evaluate calibration and false reversals.
6. Add unit, integration, freshness, conflict, missing-data, and regression tests before enabling any downstream consumer.

## Current limitations

The current utility is an isolated score calculator. It does not fetch NFL data, identify teammate dependencies, calculate fantasy points, modify projections, access Yahoo, or change a lineup. Provider entitlement and crosswalk coverage remain external requirements.
