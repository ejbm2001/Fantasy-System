# D.N.A. — Decision Network Advantage

An evidence-led fantasy football decision-support platform. D.N.A. aims to optimize league-specific decisions using verified player, team, usage, matchup and league data—not generic projected points alone.

## Project status

This repository currently contains an initial FastAPI scaffold and the first Data Integrity Firewall primitives. Provider connections, league imports, production persistence, decision models and deployment are not yet implemented. See [the roadmap status](docs/roadmap-status.md).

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
```

## Design principles

- Keep each fantasy league isolated.
- Preserve source provenance, timestamps and evidence status.
- Distinguish verified, inferred and unknown facts.
- Never silently resolve conflicting data.
- Gate recommendations when critical information is missing, stale or conflicting.
- Track predictions before outcomes and measure accuracy honestly.

Read [the architecture baseline](docs/architecture.md) and [the Data Integrity Firewall specification](docs/data-integrity-firewall.md).
