"""Fail-closed gate for the scheduled NFL refresh workflow."""
import os


def main() -> int:
    missing = []
    if not os.environ.get("SPORTSDATAIO_API_KEY"):
        missing.append("SPORTSDATAIO_API_KEY secret")
    if os.environ.get("SPORTSDATAIO_NFL_FEEDS_ENABLED", "").lower() != "true":
        missing.append("SPORTSDATAIO_NFL_FEEDS_ENABLED=true repository variable")
    if os.environ.get("SPORTSDATAIO_NFL_FEEDS_CONFIGURED", "").lower() != "true":
        missing.append("SPORTSDATAIO_NFL_FEEDS_CONFIGURED=true after licensed schema validation")
    if missing:
        print("NFL refresh safely skipped; missing gates: " + ", ".join(missing))
        return 0
    print("NFL refresh remains blocked: live endpoint mappings and the polling runner have not passed contract acceptance.")
    print("Do not enable live polling until licensed feed mappings and integration tests are committed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())