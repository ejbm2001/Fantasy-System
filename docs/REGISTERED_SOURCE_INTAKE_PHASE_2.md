# Registered Source Intake — Phase 2

## Implemented

- Added a policy-gated intake service for manually supplied or separately authorized API-supplied claims.
- Intake requires a source already present in `source_registry`.
- A source must be explicitly enabled; registration alone does not approve intake.
- The source must list the requested category in `supported_categories`.
- Publisher identity must match the registered display name to reduce attribution mistakes.
- Intake category is preserved in claim metadata for audit and later category-specific evaluation.
- Rejections use stable reason codes and occur before claim persistence.

## Safety and operating boundaries

- No crawler, scraper, polling job, browser automation, social feed, or scheduled collection is enabled.
- The intake service does not fetch a URL. Callers must obtain material lawfully and provide trustworthy source timestamps.
- No source is enabled by default by this change.
- Source approval, licensing/terms review, rate limits, retention, and correction policy remain human-governed.
- Claims remain append-only and point-in-time reads still require both publication and capture timestamps to precede the forecast cutoff.
- Public NFL intelligence remains separate from private tenant league and roster data.

## Verification

Automated tests cover disabled and unknown sources, unsupported categories, publisher mismatch, metadata validation, and accepted-claim provenance. Full repository CI and PostgreSQL backup/restore verification remain required after this change.
