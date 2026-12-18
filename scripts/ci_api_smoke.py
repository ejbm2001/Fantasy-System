"""Black-box smoke check for a running local D.N.A. API process.

This intentionally uses only the Python standard library so it can run in CI
without adding a test/runtime dependency. It verifies the live HTTP process,
health contract, and generated OpenAPI document; it does not contact providers.
"""

from __future__ import annotations

import json
import os
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

BASE_URL = os.environ.get("DNA_SMOKE_BASE_URL", "http://127.0.0.1:8765").rstrip("/")
HEALTH_PATH = "/health"
OPENAPI_PATH = "/openapi.json"


def get_json(path: str) -> dict:
    url = f"{BASE_URL}{path}"
    last_error: Exception | None = None
    for _ in range(30):
        try:
            with urlopen(url, timeout=2) as response:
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
    for required_path in ("/", HEALTH_PATH):
        if required_path not in paths:
            raise AssertionError(f"OpenAPI document is missing {required_path}")

    print(
        "API smoke passed: live HTTP process, health contract, and OpenAPI "
        f"({openapi['openapi']}) with {len(paths)} documented paths."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
