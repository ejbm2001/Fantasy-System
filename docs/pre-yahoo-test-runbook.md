# D.N.A. Synthetic/API Acceptance Test Runbook

Last verified: 2026-12-31  
Repository: https://github.com/ejbm2001/Fantasy-System  
Acceptance branch: `dna/2026-blind-season-backtest`  
Verified head: `e03055f96c78a9d16b09fc862c4ec940dd823db3`

## Test clearance

**Cleared now:** automated CI, synthetic/API acceptance, evidence-gate and tenant-isolation regression tests, migration checks, PostgreSQL immutability/backup-restore checks, 2026 blind backtest, and five-season replay.

Exact-head GitHub Actions runs on `e03055f96c78a9d16b09fc862c4ec940dd823db3`:

- [Python quality — all jobs successful](https://github.com/ejbm2001/Fantasy-System/actions/runs/52961525596): Python 3.11, Python 3.12, dependency audit, PostgreSQL immutability and backup/restore.
- [2026 blind backtest — successful](https://github.com/ejbm2001/Fantasy-System/actions/runs/52961520120): feature-quality tests, chronological replay, position-specific meta-ensemble/challenger analysis, bootstrap comparison, immutable input/ledger/scorecard artifact.
- [Five-season blind backtest — successful](https://github.com/ejbm2001/Fantasy-System/actions/runs/52961519888): five-season input build, annual and pooled analysis, aggregation regression tests, immutable input/manifest/report artifact.

The two backtest artifacts are retained by GitHub Actions through 2027-03-31. The workflows passed; interpret the reports and manifests for coverage, exclusions, proxy inputs and limitations before making claims about predictive superiority.

**Not cleared:** real Yahoo account/provider testing, live paid NFL feeds, end-to-end live recommendations, calibrated matchup win probability, production deployment, and roster/transaction writes. These are not CI failures. They require external authorization, live data and further integration/validation. Yahoo approval is not needed for the synthetic/API track.

## 1. Get the exact tested branch

```bash
git clone https://github.com/ejbm2001/Fantasy-System.git
cd Fantasy-System
git fetch origin
git checkout dna/2026-blind-season-backtest
git pull --ff-only origin dna/2026-blind-season-backtest
git rev-parse HEAD
```

Confirm the printed SHA is `e03055f96c78a9d16b09fc862c4ec940dd823db3`. If the branch has advanced, use the newer exact-head CI results instead of assuming this report applies.

## 2. Install dependencies

Python 3.11 or 3.12:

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

## 3. Configure an isolated local environment

Set a unique local-only `JWT_SECRET` (at least 32 characters). Generate one with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Set a fresh `OAUTH_TOKEN_ENCRYPTION_KEY` using the generation command in `.env.example`. Keep `.env` private and never commit it. Leave Yahoo and SportsDataIO credentials blank for this synthetic-only pass. Use a disposable SQLite database:

```bash
export DATABASE_URL="sqlite:///./dna_smoke.db"
```

PowerShell:
```powershell
$env:DATABASE_URL = "sqlite:///./dna_smoke.db"
```

## 4. Run tests and checks

```bash
alembic upgrade head
alembic current
pytest
ruff check .
ruff format --check .
pip-audit --skip-editable
```

PostgreSQL 16 immutability and backup/restore checks are exercised in the linked CI workflow. Do not point local tests at production databases.

## 5. Start and smoke-test the API

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In another terminal:

```bash
curl --fail http://127.0.0.1:8000/health
curl --fail http://127.0.0.1:8000/openapi.json -o dna-openapi.json
```

Open `http://127.0.0.1:8000/docs` to inspect the API contract. Stop the server after testing and discard the disposable database and generated local files when finished.

## 6. What this test proves—and does not prove

Passing the automated suite and local synthetic/API checks verifies application behavior against the repository's tests and fixtures. The exact-head CI also verifies API health/OpenAPI, migrations, dependency audit and PostgreSQL integrity. The backtest workflows verify that their documented replay pipelines execute and produce artifacts.

These results do **not** establish:
- live Yahoo entitlement, OAuth consent, account identity or actual league/roster correctness;
- active licensed NFL feeds or live injury, schedule, projection, weather or market evidence;
- a complete end-to-end start/sit or waiver recommendation generated from live evidence;
- calibrated full-lineup matchup win probability;
- authoritative real-world outcome adjudication or prospective predictive superiority;
- production deployment or any authorized provider write.

## Safety boundaries

- Use synthetic fixtures and disposable databases only for this test track.
- Keep Return of the Masters and House of Pain as separate league profiles if/when real Yahoo import is authorized.
- Do not present synthetic players, teams, projections, injuries or outcomes as live facts.
- Keep Yahoo integration read-only; do not attempt lineup, waiver, trade or roster writes.
- Do not merge the draft PR, deploy, or perform production operations without explicit approval.
