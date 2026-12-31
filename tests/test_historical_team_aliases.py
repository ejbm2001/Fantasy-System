from scripts.build_2026_backtest_input import canonical_team


def test_raiders_and_chargers_historical_aliases_match_old_schedule_ids():
    assert canonical_team("LV", 2016) == "OAK"
    assert canonical_team("LAC", 2019) == "SD"


def test_modern_raiders_and_chargers_ids_are_preserved_from_2020():
    assert canonical_team("LV", 2020) == "LV"
    assert canonical_team("LAC", 2020) == "LAC"


def test_other_team_ids_are_unchanged():
    assert canonical_team("KC", 2016) == "KC"
    assert canonical_team("BUF", 2026) == "BUF"
