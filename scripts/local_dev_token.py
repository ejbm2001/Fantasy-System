"""Create a short-lived JWT for local-only D.N.A. development testing."""

from __future__ import annotations

import os
import sys
import time

import jwt

from app.core.config import Settings


def create_local_dev_token(
    secret: str,
    *,
    issuer: str = "dna-auth",
    audience: str = "dna-api",
    subject: str = "dna-local-test-user",
    lifetime_seconds: int = 3600,
    now: int | None = None,
) -> str:
    issued_at = int(time.time()) if now is None else now
    return jwt.encode(
        {
            "sub": subject,
            "iss": issuer,
            "aud": audience,
            "iat": issued_at,
            "exp": issued_at + lifetime_seconds,
        },
        secret,
        algorithm="HS256",
    )


def main() -> int:
    if os.getenv("DNA_LOCAL_DEV_TOKEN_ALLOW") != "1":
        raise SystemExit(
            "Refusing to mint a token. Set DNA_LOCAL_DEV_TOKEN_ALLOW=1 for an intentional local test."
        )
    settings = Settings()
    if settings.app_env.lower() != "development":
        raise SystemExit("Local development tokens are disabled outside APP_ENV=development.")
    if not settings.jwt_secret or len(settings.jwt_secret) < 32:
        raise SystemExit("Set a unique JWT_SECRET of at least 32 characters in your local .env.")
    subject = os.getenv("DNA_LOCAL_DEV_TOKEN_SUBJECT", "dna-local-test-user").strip()
    if not subject or len(subject) > 160:
        raise SystemExit("DNA_LOCAL_DEV_TOKEN_SUBJECT must contain 1 to 160 characters.")
    print(
        create_local_dev_token(
            settings.jwt_secret,
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            subject=subject,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
