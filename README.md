# D.N.A. — Decision Network Advantage

An evidence-led fantasy football decision-support platform. The intended product optimizes league-specific decisions using verified player, team, usage, matchup and league data—not generic projected points alone.

## Current engineering status

This repository contains a FastAPI foundation, tenant-scoped league persistence and reads, evidence and conflict primitives, guarded NFL claim ingestion, a fail-closed decision gate, Yahoo-shaped fixture parsing, a read-only Yahoo API client, OAuth state infrastructure, encrypted OAuth token storage, and an initial immutable prediction-proof ledger with nflverse weekly-results ingestion and authenticated accuracy reporting.

**This is not a launch-ready fantasy product.** There is no completed Yahoo OAuth authorization flow, no connected Yahoo account, no live league import, no live NFL data provider, no production recommendation engine, no prediction-accuracy ledger, and no production deployment.

See [the current engineering and verification status](docs/roadmap-status.md).

## Verified automated checks

Latest previously successful GitHub Actions run: [46715464226](https://github.com/ejbm2001/Fantasy-System/actions/runs/46715464226), commit `3555f23a907d193c76374593782de5d5ef377d8b`. The new prediction-proof branch still requires its own green CI run.

- 82 tests passed on Python 3.11 and 82 on Python 3.12.
- Alembic migrations upgraded to head on both Python versions.
- Ruff lint and formatting passed.
- pip-audit passed.

These earlier checks cover the pre-ledger baseline only. The new branch adds tests for immutable prediction records, nflverse CSV parsing, REG/POST separation, tenant-scoped reports and the authenticated accuracy endpoint; these have not yet been verified by CI. Neither the earlier checks nor the new code prove production database behavior or real-world fantasy prediction accuracy.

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
