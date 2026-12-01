"""Read-only normalization of Yahoo Fantasy league settings payloads.

This module does not perform HTTP requests or OAuth. It accepts a decoded Yahoo
league response and emits a versioned, provenance-aware configuration snapshot.
"""

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class YahooLeagueSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = "yahoo"
    provider_league_id: str = Field(min_length=1, max_length=160)
    name: str | None = None
    season: int = Field(ge=2000, le=2100)
    configuration_version: int = 1
    configuration: dict[str, Any]
    field_states: dict[str, str]
    observed_fields: list[str]
    retrieved_at: datetime


def _walk(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def _league_node(payload: dict[str, Any]) -> dict[str, Any]:
    """Find the Yahoo league object in either a direct node or API envelope."""
    candidates = list(_walk(payload))
    for candidate in candidates:
        if (
            candidate.get("league_key") is not None
            or candidate.get("league_id") is not None
        ) and ("settings" in candidate or "name" in candidate):
            return candidate
    raise ValueError("Yahoo payload does not contain a recognizable league object")


def _find_nested(value: Any, key: str) -> Any:
    if isinstance(value, dict):
        if key in value:
            return value[key]
        for child in value.values():
            found = _find_nested(child, key)
            if found is not None:
                return found
    elif isinstance(value, list):
        for child in value:
            found = _find_nested(child, key)
            if found is not None:
                return found
    return None


def _flatten_settings(value: Any) -> dict[str, Any]:
    """Yahoo's JSON format may wrap settings in arrays of one-key objects."""
    merged: dict[str, Any] = {}
    for node in _walk(value):
        for key, child in node.items():
            if key not in merged and not isinstance(child, (dict, list)):
                merged[key] = child
    return merged


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _normalize_roster_positions(raw: Any) -> list[dict[str, Any]]:
    positions = []
    for item in _as_list(raw):
        if not isinstance(item, dict):
            continue
        position = item.get("position")
        count = item.get("count")
        if position is None:
            continue
        try:
            normalized_count = int(count) if count is not None else None
        except (TypeError, ValueError):
            normalized_count = None
        positions.append({"position": str(position), "count": normalized_count})
    return positions


def _normalize_scoring(raw: Any) -> list[dict[str, Any]]:
    categories = []
    for item in _as_list(raw):
        if not isinstance(item, dict):
            continue
        stat = item.get("stat") if isinstance(item.get("stat"), dict) else item
        stat_id = stat.get("stat_id")
        name = stat.get("name")
        value = stat.get("value", item.get("value"))
        if stat_id is None and name is None:
            continue
        categories.append(
            {
                "stat_id": str(stat_id) if stat_id is not None else None,
                "name": str(name) if name is not None else None,
                "value": value,
            }
        )
    return categories


def parse_yahoo_league(
    payload: dict[str, Any], *, retrieved_at: datetime, source_authenticated: bool = False
) -> YahooLeagueSnapshot:
    """Normalize a decoded Yahoo league response without inventing absent settings."""
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("Yahoo retrieval timestamp must include a timezone")

    league = _league_node(payload)
    settings_payload = league.get("settings")
    if settings_payload is None:
        settings_payload = _find_nested(payload, "settings")
    settings = _flatten_settings(settings_payload or {})
    league_id = league.get("league_id")
    if league_id is None and league.get("league_key") is not None:
        league_id = str(league["league_key"]).rsplit(".", 1)[-1]
    if league_id is None or not str(league_id).strip():
        raise ValueError("Yahoo league identifier is missing")

    roster_raw = _find_nested(settings_payload or {}, "roster_position")
    if roster_raw is None:
        roster_raw = _find_nested(settings_payload or {}, "roster_positions")
    scoring_raw = _find_nested(settings_payload or {}, "stat")
    if scoring_raw is None:
        scoring_raw = _find_nested(settings_payload or {}, "scoring_categories")
    roster = _normalize_roster_positions(roster_raw)
    scoring = _normalize_scoring(scoring_raw)
    field_values = {
        "roster_positions": roster if roster else None,
        "scoring_type": settings.get("scoring_type"),
        "scoring_categories": scoring if scoring else None,
        "num_teams": settings.get("num_teams"),
        "playoff_start_week": settings.get("playoff_start_week"),
        "num_playoff_teams": settings.get("num_playoff_teams"),
        "uses_playoff_reseeding": settings.get("uses_playoff_reseeding"),
    }
    observed_fields = [key for key, value in field_values.items() if value is not None]
    # A decoded payload alone is not proof of source authenticity. The caller may
    # mark fields verified only after an authenticated, tenant-bound provider fetch.
    field_states = {
        key: "verified" if source_authenticated and value is not None else "unknown"
        for key, value in field_values.items()
    }
    configuration = {
        key: value for key, value in field_values.items() if value is not None
    }
    season = league.get("season")
    if season is None:
        raise ValueError("Yahoo league season is missing")
    try:
        season_number = int(season)
    except (TypeError, ValueError) as exc:
        raise ValueError("Yahoo league season is invalid") from exc

    return YahooLeagueSnapshot(
        provider_league_id=str(league_id),
        name=str(league["name"]) if league.get("name") is not None else None,
        season=season_number,
        configuration=configuration,
        field_states=field_states,
        observed_fields=observed_fields,
        retrieved_at=retrieved_at.astimezone(UTC),
    )
