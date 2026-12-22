"""Strict HS256 bearer-token authentication for D.N.A. API routes."""
from __future__ import annotations
import base64
import hashlib
import hmac
import json
import time
from datetime import UTC, datetime
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.core.config import Settings, get_settings, secret_value
from app.schemas.identity import AuthenticatedUser

_bearer = HTTPBearer(auto_error=False)

class InvalidAccessToken(ValueError):
    pass

def _decode_segment(value: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except Exception as exc:
        raise InvalidAccessToken("malformed token") from exc

def decode_access_token(token: str, *, secret: str,
                        now: datetime | None = None) -> AuthenticatedUser:
    if not isinstance(token, str) or not secret:
        raise InvalidAccessToken("token or signing key is missing")
    parts = token.split(".")
    if len(parts) != 3:
        raise InvalidAccessToken("malformed token")
    header_raw, payload_raw, signature = parts
    try:
        header = json.loads(_decode_segment(header_raw))
        claims = json.loads(_decode_segment(payload_raw))
    except (json.JSONDecodeError, UnicodeDecodeError, TypeError) as exc:
        raise InvalidAccessToken("malformed token") from exc
    if not isinstance(header, dict) or header.get("alg") != "HS256" or header.get("typ") != "JWT":
        raise InvalidAccessToken("unsupported token algorithm")
    signed = f"{header_raw}.{payload_raw}".encode("ascii")
    expected = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).digest()
    supplied = _decode_segment(signature)
    if not hmac.compare_digest(expected, supplied):
        raise InvalidAccessToken("invalid token signature")
    if not isinstance(claims, dict) or claims.get("iss") != "dna" or claims.get("aud") != "dna-api":
        raise InvalidAccessToken("invalid token issuer or audience")
    current = now or datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    timestamp = current.timestamp()
    exp, iat = claims.get("exp"), claims.get("iat")
    if not isinstance(exp, (int, float)) or isinstance(exp, bool) or exp <= timestamp:
        raise InvalidAccessToken("token is expired or has no valid expiry")
    if not isinstance(iat, (int, float)) or isinstance(iat, bool) or iat > timestamp + 60:
        raise InvalidAccessToken("token issued-at time is invalid")
    if exp - iat > 3600:
        raise InvalidAccessToken("token lifetime exceeds one hour")
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject.strip() or len(subject) > 160:
        raise InvalidAccessToken("token subject is invalid")
    return AuthenticatedUser(user_id=subject)

def get_authenticated_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    secret = secret_value(settings.jwt_secret)
    if credentials is None or credentials.scheme.lower() != "bearer" or not secret:
        raise HTTPException(status_code=401, detail="Authentication required",
                            headers={"WWW-Authenticate": "Bearer"})
    try:
        return decode_access_token(credentials.credentials, secret=secret)
    except InvalidAccessToken as exc:
        raise HTTPException(status_code=401, detail="Invalid access token",
                            headers={"WWW-Authenticate": "Bearer"}) from exc
