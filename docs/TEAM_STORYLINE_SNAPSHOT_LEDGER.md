# D.N.A. Team Storyline Snapshot Ledger

## Purpose

Persist each team-season-preseason-cutoff assessment as an immutable, source-attributed snapshot in the existing historical warehouse. This preserves the evidence used for later validation and prevents a reconstructed historical assessment from being mislabeled as a forecast that D.N.A. actually issued before the season.

## Contract

- Uses the existing append-only `HistoricalWarehouse.source_snapshots` table and its SHA-256 payload digest.
- Each record identifies the team, season, common preseason cutoff, revision, capture timestamp, and complete validated assessment.
- The assessment's source observation and first-available timestamps must remain on or before the declared preseason cutoff.
- Capture time must be timezone-aware and cannot precede the latest evidence availability time.
- Captures made after the cutoff are explicitly labeled `historical_reconstruction`; captures on or before the cutoff are labeled `prospective_preseason_capture`.
- The record explicitly states `forecast_status=not_created`. Saving evidence is not the same as issuing a dominance forecast.
- Repeating the same revision with identical content is idempotent. Changed content under the same revision is rejected. Corrections require a new explicit revision and preserve the prior snapshot.
- The warehouse's append-only triggers protect snapshots from update and deletion.

## Current boundary

This phase persists auditable evidence snapshots only. It does not create team-dominance probabilities, rankings, win forecasts, or fantasy projections. It does not yet ingest live sources or authoritative team outcomes. Those are separate phases and must be independently verified.

## Verification

Regression tests cover historical-reconstruction labeling, idempotent retries, changed-content rejection, explicit revisions, evidence/capture timestamp ordering, timezone requirements, revision validation, and append-only database enforcement.
