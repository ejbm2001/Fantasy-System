The joint scenario generator creates complete point outcomes for every player in both starting lineups, under a shared set of game-environment regimes.

## Inputs

- Exact league ID, scoring configuration hash, scoring format, and active roster-slot counts.
- Both complete starting lineups, with provider-verified slot eligibility.
- Pregame issue time, lineup lock, and event cutoff.
- One or more game-environment regimes with probabilities summing to one.
- For every regime, either complete joint outcome rows containing a point outcome for every player in both lineups, or independent per-player outcome samples as a compatibility fallback.
- Source, source-record ID, model version, retrieval timestamp, and confidence for each environment regime.

The generator rejects missing/extra player distributions, incomplete joint rows, stale/future environment data, invalid probabilities, invalid point values, and inconsistent lock/cutoff times. Fantasy point samples may be negative; this is required for scoring formats where turnovers, defensive points allowed, or other scoring events produce negative outcomes.

## Dependence-aware generation

When joint outcome rows are supplied, each Monte Carlo draw samples one complete row. This preserves the cross-player dependence represented by the upstream rows, including teammate and opponent relationships, instead of independently sampling each player.

If the upstream rows are not genuinely joint observations or jointly generated samples, the apparent dependence is not trustworthy. Each row must represent one coherent shared football state and use identical player identities. The generator records whether every environment used joint rows, independent samples, or a mixture.

The independent per-player path remains for compatibility, but is explicitly labeled as conditionally independent within each shared environment. It must not be presented as equivalent to the dependence-aware path.

## Generation method

A deterministic seeded random generator samples environment regimes according to their declared probabilities. Within a joint-sample environment, it samples a complete row; within a fallback environment, it independently samples each player's distribution. The environment probability is divided across the samples generated for that regime. The output is a complete weighted `MatchupScenarioInput` plus per-scenario provenance suitable for the D.N.A. matchup orchestrator and immutable forecast ledger.

## Provenance and integrity

The registered source-claim verifier hashes the independent per-player distribution using `distribution_sha256`. For empirical joint rows, it separately hashes the complete ordered row collection using `joint_distribution_sha256`. A forecast is rejected when either supplied distribution does not match the registered claim. The joint-row digest binds the exact player identities and co-occurring outcomes; reordering rows changes the digest and requires a new claim.

## Statistical limitation

Neither generation path is automatically calibrated. The joint path preserves only the dependence present in the supplied samples; it does not learn or repair missing correlations. The fallback path does not preserve cross-player residual covariance. Shared environment regimes alone do not model every teammate/opponent dependency.

The generator is a transparent Monte Carlo mechanism, not a validated predictive distribution. It requires representative point-in-time historical joint samples, season-separated model fitting, chronological holdouts, calibration and proper scoring-rule comparisons before its matchup odds can be trusted.

## Safety boundary

The generator does not establish League Truth, provider identity, player availability, roster membership, scoring configuration, or eligibility. The central orchestrator must independently validate those facts against authenticated provider snapshots before a matchup forecast is persisted. The generated result is review-only and never changes a fantasy roster.
