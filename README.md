# D.N.A. — Decision Network Advantage

Evidence-led fantasy football decision support. D.N.A. is being developed around league truth, source provenance, explicit uncertainty, decision safety, and a prediction ledger.

## Development status

This repository is under active reconstruction on the `dna/supporting-cast-impact-engine` branch. The current verified baseline is **40 passing tests** across:

- Supporting Cast Impact risk calculations
- League Truth Lock evidence gating
- SportsDataIO ingestion, sanitized replay, and verified projection loading

The full FastAPI application is **not yet startup-ready**. `app/main.py` still references service modules, schemas, and database models that have not yet been reconstructed. Yahoo OAuth/live integration is not verified and remains dependent on Yahoo application approval. Do not treat the current test result as production readiness.

## Requirements

- Python 3.12+
- Install application and test dependencies:

```bash
python -m pip install -e ".[test]"
```

## Run verified tests

```bash
python -m pytest -q
```

GitHub Actions runs the same test set on pushes to `main` and `dna/**`, and on pull requests targeting `main`.

## Evidence and safety principles

- Unknown, missing, stale, inferred, or conflicting evidence must not be promoted to verified facts.
- Player identity must resolve through explicit provider crosswalks; name-only guessing is prohibited.
- League/team/season context must match before consequential decisions are permitted.
- Supporting-cast impact remains an explanatory risk score; it does not modify player projections or lineups.
- League Truth Lock currently exists as an independently tested gate and is not yet wired into the API routes.
- Provider ingestion requires explicit source registration and enablement; test fixtures are sanitized and do not establish a live provider entitlement.

## Repository workflow

All reconstruction work stays on the development branch until the user explicitly approves a merge. No production deployment is authorized by a passing unit-test run.
