# D.N.A. Offline Live-Test Plan

Purpose: exercise the application while Yahoo approval is pending and without paid NFL provider access. This is a mocked/fixture-backed test track, not real Yahoo live testing.

- Mock Yahoo HTTP GET calls with HTTPX MockTransport; test success, entitlement denial, expired token, retries, malformed payloads, and fixed-host/read-only restrictions.
- Mock Yahoo OAuth token and JWKS endpoints with generated test keys; test state, nonce, PKCE, issuer, audience, signature, expiry, one-time callback, tenant binding, and encrypted token storage.
- Import separate Yahoo-shaped fixtures for Return of the Masters and House of Pain; retain partial/unverified status for fixture-derived league truth.
- Mock paginated roster and waiver responses; test exact provider-ID crosswalks, completeness, duplicates, eligibility, add/drop safety, and tenant isolation.
- Use repository-owned NFL fixtures for projections, injuries, depth charts, transactions, weather, and usage. Use public free nflverse results only for read-only historical/final-results checks; do not treat results as projections.
- Run synthetic matchup, lineup, kicker, game-script, injury, waiver, and opponent scenarios. Missing or stale evidence must cause abstention.
- Test immutable prediction ledgers and outcome reconciliation with fixture labels; do not call fixture accuracy real-world model accuracy.

No real credentials, paid keys, league transactions, or production data are used. All databases are disposable.

Commands: `python -m pip install -e ".[dev]"`, `pytest`, `ruff check .`, and `ruff format --check app/main.py app/integrations`.

No-cost exit criteria: full CI green on this branch; mocked Yahoo/OAuth, tenant isolation, identity, waiver, decision-scenario, and results tests green; exact commit and workflow evidence recorded.

Not possible in this track: authenticated real Yahoo league imports, provider-authoritative current projections/injuries/depth charts where a paid entitlement is required, production OAuth consent, and prospective real-game calibration.

Passing this plan means controlled mocked/fixture-backed testing is ready. It does not mean real Yahoo live testing or production release is ready.
