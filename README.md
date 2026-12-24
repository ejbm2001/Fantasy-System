# D.N.A. — Decision Network Advantage

## Master requirements and active reconciliation — 2026-12-24

The canonical product backlog and acceptance inventory is [Master Product Requirements & Implementation Ledger](docs/MASTER_PRODUCT_REQUIREMENTS_AND_IMPLEMENTATION_LEDGER.md). It consolidates the product vision, all major intelligence ideas, safety requirements, acceptance scenarios, external blockers, and a branch-reconciliation plan.

Active consolidation branch: `integration/dna-complete-reconciliation-2026-12-24`. This branch is an integration workspace, not a release branch. It is collecting and reconciling capabilities from several existing draft PR/feature branches. New source-intake, source/analyst reliability, preseason storyline, point-in-time evidence, league-truth gate, and injury/competitive-urgency modules have been brought into this workspace; their full end-to-end wiring and exact-head CI verification remain in progress. No merge to `main`, deployment, or Yahoo roster write is authorized.


## Current integration status — 2026-12-18

The active development effort is tracked in [draft PR #9](https://github.com/ejbm2001/Fantasy-System/pull/9), based on the phase-0 acceptance foundation. The current integration readiness record identifies exact branch head `801fc812c2dd889a38b7ed37c4620510bd817383`; exact-head push CI run [50226925509](https://github.com/ejbm2001/Fantasy-System/actions/runs/50226925509) and PR CI run [50226930647](https://github.com/ejbm2001/Fantasy-System/actions/runs/50226930647) both completed successfully. Each run passed all four jobs: Python 3.11, Python 3.12, dependency audit, and PostgreSQL immutability/backup-restore. Both Python jobs reported **800 passed, 8 skipped, 5 warnings, and 15 subtests passed**; API smoke, Ruff lint/format, migrations, and PostgreSQL checks passed. The eight skips and five warnings remain disclosed; this is disposable CI/API evidence, not a manual local smoke test, live Yahoo/NFL provider test, or production-readiness claim.

The branch includes authenticated tenant-scoped prediction capture/history, owner-scoped outcome scoring, Yahoo disconnect and OAuth recovery protections, cross-tenant league/roster protections, source-derived kickoff-time enforcement, and D.N.A. football-intelligence modules. Migration `0011_probability_forecasts` adds immutable explicit binary probability forecasts and sourced outcomes. Start/sit capture now records a separate probability for the event “the recommended player outscores the eligible alternative” whenever scenario analysis is available. Authenticated reporting is available at `GET /v1/accuracy/probability-calibration?event_type=start_sit_win` (or another supported event type); reports include model-version metrics and per-outcome source/finality provenance. Outcome writes require owner scope, source identity, retrieval time and a finality policy.

**Important decision-engine boundary:** start/sit probabilities are generated from the existing bounded two-point projection uncertainty scenarios and are explicitly uncalibrated; they are now measurable, not proven reliable. Context metrics still serve as evidence/safety gates and provenance, not quantified projection modifiers. The route still does not supply full lineup-level team outcome scenarios, so D.N.A. does not yet generate matchup win probability. The probability outcome service is not yet connected to an authoritative final-results/correction workflow; unresolved forecasts remain unscored.

**Live testing is not yet cleared.** Yahoo developer application approval and real account authorization remain external blockers. The authenticated import can promote a complete OAuth-bound league/team/settings snapshot to verified; this path has not yet been exercised against a real Yahoo account, so no real Yahoo league has been verified. No live NFL projection/schedule feed is active or confirmed. Testing must remain clearly labeled synthetic/API acceptance until those prerequisites and manual acceptance gates pass.

No merge, deployment, production data operation, or real lineup/transaction write is authorized by this branch. See [Weekend Test Readiness](docs/WEEKEND_LIVE_TEST_READINESS.md) for the exact gates and runbook.

An evidence-led fantasy football decision-support platform. The intended product optimizes league-specific decisions using verified player, team, usage, matchup and league data—not generic projected points alone.

## Current engineering status

This repository contains a tested FastAPI foundation, tenant-scoped league persistence, evidence provenance/conflict controls, guarded NFL ingestion services, a fail-closed decision gate, immutable prediction/start-sit/waiver proof records, accuracy reports, Yahoo read-only API clients, Yahoo OAuth authorization-code/PKCE/OIDC identity validation, encrypted token storage and refresh rotation, authenticated league/team discovery and league/roster import endpoints, server-side roster eligibility snapshots, a scenario-weighted decision service, and a mandatory kicker evidence gate.

**This is not a launch-ready fantasy product.** The latest acceptance branch CI is green, but no Yahoo developer application has completed live authorization, no real Yahoo account has been connected, no real Yahoo league has been imported, and no live NFL provider feed is activated. Yahoo league profiles remain partial when required settings are missing or invalid; the authenticated import can promote a profile only after complete settings and an owned team are validated. The start/sit API captures a gated decision record but does not yet generate its complete scenario-weighted recommendation from a live projection/evidence pipeline. Waiver capture records a supplied add/drop proposal; it does not yet rank the waiver pool or optimize acquisition probability. No calibrated real-world accuracy history or production deployment is claimed.

### Latest verification — exact branch head

- Acceptance branch: `acceptance/phase-0-audit-2026-12-07`; draft PR #6 remains open and unmerged.
- Exact verified head: `4ee856144412cb8a9d05794de3c7697ac8ad01ee`.
- GitHub Actions run [47967173500](https://github.com/ejbm2001/Fantasy-System/actions/runs/47967173500) completed successfully on that exact head: **381 passed, 8 skipped** on both Python 3.11 and 3.12; Ruff lint and formatting passed; dependency audit found no known vulnerabilities; PostgreSQL 16 migrations/immutability passed; backup/restore parity was verified across Alembic version, six proof-table counts and six immutable triggers.
- The eight skips are expected environment-gated tests; inspect the test output before treating them as irrelevant to a particular test environment.
- Synthetic football fixtures are test data only. They are not live NFL data and must never be represented as current player/team evidence or as real-world accuracy.

See [the current engineering and verification status](docs/roadmap-status.md), the [pre-Yahoo test readiness plan](docs/pre-yahoo-test-readiness.md), and the [local pre-Yahoo test runbook](docs/pre-yahoo-test-runbook.md).

## Accuracy proof model

- Forecasts are captured before kickoff and stored separately from actual outcomes.
- Projection reports use MAE/RMSE.
- Ranking reports compare published numeric ranks (1 is best) with final fantasy points within same-week, position, scoring-format and league cohorts.
- Ranking metrics include Spearman rank correlation and top-K hit rate.
- Reports derive owner scope from the authenticated identity; callers cannot supply another tenant's owner ID.
- Empty or statistically undefined samples return null metrics, not a fabricated zero.
- Ranking reports require forecasts to be explicitly stored as `prediction_type="ranking"`; projection records are not silently reused as rankings.

Authenticated read endpoints:
- `GET /v1/accuracy/projections`
- `GET /v1/accuracy/rankings`
- `POST /v1/decisions/start-sit`
- `GET /v1/accuracy/start-sit`
- `POST /v1/decisions/waiver`
- `POST /v1/decisions/waiver/{decision_id}/outcomes`
- `GET /v1/accuracy/waivers`
- `GET /v1/accuracy/probability-calibration?event_type=...`

Start/sit capture stores the recommendation, one alternative with verified lineup eligibility, pre-lock timing, league configuration hash, roster context, projections and evidence. The API assigns the decision issue timestamp on the server and fails closed unless the authenticated user's stored league profile is marked verified and its configuration hash matches the submitted decision context; it rejects submissions after lineup lock. Weekly finalized PPR results score the pair only when both players have verified outcomes. The report compares actual point differential, wins/losses/ties and recommendation win rates. Start/sit passed CI on the commit above. Waiver capture is included in the exact-head integration CI test suite; this does not establish live waiver-pool ranking or real-world recommendation accuracy. The authenticated Yahoo import can create verified profiles only when the OAuth-bound account, owned team, league reference, and complete settings pass validation. The read-only roster endpoint then uses the tenant-bound token and verified league/team identity, resolves exact Yahoo player IDs through the canonical crosswalk, and persists a fresh roster snapshot. These paths have fixture/CI coverage but have not been exercised against a real Yahoo account; live decision capture therefore remains blocked pending Yahoo approval, consent, and manual reconciliation. Waiver capture stores a pre-deadline add/drop recommendation, league configuration hash, priority, temporary/permanent intent, selected short-term horizon, roster/evidence snapshots and digest. Acquisition outcomes and paired add/drop value can be recorded at separate horizons. This is initial proof infrastructure, not evidence of actual waiver recommendation accuracy; it requires verified league truth and provider transaction/result integration.

## Local development

Requires Python 3.11 or newer.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
cp .env.example .env
uvicorn app.main:app --reload
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1`.

- API health endpoint: http://127.0.0.1:8000/health
- Interactive API docs: http://127.0.0.1:8000/docs

## Checks

```bash
pytest
ruff check .
ruff format --check .
pip-audit
alembic upgrade head
```

## Design principles

- Keep each fantasy league isolated.
- Preserve source provenance, timestamps and evidence status.
- Distinguish verified, inferred and unknown facts.
- Never silently resolve conflicting data.
- Gate recommendations when critical information is missing, stale or conflicting.
- Do not claim a prediction is accurate until it has been recorded before kickoff and measured against actual outcomes.
- Treat passing CI as code verification, not proof of production readiness.


**Yahoo API policy boundary:** Yahoo's current access application describes the Fantasy Sports API as read-only. Product surfaces that display Yahoo-sourced fantasy data must include the required “Fantasy data provided by Yahoo Fantasy” attribution, official Yahoo Fantasy logo treatment, and a link back to Yahoo Fantasy. Approval is reviewed by Yahoo; OAuth consent alone does not establish API entitlement. See [Yahoo's access application](https://sports.yahoo.com/developer/access/) and [developer requirements](https://sports.yahoo.com/developer/).

## NFL Storyline & Team Dominance Intelligence

The point-in-time preseason storyline engine records all 32 teams against a common cutoff, including QB, coaching/scheme, offensive line, skill positions, defense, roster continuity, injuries, schedule/travel, performance trends and market expectations. It rejects evidence first known after the preseason cutoff and keeps verified facts separate from projections and assumptions. The assessment is integrated into the standard D.N.A. decision report. It currently reports evidence coverage only; a calibrated dominance ranking/probability model and live provider feeds are not yet implemented. See [NFL Storyline & Team Dominance Intelligence](docs/NFL_STORYLINE_TEAM_DOMINANCE_INTELLIGENCE.md).
