# D.N.A. Local Pre-Yahoo Test Runbook

Last verified against acceptance commit 4ee856144412cb8a9d05794de3c7697ac8ad01ee and GitHub Actions run [47967173500](https://github.com/ejbm2001/Fantasy-System/actions/runs/47967173500).

## What can be tested now

Yahoo approval is not required to run the automated suite, exercise synthetic football scenarios, verify evidence-gate failures, test league/tenant isolation, test roster-eligibility rules, inspect API health, or review the API contract.

The latest exact branch-head CI run passed:
- Python 3.11: 381 passed, 8 skipped.
- Python 3.12: 381 passed, 8 skipped.
- Ruff lint and formatting.
- Dependency audit: no known vulnerabilities.
- PostgreSQL 16 migration/immutability and backup/restore parity checks.

Synthetic tests prove code behavior against fixtures only. They do not establish live NFL information, Yahoo account correctness, or prediction accuracy.

## 1. Get the acceptance branch

Repository: https://github.com/ejbm2001/Fantasy-System

Branch: acceptance/phase-0-audit-2026-12-07

```bash
git clone https://github.com/ejbm2001/Fantasy-System.git
cd Fantasy-System
git checkout acceptance/phase-0-audit-2026-12-07
```

If the repository is already cloned:

```bash
git fetch origin
git checkout acceptance/phase-0-audit-2026-12-07
git pull --ff-only origin acceptance/phase-0-audit-2026-12-07
```

## 2. Install Python and project dependencies

Python 3.11 or 3.12 is supported.

macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
cp .env.example .env
```

Windows PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

## 3. Configure a local-only development secret

Open .env and set a unique local JWT secret of at least 32 characters. Do not reuse a production password or commit the .env file.

Generate a secret:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Paste the result after JWT_SECRET=.

For Yahoo-free offline testing, leave Yahoo client credentials and OAuth encryption key unset. Do not enter real account credentials into a test environment. The default local database is SQLite at ./dna_local.db.

## 4. Run the complete local acceptance suite

```bash
pytest
ruff check .
ruff format --check .
pip-audit --skip-editable
alembic upgrade head
alembic current
```

The disposable PostgreSQL 16 checks are run in GitHub Actions; do not point local acceptance tests at any production database.

## 5. Run the focused synthetic football regression suite

```bash
pytest tests/test_synthetic_football_scenarios.py tests/test_decision_scenarios.py tests/test_kicker_gate.py tests/test_roster_eligibility.py tests/test_league_api.py
```

These tests cover synthetic scoring/position scenarios, evidence gates, kicker weather/health/personnel/opponent checks, roster eligibility, and isolation of separate synthetic league profiles. Review test names and fixtures before interpreting any scenario as a claim about an actual NFL player.

## 6. Start the local API

Apply migrations, then start the development server:

```bash
alembic upgrade head
uvicorn app.main:app --reload
```

Open:
- Health: http://127.0.0.1:8000/health
- Interactive API contract: http://127.0.0.1:8000/docs

The API docs show the available routes and request schemas. A successful health response proves the local process is running; it does not prove a Yahoo account is connected or that a real recommendation can be generated.

## What is not yet ready for live/manual league testing

- No real Yahoo app approval, OAuth consent, or Yahoo roster import has been performed.
- Imported Yahoo league profiles remain partial until every required setting is reconciled and verified.
- The start/sit endpoint captures a safety-gated proof record, but complete scenario-weighted recommendation generation is not yet wired end-to-end to authoritative live projections and evidence.
- Waiver capture records a supplied add/drop proposal; it does not yet generate an optimized waiver ranking, acquisition probability or replacement-value recommendation.
- Kicker evidence gate is implemented and unit-tested, but no live weather/injury/team feed supplies its evidence.
- D/ST full matchup gate and all-position recommendation pipeline integration remain incomplete.
- Real outcome scoring, calibration and accuracy claims require independently verified real NFL results and sufficient observations.

## Test safety rules

- Use synthetic fixtures and disposable databases only.
- Keep Return of the Masters and House of Pain as separate league profiles when Yahoo import is eventually authorized.
- Do not treat synthetic records, projections, teams, player identities, injuries or outcomes as live facts.
- Do not enable lineup or transaction write permissions for initial Yahoo testing.
- Keep PR #6 in draft. Do not merge or deploy without explicit authorization.
- Report code implementation, CI verification, live-provider verification and production readiness as separate statuses.
