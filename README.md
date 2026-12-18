# D.N.A. — Decision Network Advantage

## Current integration status — 2026-12-17

The active development effort is tracked in [draft PR #9](https://github.com/ejbm2001/Fantasy-System/pull/9), based on the phase-0 acceptance foundation. Current PR head: `c17452ede10021389518da6b739b7c1c68fda8ea`. The latest exact-head CI run [50201878219](https://github.com/ejbm2001/Fantasy-System/actions/runs/50201878219) completed successfully with all four jobs passing: Python 3.11, Python 3.12, dependency audit, and PostgreSQL immutability. Each Python version reported 698 passed, 8 skipped, 5 warnings and 4 subtests; Ruff lint/format passed. PostgreSQL immutability and dependency audit passed. Skips and warnings are not passes.

The branch includes authenticated tenant-scoped prediction capture/history, owner-scoped outcome scoring, Yahoo disconnect and OAuth recovery protections, cross-tenant league/roster protections, source-derived kickoff-time enforcement, and D.N.A. football-intelligence modules. Start/sit now ignores request-supplied lock/kickoff times, requires source-authoritative kickoff for both candidates, and locks the paired decision at the earlier kickoff. Projection ingestion rejects timezone-naive kickoff values and provider disagreements about kickoff times rather than silently selecting one.

**Important decision-engine boundary:** usage, opponent-defense and availability evidence is validated for identity, provenance and freshness, but the current scenario engine does not use those context metrics to adjust projection means or scenario probabilities. The API builds an explicitly uncalibrated two-point uncertainty envelope from persisted projection means and standard deviations. Those context inputs currently serve as safety gates and provenance, not as quantified projection modifiers. The endpoint also does not supply lineup-level team outcome scenarios, so it does not produce team win probability. Do not describe these capabilities as fully integrated or calibrated.

**Live testing is not yet cleared.** Yahoo developer application approval and real account authorization remain external blockers. Yahoo league imports remain partial; no real Yahoo league has been verified. No live NFL projection/schedule feed is active or confirmed. Testing must remain clearly labeled synthetic/API acceptance until those prerequisites and manual acceptance gates pass.

No merge, deployment, production data operation, or real lineup/transaction write is authorized by this branch. See [Weekend Test Readiness](docs/WEEKEND_LIVE_TEST_READINESS.md) for the exact gates and runbook.


An evidence-led fantasy football decision-support platform. The intended product optimizes league-specific decisions using verified player, team, usage, matchup and league data—not generic projected points alone.

## Current engineering status

This repository contains a tested FastAPI foundation, tenant-scoped league persistence, evidence provenance/conflict controls, guarded NFL ingestion services, a fail-closed decision gate, immutable prediction/start-sit/waiver proof records, accuracy reports, Yahoo read-only API clients, Yahoo OAuth authorization-code/PKCE/OIDC identity validation, encrypted token storage and refresh rotation, authenticated league/team discovery and league/roster import endpoints, server-side roster eligibility snapshots, a scenario-weighted decision service, and a mandatory kicker evidence gate.

**This is not a launch-ready fantasy product.** The latest acceptance branch CI is green, but no Yahoo developer application has completed live authorization, no real Yahoo account has been connected, no real Yahoo league has been imported, and no live NFL provider feed is activated. Yahoo league profiles remain partial until authoritative settings are reconciled. The start/sit API captures a gated decision record but does not yet generate its complete scenario-weighted recommendation from a live projection/evidence pipeline. Waiver capture records a supplied add/drop proposal; it does not yet rank the waiver pool or optimize acquisition probability. No calibrated real-world accuracy history or production deployment is claimed.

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

Start/sit capture stores the recommendation, one alternative with verified lineup eligibility, pre-lock timing, league configuration hash, roster context, projections and evidence. The API assigns the decision issue timestamp on the server and fails closed unless the authenticated user's stored league profile is marked verified and its configuration hash matches the submitted decision context; it rejects submissions after lineup lock. Weekly finalized PPR results score the pair only when both players have verified outcomes. The report compares actual point differential, wins/losses/ties and recommendation win rates. Start/sit passed CI on the commit above. Waiver capture is now implemented but awaits CI verification. Current Yahoo profile ingestion cannot yet create verified profiles, and the new roster parser does not authenticate or persist provider data; live decision capture remains blocked until that integration is completed. Waiver capture stores a pre-deadline add/drop recommendation, league configuration hash, priority, temporary/permanent intent, selected short-term horizon, roster/evidence snapshots and digest. Acquisition outcomes and paired add/drop value can be recorded at separate horizons. This is initial proof infrastructure, not evidence of actual waiver recommendation accuracy; it requires verified league truth and provider transaction/result integration.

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
