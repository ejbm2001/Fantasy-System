"""Explicit Yahoo league allowlist for the user's initial D.N.A. setup.

Only the two configured NFL leagues are imported. All other Yahoo leagues are
ignored, and any identity mismatch for a configured league fails closed.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class YahooLeagueTarget:
    provider_league_id: str
    league_name: str
    provider_team_id: str
    season: int
    game_key: str = "470"


CONFIGURED_YAHOO_LEAGUES = (
    YahooLeagueTarget(
        provider_league_id="131831",
        league_name="Return of the Masters",
        provider_team_id="8",
        season=2026,
    ),
    YahooLeagueTarget(
        provider_league_id="1308208",
        league_name="House of Pain",
        provider_team_id="2",
        season=2026,
    ),
)


def select_configured_yahoo_leagues(
    league_refs: list[dict[str, str | None]],
    *,
    team_ids: dict[str, str],
    game_key: str,
) -> list[dict[str, str | None]]:
    """Return only the two configured leagues after exact ID/name/team/season checks."""
    targets = {target.provider_league_id: target for target in CONFIGURED_YAHOO_LEAGUES}
    if game_key.strip() != "470":
        raise ValueError("Configured Yahoo leagues require the 2026 NFL game key 470")

    found: dict[str, dict[str, str | None]] = {}
    for league_ref in league_refs:
        league_id = league_ref.get("league_id")
        if league_id not in targets:
            continue
        if league_id in found:
            raise ValueError("Yahoo returned a duplicate configured league identity")
        target = targets[league_id]
        if league_ref.get("league_key") != f"{target.game_key}.l.{target.provider_league_id}":
            raise ValueError("Yahoo configured league key does not match its exact league ID")
        if league_ref.get("name") != target.league_name:
            raise ValueError("Yahoo configured league name does not match the expected league")
        if league_ref.get("season") != str(target.season):
            raise ValueError("Yahoo configured league season does not match the expected season")
        if team_ids.get(league_id) != target.provider_team_id:
            raise ValueError("Authenticated Yahoo team ID does not match the configured league team")
        found[league_id] = league_ref

    missing = sorted(set(targets) - set(found))
    if missing:
        raise ValueError(
            "Yahoo account did not return every configured league and owned team: "
            + ", ".join(missing)
        )
    return [found[target.provider_league_id] for target in CONFIGURED_YAHOO_LEAGUES]
