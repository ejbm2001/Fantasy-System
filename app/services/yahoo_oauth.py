"""Yahoo server-side OAuth authorization-code flow with PKCE and OIDC identity checks."""

import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
import jwt
from jwt import PyJWKClient
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.services.oauth_state import (
    InvalidOAuthState,
    consume_oauth_state_for_callback,
    create_oauth_state,
)
from app.services.oauth_token_vault import (
    TokenVaultUnavailable,
    decrypt_oauth_secret,
    load_oauth_tokens,
    store_oauth_tokens,
)

YAHOO_AUTHORIZATION_ENDPOINT = "https://api.login.yahoo.com/oauth2/request_auth"
YAHOO_TOKEN_ENDPOINT = "https://api.login.yahoo.com/oauth2/get_token"
YAHOO_JWKS_URI = "https://api.login.yahoo.com/openid/v1/certs"
YAHOO_ISSUER = "https://api.login.yahoo.com"
YAHOO_PROVIDER = "yahoo"
YAHOO_SCOPES = ("openid", "fspt-r")
YAHOO_SCOPE = " ".join(YAHOO_SCOPES)


class YahooOAuthError(RuntimeError):
    """Raised when Yahoo authorization, token exchange, or identity validation fails."""


def _require_oauth_settings(settings: Settings) -> tuple[str, str, str]:
    client_id = (settings.yahoo_client_id or "").strip()
    client_secret = (settings.yahoo_client_secret or "").strip()
    redirect_uri = (settings.yahoo_redirect_uri or "").strip()
    if not client_id or not client_secret or not redirect_uri:
        raise YahooOAuthError("Yahoo OAuth client ID, secret, and redirect URI must be configured")
    if not settings.oauth_token_encryption_key:
        raise TokenVaultUnavailable("OAuth token encryption is not configured")
    if not redirect_uri.startswith("https://"):
        raise YahooOAuthError("Yahoo OAuth redirect URI must use HTTPS")
    return client_id, client_secret, redirect_uri


def build_yahoo_authorization_url(
    session: Session,
    *,
    owner_id: str,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> str:
    """Create a short-lived state/nonce/PKCE transaction and return Yahoo's consent URL."""
    config = settings or get_settings()
    client_id, _, redirect_uri = _require_oauth_settings(config)
    issued_at = now or datetime.now(UTC)
    nonce = secrets.token_urlsafe(32)
    code_verifier = secrets.token_urlsafe(64)
    state = create_oauth_state(
        session,
        owner_id=owner_id,
        provider=YAHOO_PROVIDER,
        redirect_uri=redirect_uri,
        nonce=nonce,
        code_verifier=code_verifier,
        now=issued_at,
    )
    challenge = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode("ascii")).digest())
    code_challenge = challenge.rstrip(b"=").decode("ascii")
    query = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": YAHOO_SCOPE,
            "state": state,
            "nonce": nonce,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{YAHOO_AUTHORIZATION_ENDPOINT}?{query}"


