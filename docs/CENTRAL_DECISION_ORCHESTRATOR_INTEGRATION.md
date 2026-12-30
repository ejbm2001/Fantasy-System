# D.N.A. Central Orchestrator — Integration Contract

## Status
Implemented on `integration/dna-central-orchestrator-2026-12-29`.
This is development-branch implementation pending exact-head CI verification. It is not merged, deployed, or provider-verified.

## Entry points
- `app.services.dna_orchestrator.orchestrate_matchup_decision` — start/sit comparison.
- `app.services.dna_orchestrator.orchestrate_matchup_win_forecast` — full lineup matchup win forecast and immutable probability capture.

Both entry points require the authenticated owner ID from the API security context and reject a scope owned by another tenant.

The entry point:
1. Requires a start/sit request with an exact owner/provider/sport/league/season/team scope.
2. Requires the caller's request clock to equal the orchestrator clock.
3. Runs the existing League Truth gate against a provider-verified, complete snapshot and required freshness timestamps.
4. Blocks on mismatched scope, incomplete/unverified snapshot, stale evidence, unknown player status, player conflict, non-startable status, or player identity outside the scoped roster.
5. Confirms both scenario candidates belong to the same league scope and exact truth snapshot timestamp.
6. Sets the internal truth/evidence booleans only after the gate passes; caller-provided booleans are not trusted.
7. Runs the scenario engine, retaining its evidence provenance, confidence, scenario range and limitations.
8. Accepts supplemental impact, usage, coaching, contract, transaction, weather and market signals as evidence annotations only. They do not silently alter projection means or scenario probabilities.
9. Withholds team win probability unless complete provider-verified league/opponent coverage and exact full-roster scenario coverage are asserted.
10. Returns `execution=not_performed` and `decision_authority=human_review_required`; no roster write is possible through this function.

The full matchup entry point additionally:
- Requires the authenticated owner ID, a provider-verified exact owner/league/team profile and matching configuration hash.
- Requires both team rosters to exist as fresh append-only Yahoo snapshots created by the OAuth-bound authenticated roster ingestion service; the League Truth roster IDs and opponent eligibility must match those persisted snapshots exactly.
- Verifies both teams, complete roster identity, the opponent team ID, provider-derived lineup eligibility, scoring slots, kickoff lock and event cutoff.
- Requires exact player coverage across both lineups and exact player coverage in every joint scenario.
- Requires fresh provenance for every joint scenario and one consistent joint-distribution model version.
- Records the resulting matchup-win probability in the append-only probability forecast ledger before lineup lock. Ties remain a separate outcome.
- Labels the probability uncalibrated; no result is treated as final until a separately authorized results-finality workflow supplies the outcome.

## Probability semantics
- Player-versus-player outscoring probability: scenario-weighted, uncalibrated.
- Team matchup probability: separate scenario estimate; withheld without full coverage and remains uncalibrated even when shown.
- Historical projection calibration: remains a diagnostic over recorded player-point forecasts. It does not calibrate binary matchup probabilities.
- No market, weather, contract, coaching, injury-cascade or narrative feature is allowed to apply an unvalidated numeric modifier.

## Test coverage added
- Caller booleans cannot bypass League Truth.
- Fixture/unverified and mismatched league evidence blocks analysis.
- Scenario league and player identities must match the exact request.
- Supplemental intelligence is provenance-only and future-dated signals are rejected.
- Team probability is withheld without complete roster/opponent coverage and only surfaced as uncalibrated with that coverage.

## Remaining integration obligations
- Connect authenticated provider snapshot construction to the orchestrator; mocked/fixture league data remains unverified.
- Add production API route(s) with owner authorization and tenant-isolation tests before exposing this service.
- Connect the full lineup joint-scenario generator to validated projection distributions and measured cross-player/game correlation; the orchestrator currently validates and evaluates supplied joint outcomes but does not manufacture them. No probability is calibrated merely because this orchestrator runs.
- Complete waiver candidate ranking from the complete authenticated pool; the existing add/drop optimizer is a pairwise evaluator, not a top-five ranking pipeline.
- Complete player-ID crosswalk review and authoritative final-results/correction policy.
- Classify and adjudicate human source claims and complete scorecard operator workflows.
- Inspect and resolve skipped tests and warnings.
- Yahoo authenticated provider verification remains blocked until app approval and a valid access token are available.

## Release boundary
No production branch merge, deployment, paid provider activation, Yahoo roster write, or automatic lineup/transaction action is included.
