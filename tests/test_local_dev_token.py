import time

import jwt
import pytest

from scripts.local_dev_token import create_local_dev_token, main


def test_local_dev_token_has_scoped_subject_and_one_hour_expiry():
    secret = "local-development-secret-that-is-long-enough"
    token = create_local_dev_token(
        secret,
        issuer="dna-auth",
        audience="dna-api",
        subject="dna-local-test-user",
        now=int(time.time()),
    )
    claims = jwt.decode(
        token,
        secret,
        algorithms=["HS256"],
        issuer="dna-auth",
        audience="dna-api",
    )
    assert claims["sub"] == "dna-local-test-user"
    assert claims["exp"] - claims["iat"] == 3600


def test_local_dev_token_cli_requires_explicit_opt_in(monkeypatch):
    monkeypatch.delenv("DNA_LOCAL_DEV_TOKEN_ALLOW", raising=False)
    with pytest.raises(SystemExit, match="DNA_LOCAL_DEV_TOKEN_ALLOW"):
        main()


def test_local_dev_token_cli_refuses_non_development_environment(monkeypatch):
    monkeypatch.setenv("DNA_LOCAL_DEV_TOKEN_ALLOW", "1")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("JWT_SECRET", "local-development-secret-that-is-long-enough")
    with pytest.raises(SystemExit, match="outside APP_ENV=development"):
        main()