def consume_denied_yahoo_authorization(
    session: Session,
    *,
    state: str,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> None:
    """Consume a denied consent response so the same state cannot be replayed."""
    config = settings or get_settings()
    _, _, redirect_uri = _require_oauth_settings(config)
    consume_oauth_state_for_callback(
        session,
        raw_state=state,
        provider=YAHOO_PROVIDER,
        redirect_uri=redirect_uri,
        now=now,
    )
    session.commit()


def complete_yahoo_oauth_callback(
    session: Session,
    *,
    state: str,
    code: str,
    settings: Settings | None = None,
    now: datetime | None = None,
    transport: httpx.BaseTransport | None = None,
    jwks_client_factory=None,
) -> str:
    """Exchange a one-time code, validate Yahoo's signed ID token, and vault the tokens.

    State is committed as consumed before the remote code exchange. A failed or
    interrupted exchange therefore requires a fresh authorization attempt.
    """
    config = settings or get_settings()
    client_id, client_secret, redirect_uri = _require_oauth_settings(config)
    if not state.strip() or not code.strip():
        raise YahooOAuthError("Yahoo callback is missing its authorization code or state")

    state_row = consume_oauth_state_for_callback(
        session,
        raw_state=state,
        provider=YAHOO_PROVIDER,
        redirect_uri=redirect_uri,
        now=now,
    )
    session.commit()
    if not state_row.nonce_sha256 or not state_row.code_verifier_ciphertext:
        raise InvalidOAuthState("Yahoo OAuth state is missing nonce or PKCE binding")
    code_verifier = decrypt_oauth_secret(state_row.code_verifier_ciphertext)

    try:
        with httpx.Client(
            timeout=8.0,
            follow_redirects=False,
            transport=transport,
        ) as client:
            response = client.post(
                YAHOO_TOKEN_ENDPOINT,
                data={
                    "grant_type": "authorization_code",
                    "redirect_uri": redirect_uri,
                    "code": code,
                    "code_verifier": code_verifier,
                },
                auth=(client_id, client_secret),
                headers={"Accept": "application/json"},
            )
            response.raise_for_status()
            token_payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise YahooOAuthError("Yahoo authorization-code exchange failed") from exc

    if not isinstance(token_payload, dict):
        raise YahooOAuthError("Yahoo returned an invalid token response")
    access_token = token_payload.get("access_token")
    refresh_token = token_payload.get("refresh_token")
    id_token = token_payload.get("id_token")
    if not all(
        isinstance(value, str) and value for value in (access_token, refresh_token, id_token)
    ):
        raise YahooOAuthError("Yahoo token response is missing a required token")

    try:
        jwks_factory = jwks_client_factory or PyJWKClient
        signing_key = jwks_factory(YAHOO_JWKS_URI, timeout=5).get_signing_key_from_jwt(id_token).key
        claims = jwt.decode(
            id_token,
            signing_key,
            algorithms=["ES256", "RS256"],
            audience=client_id,
            issuer=YAHOO_ISSUER,
            options={"require": ["exp", "iat", "iss", "aud", "sub", "nonce"]},
        )
    except jwt.PyJWTError as exc:
        raise YahooOAuthError("Yahoo ID token signature or claims could not be verified") from exc

    token_nonce = claims.get("nonce")
    nonce_digest = hashlib.sha256(str(token_nonce).encode("utf-8")).hexdigest()
    if not hmac.compare_digest(nonce_digest, state_row.nonce_sha256):
        raise YahooOAuthError("Yahoo ID token nonce does not match the authorization request")

    provider_user_id = claims.get("sub")
    if not isinstance(provider_user_id, str) or not provider_user_id.strip():
        raise YahooOAuthError("Yahoo ID token does not contain a valid subject")

    try:
        expires_in = int(token_payload.get("expires_in", 0))
    except (TypeError, ValueError) as exc:
        raise YahooOAuthError("Yahoo returned an invalid access-token lifetime") from exc
    if not 1 <= expires_in <= 86400:
        raise YahooOAuthError("Yahoo returned an out-of-range access-token lifetime")

    token_now = now or datetime.now(UTC)
    if token_now.tzinfo is None or token_now.utcoffset() is None:
        raise ValueError("OAuth callback time must be timezone-aware")
    token_now = token_now.astimezone(UTC)
    store_oauth_tokens(
        session,
        owner_id=state_row.owner_id,
        provider=YAHOO_PROVIDER,
        provider_user_id=provider_user_id,
        access_token=access_token,
        refresh_token=refresh_token,
        token_type=str(token_payload.get("token_type") or "Bearer"),
        scopes=list(YAHOO_SCOPES),
        expires_at=token_now + timedelta(seconds=expires_in),
    )
    return provider_user_id


def refresh_yahoo_access_token(
    session: Session,
    *,
    owner_id: str,
    provider_user_id: str,
    settings: Settings | None = None,
    now: datetime | None = None,
    transport: httpx.BaseTransport | None = None,
) -> dict:
    """Refresh one tenant's Yahoo token and persist any rotated refresh token."""
    config = settings or get_settings()
    client_id, client_secret, redirect_uri = _require_oauth_settings(config)
    tokens = load_oauth_tokens(
        session,
        owner_id=owner_id,
        provider=YAHOO_PROVIDER,
        provider_user_id=provider_user_id,
    )
    if tokens is None or not tokens.get("refresh_token"):
        raise YahooOAuthError("A Yahoo refresh token is not available; reconnect the account")

    try:
        with httpx.Client(
            timeout=8.0,
            follow_redirects=False,
            transport=transport,
        ) as client:
            response = client.post(
                YAHOO_TOKEN_ENDPOINT,
                data={
                    "grant_type": "refresh_token",
                    "redirect_uri": redirect_uri,
                    "refresh_token": tokens["refresh_token"],
                },
                auth=(client_id, client_secret),
                headers={"Accept": "application/json"},
            )
            response.raise_for_status()
            token_payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise YahooOAuthError("Yahoo access-token refresh failed") from exc

    if not isinstance(token_payload, dict):
        raise YahooOAuthError("Yahoo returned an invalid refresh response")
    access_token = token_payload.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise YahooOAuthError("Yahoo refresh response is missing an access token")
    try:
        expires_in = int(token_payload.get("expires_in", 0))
    except (TypeError, ValueError) as exc:
        raise YahooOAuthError("Yahoo returned an invalid access-token lifetime") from exc
    if not 1 <= expires_in <= 86400:
        raise YahooOAuthError("Yahoo returned an out-of-range access-token lifetime")

    refreshed_at = now or datetime.now(UTC)
    if refreshed_at.tzinfo is None or refreshed_at.utcoffset() is None:
        raise ValueError("OAuth refresh time must be timezone-aware")
    expires_at = refreshed_at.astimezone(UTC) + timedelta(seconds=expires_in)
    store_oauth_tokens(
        session,
        owner_id=owner_id,
        provider=YAHOO_PROVIDER,
        provider_user_id=provider_user_id,
        access_token=access_token,
        refresh_token=token_payload.get("refresh_token") or tokens["refresh_token"],
        token_type=str(token_payload.get("token_type") or tokens["token_type"]),
        scopes=tokens["scopes"],
        expires_at=expires_at,
    )
    return load_oauth_tokens(
        session,
        owner_id=owner_id,
        provider=YAHOO_PROVIDER,
        provider_user_id=provider_user_id,
    )
