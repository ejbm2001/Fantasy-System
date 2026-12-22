import base64, hashlib, hmac, json
from datetime import UTC, datetime, timedelta
import pytest
from app.services.auth import InvalidAccessToken, decode_access_token

def token(claims, secret="test-secret", header=None):
    header = header or {"alg":"HS256","typ":"JWT"}
    enc = lambda obj: base64.urlsafe_b64encode(json.dumps(obj,separators=(",",":")).encode()).decode().rstrip("=")
    first, second = enc(header), enc(claims)
    sig = hmac.new(secret.encode(), f"{first}.{second}".encode(), hashlib.sha256).digest()
    return f"{first}.{second}."+base64.urlsafe_b64encode(sig).decode().rstrip("=")

def claims(now):
    return {"iss":"dna","aud":"dna-api","sub":"tenant-a",
            "iat":now.timestamp(),"exp":(now+timedelta(minutes=20)).timestamp()}

def test_access_token_returns_authenticated_subject():
    now = datetime(2026,12,22,12,tzinfo=UTC)
    assert decode_access_token(token(claims(now)), secret="test-secret", now=now).user_id == "tenant-a"

@pytest.mark.parametrize("mutate", [
    lambda c: {**c,"iss":"other"},
    lambda c: {**c,"aud":"other"},
    lambda c: {**c,"sub":""},
    lambda c: {**c,"exp":0},
    lambda c: {**c,"exp":c["iat"]+7200},
])
def test_invalid_claims_fail_closed(mutate):
    now = datetime(2026,12,22,12,tzinfo=UTC)
    with pytest.raises(InvalidAccessToken):
        decode_access_token(token(mutate(claims(now))), secret="test-secret", now=now)

def test_bad_signature_and_unsupported_algorithm_fail_closed():
    now = datetime(2026,12,22,12,tzinfo=UTC)
    good = token(claims(now))
    with pytest.raises(InvalidAccessToken):
        decode_access_token(good, secret="wrong", now=now)
    with pytest.raises(InvalidAccessToken):
        decode_access_token(token(claims(now), header={"alg":"none","typ":"JWT"}),
                            secret="test-secret", now=now)

def test_naive_clock_is_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        decode_access_token("x", secret="secret", now=datetime(2026,12,22))
