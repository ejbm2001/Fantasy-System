# D.N.A. — Decision Network Advantage

## Mainline status and active release gates — 2026-12-30

The canonical product backlog and acceptance inventory is [Master Product Requirements & Implementation Ledger](docs/MASTER_PRODUCT_REQUIREMENTS_AND_IMPLEMENTATION_LEDGER.md). It consolidates the product vision, all major intelligence ideas, safety requirements, acceptance scenarios, external blockers, and a branch-reconciliation plan.

Mainline status: `main` now contains the consolidated D.N.A. integration, merged via PR #43 on 2026-12-30 (merge commit `45c668ca44444405a334feabf804780a5147dbd6`). The original integration branch `integration/dna-counterfactual-regret-2026-12-30` is retained for audit history. The post-merge main commit passed CI on Python 3.11 and 3.12 and passed the read-only live NFLverse feed smoke. This is not a production deployment: Yahoo approval/OAuth, licensed paid-provider access, canonical identity cleanup, final-results adjudication, and prospective calibration remain external or operational gates. No Yahoo roster transaction or production deployment has been performed.


## Historical integration status — 2026-12-18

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


## Historical integration-branch verification — 2026-12-30

- Integration branch: `integration/dna-counterfactual-regret-2026-12-30`.
- Verified code commit: `ae49adde30671e34b9485b35f13399d05e8bc71e`.
- Post-merge mainline GitHub Actions run [52754581732](https://github.com/ejbm2001/Fantasy-System/actions/runs/52754581732) passed on Python 3.11 and 3.12: **1,451 passed, 9 skipped, 8 warnings, and 37 subtests passed** on each.
- API smoke passed with 37 documented OpenAPI paths and valid/missing/invalid bearer-token checks. Ruff lint/format, dependency audit, PostgreSQL migrations, nine PostgreSQL immutability tests, and backup/restore passed. All 17 append-only triggers were retained.
- Provider and shadow modules reconciled include provider-neutral ingestion, feed contracts, polling/retry/source health/alerts, NFLverse stats and historical contracts, usage trends, market history, Yahoo schedule/truth/scoring validation, transaction resolution, and read-only shadow readiness.
- Model-version chronological calibration and counterfactual regret auditing are included. Calibration safeguards are implemented; prospective predictive accuracy is not yet established.
- Supplemental intelligence remains provenance-only unless separately validated and calibrated. Missing/stale/conflicted league or player truth continues to block consequential decisions.
- See [Offline Live-Test Plan](docs/OFFLINE_LIVE_TEST_PLAN.md) and [historical Offline Acceptance Results](docs/OFFLINE_ACCEPTANCE_RESULTS_2026-12-19.md).

**Release boundary:** This is exact-commit CI evidence, not provider verification or production operation. Yahoo developer approval and real OAuth consent, paid-provider entitlements where required, canonical identity validation, authoritative result finality/correction handling, operator-run two-user acceptance, and prospective calibration remain open. No deployment or live roster write has occurred.

- The nine intentional skips in the SQLite matrix are PostgreSQL-only immutability tests; the dedicated PostgreSQL job reran all nine and passed. The single remaining test warning is an upstream Starlette/httpx deprecation from FastAPI's test client.


## Post-merge mainline verification — 2026-12-30

- Main merge commit: `45c668ca44444405a334feabf804780a5147dbd6`, merged through [PR #43](https://github.com/ejbm2001/Fantasy-System/pull/43).
- Post-merge main CI [run 52754581732](https://github.com/ejbm2001/Fantasy-System/actions/runs/52754581732) passed all four jobs.
- Python 3.11 and 3.12 each: **1,452 passed, 9 skipped, 1 warning, 37 subtests passed**.
- The nine skips in the SQLite matrix are database-specific; the dedicated PostgreSQL job ran both suites and passed **all 9 PostgreSQL immutability tests**.
- PostgreSQL backup/restore passed and preserved all 17 append-only triggers. Dependency audit, Ruff, migrations, and API smoke passed.
- Public NFLverse live-feed smoke [run 52754209720](https://github.com/ejbm2001/Fantasy-System/actions/runs/52754209720) passed: 26,506 player records imported; 3 GSIS rows remained unmatched. 2025 Week 18 returned 1,066 player-week rows and 2026 Week 15 returned 1,099. Both previews reported `scoring_performed: false` and `writes_performed: 0`. No predictions were seeded in the disposable database, so this validates retrieval and safe preview, not scoring accuracy.

**Still not production:** Yahoo developer approval/OAuth, paid-feed credentials/entitlements, complete canonical identity coverage, authoritative result finality/corrections, prospective probability calibration, and operator-run tenant-isolation acceptance remain outstanding. No Yahoo roster write or deployment has occurred.
