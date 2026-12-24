import unittest
from datetime import datetime, timedelta, timezone

from dna.models import EvidenceStatus
from dna.shadow_readiness import (
    LeagueTruthSnapshot,
    NFLSourceSnapshot,
    evaluate_shadow_readiness,
)
from dna.yahoo_schedule import YahooMatchup, YahooScheduleResult

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
LEAGUE = "470.l.131831"
TEAMS = (f"{LEAGUE}.t.1", f"{LEAGUE}.t.2")


def schedule(complete=True):
    return YahooScheduleResult(
        matchups=(YahooMatchup(16, "m-16", TEAMS[0], TEAMS[1]),),
        requested_team_keys=TEAMS,
        teams_with_response=TEAMS,
        missing_team_responses=() if complete else (TEAMS[1],),
        unmatched_team_keys=() if complete else (TEAMS[1],),
        conflicts=(),
    )


def truth(**overrides):
    values = dict(
        league_key=LEAGUE,
        team_keys=TEAMS,
        settings_verified=True,
        roster_team_keys=TEAMS,
        standings_team_keys=TEAMS,
        available_players_retrieved=True,
        schedule=schedule(),
        retrieved_at=NOW - timedelta(minutes=5),
        scoring_points_checked=10,
        target_week_matchup_count=1,
    )
    values.update(overrides)
    return LeagueTruthSnapshot(**values)


def source(key, status=EvidenceStatus.INFERRED, **overrides):
    values = dict(
        source_key=key,
        evidence_status=status,
        retrieved_at=NOW - timedelta(minutes=5),
        record_count=25,
        complete=True,
        source_name=f"public-{key}",
    )
    values.update(overrides)
    return NFLSourceSnapshot(**values)


