from scripts.run_defense_parameter_sweep import (
    CANDIDATES,
    DEFAULT,
    _key,
    choose_parameters,
)


def test_first_season_uses_frozen_default_without_prior_evidence():
    assert choose_parameters([]) == DEFAULT


def test_parameter_selection_uses_only_supplied_prior_season_scores():
    history = [
        {"season": 2016, "scores": {
            _key(CANDIDATES[0]): 5.0,
            _key(CANDIDATES[1]): 4.0,
            _key(CANDIDATES[2]): 6.0,
        }},
        {"season": 2017, "scores": {
            _key(CANDIDATES[0]): 3.0,
            _key(CANDIDATES[1]): 5.0,
            _key(CANDIDATES[2]): 7.0,
        }},
    ]
    assert choose_parameters(history) == CANDIDATES[0]


def test_parameter_selection_ignores_missing_scores_and_breaks_ties_stably():
    history = [{"season": 2016, "scores": {
        _key(CANDIDATES[0]): 4.0,
        _key(CANDIDATES[1]): 4.0,
        _key(CANDIDATES[2]): None,
    }}]
    assert choose_parameters(history) == CANDIDATES[0]
