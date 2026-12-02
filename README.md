# D.N.A. — Decision Network Advantage

An evidence-led fantasy football decision-support platform. The intended product optimizes league-specific decisions using verified player, team, usage, matchup and league data—not generic projected points alone.

## Current engineering status

This repository contains a FastAPI foundation, tenant-scoped league persistence and reads, evidence and conflict primitives, guarded NFL claim ingestion, a fail-closed decision gate, Yahoo-shaped fixture parsing, a read-only Yahoo API client, OAuth state infrastructure, encrypted OAuth token storage, and an initial immutable prediction-proof ledger with nflverse weekly-results ingestion authenticated projection/ranking accuracy reporting, initial paired start/sit counterfactual capture/scoring, initial waiver add/drop decision capture with acquisition and horizon-based outcome reporting, and an exact-ID Yahoo roster parser that resolves through the canonical player crosswalk.

**This is not a launch-ready fantasy product.** There is no completed Yahoo OAuth authorization flow, no connected Yahoo account, no live league import, no live NFL data provider, no production recommendation engine, no verified end-to-end waiver accuracy history, no production deployment, and no verified end-to-end fantasy accuracy history. Yahoo roster parsing and a tenant-scoped live-read endpoint are implemented on the feature branch. The latest completed CI run exercised 165 tests and migrations successfully on both Python versions but failed the formatting check in app/main.py; the formatting issue was corrected in commit bd4c612. A fresh full CI run for that corrected head has not yet been observed. Parsed eligibility remains unverified until OAuth identity binding, roster persistence, and server-side eligibility verification are implemented.

See [the current engineering and verification status](docs/roadmap-status.md).

## Verified automated checks

Latest fully successful CI run: [46972663042](https://github.com/ejbm2001/Fantasy-System/actions/runs/46972663042), commit `8acbb20cea2907e6f254578411d970b257744e77`. This includes prediction, ranking, start/sit and waiver proof, but predates the Yahoo roster parser.

- All tests passed on Python 3.11 and 3.12 for the commit above.
- Alembic migrations upgraded successfully.
- Ruff lint and formatting passed.
- Dependency audit passed.

That green run verified prediction, ranking, start/sit and waiver proof code. Yahoo roster parser tests subsequently passed in a run with 156 tests per Python version, but lint/format checks failed and were corrected; the exact latest head still needs a full green CI run. Passing SQLite CI does not prove production database behavior or real-world fantasy accuracy.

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