class ShadowReadinessTests(unittest.TestCase):
    def assess(self, **overrides):
        values = dict(
            league_key=LEAGUE,
            target_week=16,
            expected_team_keys=TEAMS,
            league_truth=truth(),
            nfl_sources=tuple(source(key) for key in (
                "injuries", "transactions", "usage", "weather", "markets", "contracts", "team_context"
            )),
            now=NOW,
        )
        values.update(overrides)
        return evaluate_shadow_readiness(**values)

    def test_complete_fresh_truth_and_sources_are_ready_with_inferred_warning(self):
        result = self.assess()
        self.assertTrue(result.ready)
        self.assertEqual(result.blockers, ())
        self.assertIn("nfl_source_is_inferred:injuries", result.warnings)

    def test_missing_league_truth_blocks(self):
        result = self.assess(league_truth=None)
        self.assertFalse(result.ready)
        self.assertIn("league_truth_snapshot_missing", result.blockers)

    def test_cross_league_truth_is_blocked(self):
        other = truth(league_key="470.l.1308208",
                      team_keys=("470.l.1308208.t.1", "470.l.1308208.t.2"),
                      roster_team_keys=("470.l.1308208.t.1", "470.l.1308208.t.2"),
                      standings_team_keys=("470.l.1308208.t.1", "470.l.1308208.t.2"),
                      schedule=YahooScheduleResult((), (), (), (), (), ()))
        result = self.assess(league_truth=other)
        self.assertIn("league_key_mismatch", result.blockers)
        self.assertIn("expected_team_set_mismatch", result.blockers)

    def test_missing_roster_or_player_pool_blocks(self):
        incomplete = truth(roster_team_keys=TEAMS[:1], available_players_retrieved=False)
        result = self.assess(league_truth=incomplete, require_available_players=True)
        self.assertIn("roster_coverage_incomplete", result.blockers)
        self.assertIn("available_player_pool_missing", result.blockers)

    def test_incomplete_schedule_blocks(self):
        result = self.assess(league_truth=truth(schedule=schedule(False)))
        self.assertIn("matchup_schedule_coverage_incomplete", result.blockers)

    def test_stale_league_truth_blocks(self):
        result = self.assess(league_truth=truth(retrieved_at=NOW - timedelta(days=2)))
        self.assertIn("league_truth_snapshot_stale", result.blockers)

    def test_missing_stale_empty_or_unknown_required_source_blocks(self):
        result = self.assess(nfl_sources=(source("injuries", EvidenceStatus.UNKNOWN,
                                                 record_count=0),
                                          source("contracts", retrieved_at=NOW - timedelta(days=2))))
        self.assertIn("nfl_source_evidence_unknown:injuries", result.blockers)
        self.assertIn("nfl_source_incomplete_or_empty:injuries", result.blockers)
        self.assertIn("nfl_source_stale:contracts", result.blockers)

    def test_invalid_cross_league_expected_keys_rejected(self):
        with self.assertRaisesRegex(ValueError, "belong"):
            self.assess(expected_team_keys=("470.l.1308208.t.1",))



    def test_insufficient_yahoo_scoring_validation_blocks(self):
        snapshot = truth()
        snapshot = LeagueTruthSnapshot(
            league_key=snapshot.league_key, team_keys=snapshot.team_keys,
            settings_verified=snapshot.settings_verified,
            roster_team_keys=snapshot.roster_team_keys,
            standings_team_keys=snapshot.standings_team_keys,
            available_players_retrieved=snapshot.available_players_retrieved,
            schedule=snapshot.schedule, retrieved_at=snapshot.retrieved_at,
            source=snapshot.source, scoring_points_checked=9,
        )
        result = self.assess(league_truth=snapshot)
        self.assertIn("yahoo_scoring_validation_sample_too_small", result.blockers)

    def test_yahoo_scoring_mismatch_blocks(self):
        snapshot = truth()
        snapshot = LeagueTruthSnapshot(
            league_key=snapshot.league_key, team_keys=snapshot.team_keys,
            settings_verified=snapshot.settings_verified,
            roster_team_keys=snapshot.roster_team_keys,
            standings_team_keys=snapshot.standings_team_keys,
            available_players_retrieved=snapshot.available_players_retrieved,
            schedule=snapshot.schedule, retrieved_at=snapshot.retrieved_at,
            source=snapshot.source, scoring_points_checked=20,
            scoring_points_mismatches=1,
        )
        result = self.assess(league_truth=snapshot)
        self.assertIn("yahoo_scoring_validation_mismatch", result.blockers)


    def test_incomplete_yahoo_scoring_validation_blocks(self):
        result = self.assess(league_truth=truth(scoring_points_checked=20, scoring_points_incomplete=1))
        self.assertIn("yahoo_scoring_validation_incomplete", result.blockers)

    def test_missing_target_week_matchups_blocks(self):
        result = self.assess(league_truth=truth(target_week_matchup_count=0))
        self.assertIn("target_week_matchups_missing", result.blockers)

    def test_incomplete_target_week_matchup_baseline_blocks(self):
        result = self.assess(league_truth=truth(
            target_week_matchup_count=6, target_week_matchup_incomplete_count=1
        ))
        self.assertIn("target_week_matchup_baseline_incomplete", result.blockers)

    def test_missing_team_standings_context_blocks(self):
        result = self.assess(nfl_sources=tuple(
            source(key) for key in (
                "injuries", "transactions", "usage", "weather", "markets", "contracts"
            )
        ))
        self.assertIn("required_nfl_source_missing:team_context", result.blockers)

    def test_future_timestamp_blocks(self):
        result = self.assess(nfl_sources=(source("injuries", retrieved_at=NOW + timedelta(minutes=1)),
                                          source("contracts")))
        self.assertIn("nfl_source_timestamp_in_future:injuries", result.blockers)


    def test_future_league_truth_timestamp_blocks(self):
        result = self.assess(league_truth=truth(retrieved_at=NOW + timedelta(seconds=1)))
        self.assertIn("league_truth_timestamp_in_future", result.blockers)

    def test_schedule_team_set_mismatch_blocks(self):
        mismatched = YahooScheduleResult(
            matchups=(), requested_team_keys=(TEAMS[0],),
            teams_with_response=(TEAMS[0],), missing_team_responses=(),
            unmatched_team_keys=(), conflicts=(),
        )
        result = self.assess(league_truth=truth(schedule=mismatched))
        self.assertIn("schedule_team_set_mismatch", result.blockers)

    def test_target_week_baseline_count_must_match_schedule(self):
        result = self.assess(league_truth=truth(target_week_matchup_count=2))
        self.assertIn("target_week_matchup_count_mismatch", result.blockers)

    def test_target_week_schedule_must_cover_every_team_exactly_once(self):
        incomplete = YahooScheduleResult(
            matchups=(YahooMatchup(16, "m-16", TEAMS[0], "470.l.131831.t.99"),),
            requested_team_keys=TEAMS,
            teams_with_response=TEAMS,
            missing_team_responses=(),
            unmatched_team_keys=(),
            conflicts=(),
        )
        result = self.assess(league_truth=truth(schedule=incomplete))
        self.assertIn("target_week_schedule_coverage_incomplete", result.blockers)

    def test_duplicate_target_week_matchup_is_rejected(self):
        duplicated = YahooScheduleResult(
            matchups=(
                YahooMatchup(16, "m-16a", TEAMS[0], TEAMS[1]),
                YahooMatchup(16, "m-16b", TEAMS[0], TEAMS[1]),
            ),
            requested_team_keys=TEAMS,
            teams_with_response=TEAMS,
            missing_team_responses=(),
            unmatched_team_keys=(),
            conflicts=(),
        )
        result = self.assess(league_truth=truth(schedule=duplicated))
        self.assertIn("target_week_schedule_coverage_incomplete", result.blockers)

    def test_duplicate_required_source_blocks(self):
        sources = tuple(source(key) for key in (
            "injuries", "transactions", "usage", "weather", "markets", "contracts", "team_context"
        )) + (source("injuries"),)
        result = self.assess(nfl_sources=sources)
        self.assertIn("duplicate_nfl_source:injuries", result.blockers)


if __name__ == "__main__":
    unittest.main()
