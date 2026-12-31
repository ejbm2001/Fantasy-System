from scripts.build_2026_backtest_input import canonical_team


def test_raiders_historical_alias_matches_old_schedule_ids():
    assert canonical_team("LV", 2016) == "OAK"
    assert canonical_team("LV", 2019) == "OAK"


def test_chargers_alias_changes_at_the_2017_relocation():
    assert canonical_team("LAC", 2016) == "SD"
    assert canonical_team("SD", 2017) == "LAC"
    assert canonical_team("SD", 2018) == "LAC"
    assert canonical_team("SD", 2019) == "LAC"
    assert canonical_team("LAC", 2017) == "LAC"
    assert canonical_team("LAC", 2020) == "LAC"


def test_modern_raiders_id_is_preserved_from_2020():
    assert canonical_team("LV", 2020) == "LV"
    assert canonical_team("LV", 2026) == "LV"


def test_other_team_ids_are_unchanged():
    assert canonical_team("KC", 2016) == "KC"
    assert canonical_team("BUF", 2026) == "BUF"
