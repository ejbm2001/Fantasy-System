# Point-in-Time Truth & Forecast Leakage Prevention

## Purpose

A forecast is only valid evidence of predictive skill when it uses information that was actually available to the system at the moment the forecast was issued. This contract prevents post-event information, late-arriving corrections, and retrospectively reconstructed facts from leaking into historical tests.

## Evidence contract

Every evidence item must preserve:
- Stable evidence ID and category.
- Status: verified, projected, assumption, or unknown.
- Source and source-record ID for verified/projected evidence.
- When the underlying fact was observed.
- When it became publicly available, when the source provides that timestamp.
- When D.N.A. retrieved it.
- Availability basis: source publication time, or the conservative provider-retrieval time when publication time is unavailable.
- Optional validity end time, value, and confidence.

All timestamps must be timezone-aware. A record cannot be retrieved before it became available, and it cannot be public before it was observed.

## Snapshot and forecast rules

The point-in-time evidence validator:
- Includes only evidence available and retrieved no later than forecast issuance.
- Excludes future, expired, and unknown records with explicit reasons.
- Marks any future-dated evidence as a temporal safety violation.
- Checks required evidence categories before declaring readiness.
- Produces a deterministic SHA-256 snapshot ID over the exact point-in-time evidence.

The live player-projection capture and start/sit capture paths attach this snapshot and its ID to their immutable decision evidence. When the provider does not expose a publication timestamp, the validator uses the provider retrieval time as a conservative "first known to D.N.A." availability bound, not as a claim about when the information first became public. The caller must persist the snapshot append-only and attach its ID to the immutable forecast. A corrected forecast must be a new record linked to the earlier forecast; never overwrite the original.

## Historical validation rules

- Reconstruct every training, validation, and test row using its own historical information cutoff.
- Do not use revised injury statuses, corrected stats, final depth charts, closing odds, or post-game reports in earlier forecasts.
- Use chronological, season-aware train/validation/test splits; never random-split adjacent games in ways that leak team/player state.
- Compare champion and challenger on the same held-out games and scoring formats.
- Report Brier score/log loss for probabilities and MAE/RMSE for numeric projections, plus calibration and uncertainty intervals.
- Run ablation tests to measure each intelligence layer's incremental value.
- Keep provider/source and model versions attached to every forecast.

## Acceptance criteria

1. Future-available or future-retrieved evidence never enters an eligible forecast snapshot.
2. Stale/expired/unknown evidence is disclosed and cannot satisfy a required evidence category.
3. Snapshot hashes are deterministic and order-independent.
4. Every persisted forecast references an immutable evidence snapshot, and every supported capture route must reject unsafe or incomplete point-in-time evidence.
5. Backtests use historical point-in-time snapshots, not today's revised data.
6. No model layer receives greater weight until it improves a time-ordered holdout without materially worsening calibration or subgroup performance.

## Integration boundary

The validator and tests are an implementation primitive. Full automatic capture at every live forecast entry point, historical point-in-time data coverage, and persistence enforcement remain integration work until every forecast-writing route requires and stores the snapshot ID.
