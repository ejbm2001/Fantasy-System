# Application Startup Reconstruction Queue

**Purpose:** Track the remaining blockers preventing `uvicorn app.main:app` from importing. This list is based on the imports in the current `app/main.py` and the tracked tree on the development branch.

## Already reconstructed

- Tenant-scoped prediction and outcome table definitions in `app.db.predictions`.
- Append-only prediction capture in `app.services.prediction_ledger`.
- Tenant-checked prediction outcome capture in `app.services.prediction_outcomes` (new isolated service; CI verification pending).

- `app.core.config`
- `app.db.base`
- `app.db.session`
- Partial `app.db.models` for source registry, canonical NFL players, crosswalks, evidence, and conflicts
- Partial `app.db.repositories` for source registration
- `app.services.integrity_firewall`
- `app.services.nfl_ingestion`
- `app.services.sportsdataio_api`
- `app.services.sportsdataio_ingestion`
- `app.services.decision_engine.ScoringFormat` only
- `app.services.projection_evidence.load_verified_player_projection`
- `app.services.league_truth_lock`
- `app.services.supporting_cast_impact`
- Sanitized SportsDataIO replay fixtures and a Python 3.12 dependency manifest

These are not all integrated into the API. In particular, the partial `decision_engine` module does not yet implement the start/sit functions imported by `app/main.py`.

## Remaining missing imports

### Database and repositories
- `app.db.predictions` now defines `PredictionRow` and `PredictionOutcomeRow`; tenant-scoped uniqueness and one-to-one outcome constraints have focused tests, but persistence service integration is not yet verified.
- `app.db.models.OAuthTokenRow` now exists with tenant/provider identity, encrypted token fields, expiry, scopes, and revocation metadata; token-vault integration is not yet end-to-end.
- `app.db.predictions.WaiverDecisionRow` remains missing.

### Request/response schemas
- `app.schemas.health`
- `app.schemas.identity`
- `app.schemas.prediction`
- `app.schemas.league`
- `app.schemas.start_sit`
- `app.schemas.waiver`

### Services
- `app.services.accuracy_reports`
- `app.services.auth` (strict HS256 bearer validation and `AuthenticatedUser` schema implemented; CI verification pending)
- `app.services.data_integrity`
- Remaining `app.services.decision_engine` functions and `StartSitComparisonInput`
- `app.services.decision_gate`
- `app.services.oauth_state` (one-time hashed state service implemented; callback integration remains pending)
- `app.services.oauth_token_vault` (encrypted tenant-scoped vault implemented; Yahoo callback/refresh integration remains pending)
- Remaining `app.services.projection_evidence` integrations
- `app.services.prediction_ledger` (implemented; outcome capture is in `prediction_outcomes`; end-to-end API integration remains pending)
- `app.services.recommendation_explanation`
- `app.services.roster_eligibility`
- `app.services.scenario_engine`
- `app.services.scenario_evidence`
- `app.services.start_sit_accuracy`
- `app.services.waiver_accuracy`
- `app.services.yahoo_api`
- `app.services.yahoo_import`
- `app.services.yahoo_league_import`
- `app.services.yahoo_oauth`
- `app.services.yahoo_roster`

## Intelligence completion requirement

The complete intelligence inventory and acceptance contract is maintained in [`dna_intelligence_module_completion_matrix.md`](dna_intelligence_module_completion_matrix.md). Application startup is only an infrastructure milestone: every applicable intelligence module must also be implemented, integrated, tested, and calibrated before D.N.A. is described as complete. Do not mark a module complete based on a design note or an isolated file. The matrix covers orchestration, evidence/league truth, player and supporting-cast intelligence, game/market scenarios, incentives and season state, transaction/waiver intelligence, prediction proof/learning, and product/security/operations.

## Rebuild order and safety constraints

1. Complete the shared data model and repository contracts before implementing services that persist to them.
2. Build Pydantic request/response schemas with strict bounds and reject caller-supplied ownership claims.
3. Restore authentication and tenant authorization before exposing league, roster, prediction, or decision routes.
4. Reconstruct encrypted OAuth state/token storage and Yahoo lifecycle handling with tests for replay, expiry, tenant isolation, and revocation.
5. Restore evidence gates, scenario construction, recommendation explanations, and accuracy/ledger services.
6. Restore start/sit and waiver workflows only after league truth, roster eligibility, player evidence, and decision gates are integrated.
7. Add a full `app.main` import/startup test and route-level isolation tests. Do not claim API readiness until they pass.

## Explicit non-goals

- Do not create empty placeholder modules just to make imports succeed.
- Do not return fabricated league data or sample recommendations from production routes.
- Do not accept user-supplied owner IDs as authorization.
- Do not bypass the League Truth Lock or evidence freshness gates.
- Do not claim Yahoo live integration until the app is approved and a real OAuth/API round-trip is tested.
