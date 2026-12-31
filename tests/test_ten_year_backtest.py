from __future__ import annotations

import pytest

from scripts.build_ten_year_backtest_input import FIRST_TEST_SEASON, LAST_TEST_SEASON, PRIOR_SEASON
from scripts.run_ten_year_backtest import run_ten_year


def test_historical_window_is_ten_completed_seasons_plus_2026_to_date():
    assert (FIRST_TEST_SEASON, LAST_TEST_SEASON, PRIOR_SEASON) == (2016, 2026, 2015)


def test_runner_rejects_missing_or_reordered_seasons_before_model_execution():
    with pytest.raises(ValueError, match="contiguous seasons"):
        run_ten_year({
            "first_test_season": 2016,
            "last_test_season": 2026,
            "seasons": [{"season": 2016}, {"season": 2018}],
        })


def test_runner_rejects_wrong_start_or_end_year():
    with pytest.raises(ValueError, match="first_test_season"):
        run_ten_year({
            "first_test_season": 2021,
            "last_test_season": 2026,
            "seasons": [],
        })
