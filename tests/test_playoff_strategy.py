import pytest

from app.services.playoff_strategy import build_playoff_week_plan


def test_top_two_bye_makes_week_16_must_win_and_week_17_conditional():
    plan = build_playoff_week_plan([15, 16, 17], bye_weeks=[15])
    by_week = {item["week"]: item for item in plan}

    assert by_week[14]["role"] == "preparation"
    assert by_week[15]["role"] == "bye"
    assert by_week[16]["role"] == "must_win"
    assert by_week[16]["priority_order"] == 1
    assert by_week[17]["role"] == "championship_if_advanced"
    assert by_week[17]["priority_order"] == 2


def test_team_without_first_round_bye_must_win_week_15():
    plan = build_playoff_week_plan([15, 16, 17], bye_weeks=[])
    by_week = {item["week"]: item["role"] for item in plan}

    assert by_week[14] == "preparation"
    assert by_week[15] == "must_win"
    assert by_week[16] == "conditional_on_advancing"
    assert by_week[17] == "championship_if_advanced"


@pytest.mark.parametrize(
    ("playoff_weeks", "bye_weeks"),
    [
        ([], []),
        ([15, 15, 16], []),
        ([15, 16], [14]),
        ([15], [15]),
        ([0, 15], []),
    ],
)
def test_invalid_playoff_paths_fail_closed(playoff_weeks, bye_weeks):
    with pytest.raises(ValueError):
        build_playoff_week_plan(playoff_weeks, bye_weeks=bye_weeks)
