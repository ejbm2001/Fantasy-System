# Forecast Adjudication and Calibration Intelligence — Phase 4

## Implemented on the development branch

- Append-only adjudication event history with pending, provisional, resolved, disputed, and overturned states.
- Explicit transition validation; each event links to the preceding event, retaining the full review history.
- Disputes and overturns require a reason and supporting HTTP(S) evidence URL. Reviewer identity and event time are retained.
- Existing forecast evaluations are never edited. A later resolved adjudication can supply a corrected effective outcome while preserving the original evaluation and every adjudication event.
- Scorecards exclude forecasts whose latest adjudication is pending, provisional, disputed, or overturned. They expose excluded counts rather than silently treating those records as wins or losses.
- Accuracy includes a 95% Wilson confidence interval. Ten probability bins include sample counts, mean forecast probability, observed rate, and a 95% Wilson interval for the observed rate.
- Scorecard notes caution against treating many simultaneous segment comparisons as proof of superiority. Existing minimum sample threshold remains 20.

## Safeguards and limitations

- Adjudication is a controlled data-entry service, not an automated fact-finding or independent referee system.
- Evidence URLs are syntax-validated; their content, authority, and independence are not fetched or verified by this layer.
- Wilson intervals quantify binomial uncertainty; they do not correct selection bias, correlated forecasts, source dependence, or multiple comparisons.
- Brier score and log loss remain point estimates; bootstrap intervals and hierarchical shrinkage are future work.
- The current evaluation table still stores one initial outcome per forecast. Subsequent adjudicated outcomes are represented in the immutable event ledger and applied at scorecard-read time.
- No source is automatically promoted, penalized, or ranked by this layer.

## Verification status

Code and tests are committed to the development branch only after the commit is created. CI must pass before this phase is called verified. No merge, deployment, automatic collection, or live Yahoo connection is enabled.
