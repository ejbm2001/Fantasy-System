# Application Startup Reconstruction Queue

**Branch:** `dna/supporting-cast-impact-engine`  
**Last repository verification:** GitHub Actions run 51075300074 — **94 passed, 1 warning**.  
**Scope:** Reconstruct application startup and then close all remaining evidence, provider, security, and intelligence integration gaps.

## Startup reconstruction

- [x] Core FastAPI application imports successfully (`tests/test_application_startup.py`).
- [x] Health, identity, league, prediction, start/sit, waiver, and accuracy routes are registered.
- [x] Request/response schemas exist for health, identity, league, prediction, start/sit, and waiver.
- [x] Authenticated tenant identity is derived from a verified HS256 bearer token; request bodies cannot select owner IDs.
- [x] Tenant-scoped OAuth token/state persistence, encrypted token vault, replay protection, and revocation primitives.
- [x] Tenant-scoped league profile and Yahoo roster membership persistence.
- [x] Start/sit comparison and scenario-analysis primitives; the API calls through the orchestrator boundary.
- [x] Prediction, start/sit, and waiver decision/outcome persistence services and accuracy reports.
- [x] Yahoo OAuth, API, league, team, and roster adapters exist; nested response parsers are covered by fixture tests.
- [x] Focused unit, startup, auth-boundary, roster, and intelligence tests run in CI.

## Remaining integration and safety blockers

### Authentication and operations
- Trusted account registration / token issuance, issuer management, signing-key rotation, and production identity-provider integration are not implemented.
- OAuth PKCE support and full Yahoo callback/token-refresh tests against Yahoo are not established.
- Outcome capture endpoints require a separate operations key in addition to tenant authentication; outcomes still require authoritative provider ingestion and source-record verification before they can be treated as validated training/calibration data.
- Database-level append-only enforcement and production migration/backup/restore validation remain outstanding.

### Yahoo and league truth
- Yahoo Fantasy Sports API application approval and a real OAuth/API round-trip remain external blockers.
- Yahoo league imports are intentionally marked `partial`; no route currently promotes a league to `verified` after cross-checking all required scoring, roster, team, opponent, matchup, availability, and transaction facts.
- Free-agent pool, waiver priority/budget, standings/matchups, and transaction feeds need provider adapters, pagination, and fixtures.
- The two user leagues must remain isolated by authenticated owner + provider + league + team + season. No live data has been imported or validated in this branch.

### Decision intelligence
- Current start/sit comparison is a verified-projection comparison with bounded scenario envelopes; it is not a calibrated matchup win-probability optimizer.
- Supporting-cast, market, game-script, injury domino, usage, role, offensive-line, coaching, defense, weather, division, motivation, rookie, storyline, opponent, waiver-ranking, and calibration modules exist as isolated evidence-gated components. They are not all wired into one production decision graph.
- No model may apply projection adjustments or calibrated probabilities until prediction/outcome data is provider-verified and evaluated on leakage-controlled holdouts.
- Start/sit and waiver decisions still need authoritative league truth, roster eligibility, availability, and available-pool integration tests.
- Trade analysis, FLEX optimization, opponent-response modeling, strategy controls, user overrides, and alerts remain incomplete.

## Next engineering acceptance gates

1. Add route-level tenant-isolation tests for league, roster, prediction, decision, and outcome endpoints.
2. Build Yahoo fixture replay for OAuth, league settings, team identity, roster, standings, matchups, and waiver pool; do not claim live Yahoo.
3. Implement explicit league-truth reconciliation that promotes a profile only when every required fact is fresh, sourced, and conflict-free.
4. Ingest verified actual player stats and use them to score prediction/start-sit/waiver outcomes; preserve corrections rather than mutating ledger rows.
5. Integrate evidence ensemble, injury/usage/role/team context, market/game environment, and counterfactual modules through the orchestrator.
6. Implement calibrated matchup win probability, Decision Value, FLEX/opponent-aware optimization, and champion/challenger promotion gates.
7. Run full acceptance suite, migrations, tenant-isolation, failure-recovery, and production-security review.

## Explicit release constraints

- Do not merge or deploy without explicit approval.
- Do not claim Yahoo live access before app approval and a real OAuth/API round-trip.
- Do not accept caller-supplied tenant IDs as authorization.
- Do not fabricate missing league, roster, player, matchup, injury, or outcome data.
- Do not mark isolated or uncalibrated modules as production complete.
