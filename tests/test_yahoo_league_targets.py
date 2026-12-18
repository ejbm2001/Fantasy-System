import pytest

from app.services.yahoo_league_targets import (
    CONFIGURED_YAHOO_LEAGUES,
    select_configured_yahoo_leagues,
)


def refs():
    return [
        {
            "league_key": "470.l.131831",
            "league_id": "131831",
            "name": "Return of the Masters",
            "season": "2026",
        },
        {
            "league_key": "470.l.1308208",
            "league_id": "1308208",
            "name": "House of Pain",
            "season": "2026",
        },
        {
            "league_key": "470.l.999999",
            "league_id": "999999",
            "name": "Unrelated league",
            "season": "2026",
        },
    ]


def test_only_the_two_configured_yahoo_leagues_are_selected():
    selected = select_configured_yahoo_leagues(
        refs(),
        team_ids={"131831": "8", "1308208": "2", "999999": "7"},
        game_key="470",
    )
    assert [item["league_id"] for item in selected] == ["131831", "1308208"]
    assert len(CONFIGURED_YAHOO_LEAGUES) == 2


@pytest.mark.parametrize(
    ("league_id", "field", "value", "team_ids", "message"),
    [
        ("131831", "name", "Other league", {"131831": "8", "1308208": "2"}, "name"),
        ("131831", "league_key", "470.l.999999", {"131831": "8", "1308208": "2"}, "key"),
        ("131831", "season", "2025", {"131831": "8", "1308208": "2"}, "season"),
        ("131831", None, None, {"131831": "99", "1308208": "2"}, "team ID"),
    ],
)
def test_configured_league_identity_mismatches_fail_closed(
    league_id, field, value, team_ids, message
):
    payload = refs()[:2]
    if field is not None:
        next(item for item in payload if item["league_id"] == league_id)[field] = value
    with pytest.raises(ValueError, match=message):
        select_configured_yahoo_leagues(payload, team_ids=team_ids, game_key="470")


def test_missing_configured_league_fails_closed():
    with pytest.raises(ValueError, match="every configured league"):
        select_configured_yahoo_leagues(
            refs()[:1],
            team_ids={"131831": "8"},
            game_key="470",
        )


def test_non_2026_nfl_game_key_is_rejected():
    with pytest.raises(ValueError, match="game key 470"):
        select_configured_yahoo_leagues(
            refs()[:2],
            team_ids={"131831": "8", "1308208": "2"},
            game_key="nfl",
        )
