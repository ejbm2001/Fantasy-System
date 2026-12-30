# Yahoo account setup — Return of the Masters and House of Pain

Status: implementation and fixture-tested; real Yahoo authorization is not yet verified.

This runbook configures D.N.A. for the two explicitly authorized Yahoo leagues only. The initial integration is read-only: it imports league settings and rosters and does not submit lineup changes, add/drop players, trades, or other transactions.

## The two allowed league identities

| League | Yahoo league ID | Yahoo team ID | Expected team |
|---|---:|---:|---|
| Return of the Masters | 131831 | 8 | BRUNO BOYS |
| House of Pain | 1308208 | 2 | Orange Crush |

The application selects these league IDs and validates their names, season, league keys, and owned team IDs. It rejects missing or mismatched configured leagues and does not import unrelated leagues as configured targets. Keep the two profiles separate; never copy roster, scoring, or team data between them.

## Yahoo access is an external prerequisite

Yahoo now requires an application access request and review for Fantasy Sports API access. Creating OAuth credentials or completing OAuth consent alone does not prove that Yahoo has provisioned Fantasy Sports API access. The current Yahoo access page says access is read-only by default and applications are reviewed individually:

- Apply: https://sports.yahoo.com/developer/access/
- Developer requirements and attribution: https://sports.yahoo.com/developer/
- API documentation: https://sports.yahoo.com/developer/docs/

If an existing Yahoo developer application exists, include its existing Client ID in the access request so Yahoo can associate approval with that application. Do not delete or recreate an existing application merely to try to bypass review. Yahoo's current policy says the Fantasy Sports API is read-only; D.N.A.'s first integration must remain read-only.

Yahoo's application also requires the product's intended use case, expected users, and contact details. The user must submit and manage the application themselves. Do not place passwords, client secrets, access tokens, or refresh tokens in GitHub issues, source files, or ChatGPT messages.

## OAuth callback and credentials

The application expects these environment variables (names are case-insensitive in the local .env file):

- `YAHOO_CLIENT_ID`: Yahoo application's Client ID.
- `YAHOO_CLIENT_SECRET`: Yahoo application's Client Secret.
- `YAHOO_REDIRECT_URI`: exact callback URL registered with Yahoo; it must use HTTPS and end in `/v1/oauth/yahoo/callback`.
- `OAUTH_TOKEN_ENCRYPTION_KEY`: Fernet key used to encrypt OAuth access and refresh tokens at rest.
- `JWT_SECRET`: local D.N.A. API signing secret, at least 32 characters.
- `DATABASE_URL`: local SQLite database is sufficient for this personal test.

The redirect URL must be reachable by the browser during Yahoo's consent redirect and route to the running D.N.A. API. A local-only `http://127.0.0.1` address is not accepted by this implementation. Before starting OAuth, choose a stable HTTPS callback hostname and register the exact same URL in Yahoo's application settings. Do not guess or invent a callback domain. If no stable HTTPS callback is available, stop before requesting authorization; do not use a made-up URL.

Generate local secrets on the computer that will run D.N.A.:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Put the first value in `JWT_SECRET` and the second in `OAUTH_TOKEN_ENCRYPTION_KEY` in a local `.env` file. Keep `.env` private; it is git-ignored. Never reuse the JWT secret as the encryption key.

## Start the local API

Use Python 3.11 or 3.12:

```bash
python -m venv .venv
# macOS/Linux:
source .venv/bin/activate
# Windows PowerShell:
# .\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Check `http://127.0.0.1:8000/health` and `http://127.0.0.1:8000/docs`. The OAuth callback must be forwarded securely to this process through the registered HTTPS hostname before starting consent. Do not expose the local API broadly or disable authentication to make the callback work.

## Obtain a local D.N.A. bearer token

There is not yet a user-facing D.N.A. sign-in screen in this setup flow. For a local-only test, create a short-lived development JWT on the same computer using the same local `JWT_SECRET`, `JWT_ISSUER`, and `JWT_AUDIENCE` values configured in D.N.A. The default issuer and audience are `dna-auth` and `dna-api`. The token subject is the local tenant ID and must remain stable across both league imports.

Example (run locally; do not paste the resulting token into chat or commit it):

```bash
python - <<'PY'
import os, time, jwt
secret = os.environ["JWT_SECRET"]
print(jwt.encode({
    "sub": "local-yahoo-owner",
    "iss": os.getenv("JWT_ISSUER", "dna-auth"),
    "aud": os.getenv("JWT_AUDIENCE", "dna-api"),
    "iat": int(time.time()),
    "exp": int(time.time()) + 3600,
}, secret, algorithm="HS256"))
PY
```

Export `JWT_SECRET` into the shell before running this snippet (or load it from your private local environment). Use the resulting token only in local API calls and discard it after the test.

## Connect and import

1. Confirm Yahoo has approved Fantasy Sports API access for this exact application.
2. Confirm the registered callback URL exactly matches `YAHOO_REDIRECT_URI` and is reachable over HTTPS.
3. Confirm the local database is migrated and the API is running.
4. Call `GET /v1/oauth/yahoo/authorize` with the local D.N.A. bearer token. Follow the returned Yahoo consent redirect and approve read-only access.
5. Yahoo returns to `/v1/oauth/yahoo/callback`; D.N.A. validates one-time state, PKCE, signed OIDC identity, nonce, and token lifetime before encrypting tokens.
6. Call `POST /v1/yahoo/leagues/import?game_key=470` with the same bearer token.
7. Verify the response includes exactly league IDs `131831` and `1308208`, team IDs `8` and `2`, and `verification_state: verified` for both.
8. If either league is absent, partial, or mismatched, stop. Do not force verification or manually substitute team IDs.
9. Retrieve each roster independently:
   - `GET /v1/leagues/yahoo/131831/roster?game_key=470&season=2026`
   - `GET /v1/leagues/yahoo/1308208/roster?game_key=470&season=2026`
10. Confirm team identity, roster players, and canonical player crosswalk eligibility. A partial roster identity or eligibility result is a blocker for recommendations.

If Yahoo responds that the application is not authorized, treat it as an application-provisioning issue and contact Yahoo through its developer access process. Repeated token refreshes, re-consent, or changing player IDs will not repair missing API entitlement.

## Safety and acceptance criteria

- Read-only API calls only; no roster/lineup/transaction writes.
- No secret values in repository files, logs, screenshots, or chat.
- Both leagues must be imported under the same authenticated Yahoo identity but persisted as distinct league profiles.
- Verify exact league ID, team ID, league name, season, scoring, roster slots, bench/IR, and playoff settings against Yahoo.
- Verify roster player identities through exact provider crosswalks; unresolved IDs remain unresolved.
- Record retrieval timestamps and configuration hashes.
- Do not use a stale league profile for roster sync.
- Do not generate start/sit or waiver recommendations merely because OAuth succeeded. The live recommendation pipeline and source evidence must separately pass their own readiness gates.

## Current completion boundary

Code support and fixture tests are present. CI has passed the Yahoo configuration-selection tests and the broader project suite. No real Yahoo OAuth consent, API entitlement check, league import, or roster retrieval has been executed yet. Actual connection remains blocked until the user supplies credentials privately to their own local environment, Yahoo grants API access, and a reachable stable HTTPS callback is configured.
