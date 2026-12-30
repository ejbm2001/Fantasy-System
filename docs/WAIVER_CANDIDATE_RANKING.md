# D.N.A. Waiver Candidate Ranking Contract

## Status
Implemented on `integration/dna-central-orchestrator-2026-12-29`; exact-head CI pending.

## Entry point
`app.services.waiver_ranker.rank_waiver_candidates`

- Requires the authenticated tenant ID to match the waiver pool owner.
- Requires a fresh, complete, provider-verified waiver pool.
- Requires exactly one evaluated add/drop comparison and a fresh, verified eligibility record for every player in that complete pool. Missing candidates block the ranking rather than silently disappearing.
- Requires all candidate evaluations to match the same owner/provider/league/season/week/configuration scope.
- Excludes players marked out, inactive, bye or played; unknown status blocks the ranking.
- Evaluates each candidate through the existing waiver optimizer, including provider pool membership, roster membership, evidence freshness and scenario-based add/drop value.
- Separates temporary and permanent rankings within each position so short-term and full-horizon deltas are never compared as if they were the same metric. Temporary moves rank by expected short-term delta; permanent moves rank by expected full-horizon delta. No opaque composite score is introduced.
- Returns up to five candidates per position, with the selected drop candidate, both time horizons, confidence floor, provenance and risks.
- Only positive-value optimizer recommendations are ranked. No transaction is executed.

## Important limitation
The service does not choose the best drop automatically. The upstream candidate builder must compare each available player against the appropriate roster drop candidate(s). The scenario projections and probabilities remain uncalibrated upstream inputs.
