"""Black-box smoke check for a running local D.N.A. API process.

This intentionally uses only the Python standard library so it can run in CI
without adding a test/runtime dependency. It verifies the live HTTP process,
health contract, OpenAPI document, and bearer-authentication boundary. It does
not contact external providers or establish live Yahoo/NFL-feed readiness.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE_URL = os.environ.get("DNA_SMOKE_BASE_URL", "http://127.0.0.1:8765").rstrip("/")
HEALTH_PATH = "/health"
OPENAPI_PATH = "/openapi.json"


def _b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def make_smoke_token(secret: str) -> str:
    now = int(time.time())
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode("utf-8"))
    claims = _b64url(
        json.dumps(
            {
                "sub": "ci-smoke-user",
                "iss": "dna-auth",
                "aud": "dna-api",
                "iat": now,
                "exp": now + 60,
            },
            separators=(",", ":"),
        ).encode("utf-8")
    )
    signing_input = f"{header}.{claims}".encode("ascii")
    signature = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header}.{claims}.{_b64url(signature)}"


def get_json(path: str, headers: dict[str, str] | None = None) -> dict:
    url = f"{BASE_URL}{path}"
    last_error: Exception | None = None
    for _ in range(30):
        try:
            request = Request(url, headers=headers or {})
            with urlopen(request, timeout=2) as response:
                if response.status != 200:
                    raise AssertionError(f"{path} returned HTTP {response.status}")
                payload = json.loads(response.read().decode("utf-8"))
                if not isinstance(payload, dict):
                    raise AssertionError(f"{path} did not return a JSON object")
                return payload
        except (URLError, TimeoutError, OSError) as exc:
            last_error = exc
            time.sleep(1)
    raise AssertionError(f"API did not become ready at {url}: {last_error}")


def assert_status(path: str, expected_status: int, headers: dict[str, str] | None = None) -> None:
    request = Request(f"{BASE_URL}{path}", headers=headers or {})
    try:
        with urlopen(request, timeout=5) as response:
            actual_status = response.status
    except HTTPError as exc:
        actual_status = exc.code
    if actual_status != expected_status:
        raise AssertionError(
            f"{path} returned HTTP {actual_status}; expected HTTP {expected_status}"
        )


def main() -> int:
    health = get_json(HEALTH_PATH)
    expected_health_fields = {
        "status",
        "service",
        "environment",
        "integrity_policy_version",
    }
    missing = expected_health_fields - health.keys()
    if missing:
        raise AssertionError(f"Health response missing fields: {sorted(missing)}")
    if health["status"] != "ok":
        raise AssertionError(f"Unexpected health status: {health['status']!r}")
    if not health["service"] or not health["integrity_policy_version"]:
        raise AssertionError("Health response has empty service or policy version")

    openapi = get_json(OPENAPI_PATH)
    if not str(openapi.get("openapi", "")).startswith("3."):
        raise AssertionError("OpenAPI document is missing a supported OpenAPI version")
    if not openapi.get("info", {}).get("title"):
        raise AssertionError("OpenAPI document is missing its API title")
    paths = openapi.get("paths", {})
    for required_path in ("/", HEALTH_PATH, "/v1/me"):
        if required_path not in paths:
            raise AssertionError(f"OpenAPI document is missing {required_path}")

    secret = os.environ.get("JWT_SECRET")
    if not secret or len(secret) < 32:
        raise AssertionError("CI smoke JWT_SECRET must be configured with at least 32 characters")
    assert_status("/v1/me", 401)
    token = make_smoke_token(secret)
    identity = get_json("/v1/me", {"Authorization": f"Bearer {token}"})
    if identity != {"user_id": "ci-smoke-user"}:
        raise AssertionError("Authenticated identity did not resolve from the signed JWT subject")
    header, claims, signature = token.split(".")
    tampered = f"{header}.{claims}.{'A' if signature[0] != 'A' else 'B'}{signature[1:]}"
    assert_status("/v1/me", 401, {"Authorization": f"Bearer {tampered}"})

    print(
        "API smoke passed: live HTTP process, health contract, OpenAPI "
        f"({openapi['openapi']}) with {len(paths)} documented paths, and "
        "valid/missing/invalid bearer-token checks."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
