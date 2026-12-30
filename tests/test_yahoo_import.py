from datetime import UTC, datetime

import pytest

from app.services.yahoo_import import parse_yahoo_league

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)


@pytest.fixture
def yahoo_payload():
    return {
        "fantasy_content": {
            "league": [
                {
                    "league_key": "470.l.131831",
                    "league_id": "131831",
                    "name": "Return of the Masters",
                    "season": "2026",
                },
                {
                    "settings": [
                        {
                            "roster_positions": {
                                "roster_position": [
                                    {"position": "QB", "count": "1"},
                                    {"position": "WR", "count": "2"},
                                    {"position": "RB", "count": "2"},
                                ]
                            }
                        },
                        {
                            "scoring_type": "head",
                            "num_teams": "12",
                            "playoff_start_week": "15",
                            "num_playoff_teams": "6",
                            "uses_playoff_reseeding": "1",
                            "stat_categories": {
                                "stats": {
                                    "stat": [
                                        {
                                            "stat": {
                                                "stat_id": " passing_touchdowns ",
                                                "name": "Passing Touchdowns",
                                            },
                                            "value": "6",
                                        }
                                    ]
                                }
                            },
                        },
                    ]
                },
            ]
        }
    }


def test_parse_yahoo_league_envelope_and_nested_settings(yahoo_payload):
    result = parse_yahoo_league(yahoo_payload, retrieved_at=NOW)
    assert result.provider == "yahoo"
    assert result.provider_league_id == "131831"
    assert result.name == "Return of the Masters"
    assert result.season == 2026
    assert result.configuration["roster_positions"] == [
        {"position": "QB", "count": 1},
        {"position": "WR", "count": 2},
        {"position": "RB", "count": 2},
    ]
    assert result.configuration["scoring_categories"][0]["value"] == "6"
    assert result.configuration["playoff_start_week"] == "15"
    assert result.configuration["num_teams"] == 12
    assert result.field_states["roster_positions"] == "unknown"
    assert "roster_positions" in result.observed_fields
    assert all(state == "unknown" for state in result.field_states.values())
    assert result.retrieved_at == NOW


def test_missing_settings_remain_unknown_not_guessed():
    payload = {
        "fantasy_content": {
            "league": {
                "league_id": "123",
                "name": "Test",
                "season": 2026,
                "settings": {},
            }
        }
    }
    result = parse_yahoo_league(payload, retrieved_at=NOW)
    assert result.configuration == {}
    assert all(state == "unknown" for state in result.field_states.values())


def test_rejects_missing_league_identity_and_naive_timestamp():
    with pytest.raises(ValueError, match="recognizable league"):
        parse_yahoo_league({}, retrieved_at=NOW)
    payload = {
        "league": {
            "league_id": "123",
            "name": "Test",
            "season": 2026,
            "settings": {},
        }
    }
    with pytest.raises(ValueError, match="timezone"):
        parse_yahoo_league(payload, retrieved_at=datetime(2026, 12, 1, 12))


def test_extract_yahoo_user_leagues_and_owned_team_ids():
    from app.services.yahoo_import import (
        extract_yahoo_league_refs,
        extract_yahoo_user_team_ids,
    )

    leagues = {
        "fantasy_content": {
            "users": [
                {
                    "user": [
                        {"guid": "private-guid"},
                        {
                            "games": [
                                {
                                    "game": [
                                        {"game_key": "470", "season": "2026"},
                                        {
                                            "leagues": [
                                                {
                                                    "league": [
                                                        {
                                                            "league_key": "470.l.131831",
                                                            "league_id": "131831",
                                                            "name": "Return of the Masters",
                                                            "season": "2026",
                                                        }
                                                    ]
                                                }
                                            ]
                                        },
                                    ]
                                }
                            ]
                        },
                    ]
                }
            ]
        }
    }
    teams = {
        "fantasy_content": {
            "users": [
                {
                    "user": [
                        {
                            "games": [
                                {
                                    "game": [
                                        {"game_key": "470"},
                                        {
                                            "teams": [
                                                {
                                                    "team": [
                                                        {
                                                            "team_key": "470.l.131831.t.8",
                                                            "name": "BRUNO BOYS",
                                                        }
                                                    ]
                                                }
                                            ]
                                        },
                                    ]
                                }
                            ]
                        }
                    ]
                }
            ]
        }
    }
    assert extract_yahoo_league_refs(leagues) == [
        {
            "league_key": "470.l.131831",
            "league_id": "131831",
            "name": "Return of the Masters",
            "season": "2026",
        }
    ]
    assert extract_yahoo_user_team_ids(teams) == {"131831": "8"}


def test_league_and_team_extractors_ignore_malformed_keys():
    from app.services.yahoo_import import (
        extract_yahoo_league_refs,
        extract_yahoo_user_team_ids,
    )

    payload = {
        "items": [
            {"league_key": "evil.l.123"},
            {"league_key": "470.l.abc"},
            {"team_key": "evil.l.2.t.8"},
            {"team_key": "1.l.2.t.bad"},
        ]
    }
    assert extract_yahoo_league_refs(payload) == []
    assert extract_yahoo_user_team_ids(payload) == {}


def test_parse_yahoo_league_reads_top_level_team_count_and_normalizes_integer():
    payload = {
        "fantasy_content": {
            "league": [
                {
                    "league_key": "470.l.131831",
                    "league_id": "131831",
                    "name": "Return of the Masters",
                    "season": "2026",
                    "num_teams": "12",
                    "settings": {},
                }
            ]
        }
    }
    result = parse_yahoo_league(payload, retrieved_at=NOW)
    assert result.configuration["num_teams"] == 12
    assert isinstance(result.configuration["num_teams"], int)


@pytest.mark.parametrize("invalid_count", [True, 1, 21, 33, "not-a-number"])
def test_parse_yahoo_league_rejects_invalid_team_count(invalid_count):
    payload = {
        "league": {
            "league_id": "131831",
            "name": "Return of the Masters",
            "season": 2026,
            "num_teams": invalid_count,
            "settings": {},
        }
    }
    with pytest.raises(ValueError, match="team count"):
        parse_yahoo_league(payload, retrieved_at=NOW)
