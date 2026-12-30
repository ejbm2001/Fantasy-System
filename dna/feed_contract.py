"""Fail-closed validation for licensed SportsDataIO NFL feed contracts.

No endpoint or JSON field mapping is inferred here. A contract must be reviewed
against an authorized vendor data dictionary and sanitized response fixtures.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
import re
from urllib.parse import urlsplit

from .http_adapter import JsonFeedConfig
from .models import EventKind, EvidenceStatus

ALLOWED_HOST = "api.sportsdata.io"
ALLOWED_PATH_PREFIX = "/v3/nfl/"
REQUIRED_FEEDS = {"injuries", "depth_charts", "transactions"}
REQUIRED_MAPPING_KEYS = {
    "records", "record_id", "player_name", "team", "occurred_at", "statement"
}


@dataclass(frozen=True)
class ValidatedFeedContract:
    name: str
    config: JsonFeedConfig


def _path(value: object, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value or any(
        not isinstance(part, str) or not part.strip() for part in value
    ):
        raise ValueError(f"{field} must be a non-empty array of field-name strings")
    return tuple(value)


def validate_feed_contract_document(document: object) -> tuple[ValidatedFeedContract, ...]:
    """Validate the complete checked-in contract; never accepts arbitrary hosts."""
    if not isinstance(document, Mapping):
        raise ValueError("feed contract root must be an object")
    if document.get("contract_version") != 1:
        raise ValueError("unsupported feed contract version")
    if document.get("provider") != "sportsdataio":
        raise ValueError("provider must be sportsdataio")
    if document.get("licensed_access_confirmed") is not True:
        raise ValueError("licensed_access_confirmed must be true")
    if document.get("schema_reviewed") is not True:
        raise ValueError("schema_reviewed must be true")
    feeds = document.get("feeds")
    if not isinstance(feeds, list):
        raise ValueError("feeds must be an array")

    names: set[str] = set()
    validated: list[ValidatedFeedContract] = []
    for index, item in enumerate(feeds):
        if not isinstance(item, Mapping):
            raise ValueError(f"feed at index {index} must be an object")
        allowed_feed_keys = {"name", "endpoint_url", "event_kind", "mapping", "since_query_parameter"}
        if set(item) - allowed_feed_keys:
            raise ValueError(f"feed at index {index} has unknown keys")
        name = item.get("name")
        if name not in REQUIRED_FEEDS or name in names:
            raise ValueError(f"feed at index {index} has unknown or duplicate name")
        names.add(name)

        endpoint = item.get("endpoint_url")
        if not isinstance(endpoint, str):
            raise ValueError(f"{name}: endpoint_url is required")
        parts = urlsplit(endpoint)
        if (
            parts.scheme != "https" or parts.hostname != ALLOWED_HOST
            or parts.username is not None or parts.password is not None
            or parts.port not in (None, 443) or parts.query or parts.fragment
            or not parts.path.startswith(ALLOWED_PATH_PREFIX)
        ):
            raise ValueError(f"{name}: endpoint must be a clean HTTPS SportsDataIO NFL URL")

        try:
            event_kind = EventKind(item.get("event_kind"))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name}: unsupported event_kind") from exc
        since_parameter = item.get("since_query_parameter")
        if since_parameter is not None and (
            not isinstance(since_parameter, str)
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", since_parameter)
        ):
            raise ValueError(f"{name}: since_query_parameter must be a simple documented query-parameter name")

        mapping = item.get("mapping")
        if not isinstance(mapping, Mapping) or set(mapping) - (REQUIRED_MAPPING_KEYS | {"source_url"}):
            raise ValueError(f"{name}: mapping has missing or unknown keys")
        missing = REQUIRED_MAPPING_KEYS - set(mapping)
        if missing:
            raise ValueError(f"{name}: mapping is missing {', '.join(sorted(missing))}")
        paths = {key: _path(mapping[key], f"{name}.mapping.{key}") for key in REQUIRED_MAPPING_KEYS}
        source_url_path = (
            _path(mapping["source_url"], f"{name}.mapping.source_url")
            if "source_url" in mapping else None
        )
        config = JsonFeedConfig(
            source_name=f"sportsdataio_{name}",
            endpoint_url=endpoint,
            records_path=paths["records"],
            source_record_id_path=paths["record_id"],
            player_name_path=paths["player_name"],
            team_path=paths["team"],
            occurred_at_path=paths["occurred_at"],
            statement_path=paths["statement"],
            source_url_path=source_url_path,
            event_kind=event_kind,
            evidence_status=EvidenceStatus.VERIFIED,
            auth_header="Ocp-Apim-Subscription-Key",
            since_query_parameter=since_parameter,
        )
        validated.append(ValidatedFeedContract(name=name, config=config))

    if names != REQUIRED_FEEDS:
        missing = ", ".join(sorted(REQUIRED_FEEDS - names))
        raise ValueError(f"feed contract must define all required feeds; missing: {missing}")
    return tuple(validated)


def load_feed_contract(path: str | Path) -> tuple[ValidatedFeedContract, ...]:
    """Load and validate a JSON contract without logging its contents."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("feed contract file is missing or invalid JSON") from exc
    return validate_feed_contract_document(document)
