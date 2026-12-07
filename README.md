# D.N.A. — Decision Network Advantage

An evidence-led fantasy football decision-support platform. The intended product optimizes league-specific decisions using verified player, team, usage, matchup and league data—not generic projected points alone.

## Current engineering status

This repository contains a tested FastAPI foundation, tenant-scoped league persistence, evidence provenance/conflict controls, guarded NFL ingestion services, a fail-closed decision gate, immutable prediction/start-sit/waiver proof records, accuracy reports, Yahoo read-only API clients, Yahoo OAuth authorization-code/PKCE/OIDC identity validation, encrypted token storage and refresh rotation, logged-in-user league/team discovery, and authenticated league/roster import endpoints.

**This is not a launch-ready fantasy product.** No Yahoo developer application has completed live authorization, no Yahoo account has been connected, and no real Yahoo league has been imported. Yahoo league profiles remain partial pending authoritative reconciliation. No live NFL provider feed is activated, no production recommendation engine is wired end-to-end to authoritative live evidence, no calibrated real-world accuracy history exists, and no production deployment is claimed.

### Verification status

- Last fully green acceptance baseline: commit `341fb64ec21bde9e99b6966a0cd41411b6fcb1d4`, [GitHub Actions run 47866478758](https://github.com/ejbm2001/Fantasy-System/actions/runs/47866478758). It passed 185 tests on Python 3.11 and 3.12, migrations, Ruff lint/format, dependency audit, and a separate PostgreSQL 16 immutable-proof-trigger test.
- Subsequent Yahoo league discovery/import endpoint changes were exercised in [run 47872598939](https://github.com/ejbm2001/Fantasy-System/actions/runs/47872598939): tests and migrations passed on both Python versions, and PostgreSQL/dependency-audit jobs passed, but Ruff lint failed in both Python jobs.
- A formatting correction was committed as `ebec429e74dd2cfc1048c0bf95bfe41d4d809bc1`; its workflow [run 47872822884](https://github.com/ejbm2001/Fantasy-System/actions/runs/47872822884) was cancelled. **The newest Yahoo integration changes therefore still require a fresh complete green CI run.**
- Synthetic SportsDataIO-shaped fixtures are explicitly synthetic and validate adapter behavior only; they are not live NFL data and must not be used as fantasy recommendations.

See [the current engineering and verification status](docs/roadmap-status.md) and the [pre-Yahoo test readiness plan](docs/pre-yahoo-test-readiness.md).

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
