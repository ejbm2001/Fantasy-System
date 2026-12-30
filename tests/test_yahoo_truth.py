import unittest
from datetime import datetime, timezone

from dna.yahoo_schedule import YahooScheduleResult
from dna.yahoo_truth import YahooTruthParseError, parse_yahoo_league_truth

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
LEAGUE = "470.l.131831"
TEAMS = (f"{LEAGUE}.t.1", f"{LEAGUE}.t.2")
WEEK = 16


def settings_xml(num_teams="2"):
    return f"""<fantasy_content><league><league_key>{LEAGUE}</league_key>
    <num_teams>{num_teams}</num_teams><settings><scoring_type>head</scoring_type>
    <roster_positions><roster_position><position>QB</position><count>1</count>
    </roster_position><roster_position><position>WR</position><count>2</count>
    </roster_position></roster_positions><stat_modifiers><stats><stat>
    <stat_id>4</stat_id><value>6</value></stat></stats></stat_modifiers>
    </settings></league></fantasy_content>"""


def stat_categories_xml():
    return """<fantasy_content><game><game_key>470</game_key><stat_categories><stats>
    <stat><stat_id>4</stat_id><name>Passing Yards</name><display_name>Pass Yds</display_name>
    <sort_order>1</sort_order><stat_position_types><stat_position_type>
    <position_type>O</position_type></stat_position_type></stat_position_types></stat>
    </stats></stat_categories></game></fantasy_content>"""


def teams_xml():
    return f"""<fantasy_content><league><league_key>{LEAGUE}</league_key><teams>
    <team><team_key>{TEAMS[0]}</team_key><name>Alpha</name></team>
    <team><team_key>{TEAMS[1]}</team_key><name>Beta</name></team>
    </teams></league></fantasy_content>"""


def standings_xml():
    return f"""<fantasy_content><league><league_key>{LEAGUE}</league_key>
    <standings><teams>
    <team><team_key>{TEAMS[0]}</team_key><name>Alpha</name><team_standings>
    <rank>1</rank><playoff_seed>1</playoff_seed><wins>10</wins><losses>4</losses>
    <ties>0</ties><points_for>1500.2</points_for><points_against>1200.1</points_against>
    </team_standings></team>
    <team><team_key>{TEAMS[1]}</team_key><name>Beta</name><team_standings>
    <rank>2</rank><playoff_seed>2</playoff_seed><wins>9</wins><losses>5</losses>
    <ties>0</ties><points_for>1400</points_for><points_against>1300</points_against>
    </team_standings></team>
    </teams></standings></league></fantasy_content>"""


def roster_xml(team_key, player_key, name):
    return f"""<fantasy_content><team><team_key>{team_key}</team_key>
    <roster><week>{WEEK}</week><players><player><player_key>{player_key}</player_key>
    <name><full>{name}</full></name><primary_position>QB</primary_position><editorial_team_abbr>BUF</editorial_team_abbr>
    <eligible_positions><position>QB</position><position>W/R/T</position></eligible_positions>
    <selected_position><position>QB</position></selected_position><status>Healthy</status>
    </player></players></roster></team></fantasy_content>"""


def fixtures():
    payloads = {
        f"league/{LEAGUE}/settings": settings_xml(),
        f"league/{LEAGUE}/teams": teams_xml(),
        f"league/{LEAGUE}/standings": standings_xml(),
        "game/470/stat_categories": stat_categories_xml(),
        f"team/{TEAMS[0]}/roster;week={WEEK}": roster_xml(TEAMS[0], "p1", "Player One"),
        f"team/{TEAMS[1]}/roster;week={WEEK}": roster_xml(TEAMS[1], "p2", "Player Two"),
    }
    timestamps = {key: NOW for key in payloads}
    return payloads, timestamps


class YahooTruthParserTests(unittest.TestCase):
    def parse(self, payloads=None, timestamps=None, expected=TEAMS):
        default_payloads, default_times = fixtures()
        return parse_yahoo_league_truth(
            league_key=LEAGUE,
            expected_team_keys=expected,
            week=WEEK,
            payloads=default_payloads if payloads is None else payloads,
            retrieved_at=default_times if timestamps is None else timestamps,
        )

    def test_parses_verified_settings_rosters_standings_and_hashes(self):
        result = self.parse()
        self.assertTrue(result.settings_verified)
        self.assertEqual(result.scoring_type, "head")
        self.assertEqual(result.num_teams, 2)
        self.assertEqual(result.roster_positions, (("QB", 1), ("WR", 2)))
        self.assertEqual(result.scoring_modifiers, (("4", "6"),))
        self.assertEqual(result.stat_categories[0].name, "Passing Yards")
        self.assertEqual(result.scoring_rules[0].display_name, "Pass Yds")
        self.assertEqual(result.scoring_rules[0].value, "6")
        self.assertEqual(result.roster_team_keys, TEAMS)
        self.assertEqual(result.standings_team_keys, TEAMS)
        self.assertEqual(result.rosters[0].players[0].full_name, "Player One")
        self.assertEqual(result.rosters[0].players[0].eligible_positions, ("QB", "W/R/T"))
        self.assertEqual(result.rosters[0].players[0].nfl_team, "BUF")
        self.assertEqual(result.standings[0].rank, "1")
        self.assertEqual(len(result.payload_hashes), 6)

    def test_rejects_cross_league_settings_payload(self):
        payloads, times = fixtures()
        payloads[f"league/{LEAGUE}/settings"] = settings_xml().replace(
            LEAGUE, "470.l.1308208"
        )
        with self.assertRaisesRegex(YahooTruthParseError, "another league"):
            self.parse(payloads, times)

    def test_rejects_team_list_missing_expected_team(self):
        payloads, times = fixtures()
        payloads[f"league/{LEAGUE}/teams"] = teams_xml().replace(
            f"<team><team_key>{TEAMS[1]}</team_key><name>Beta</name></team>", ""
        )
        with self.assertRaisesRegex(YahooTruthParseError, "team list"):
            self.parse(payloads, times)

    def test_rejects_standings_coverage_missing(self):
        payloads, times = fixtures()
        payloads[f"league/{LEAGUE}/standings"] = standings_xml().replace(
            TEAMS[1], TEAMS[0]
        )
        with self.assertRaisesRegex(YahooTruthParseError, "standings"):
            self.parse(payloads, times)

    def test_rejects_roster_response_for_wrong_team(self):
        payloads, times = fixtures()
        payloads[f"team/{TEAMS[0]}/roster;week={WEEK}"] = roster_xml(
            TEAMS[1], "p1", "Player One"
        )
        with self.assertRaisesRegex(YahooTruthParseError, "exact team"):
            self.parse(payloads, times)

    def test_rejects_empty_or_duplicate_player_roster(self):
        payloads, times = fixtures()
        payloads[f"team/{TEAMS[0]}/roster;week={WEEK}"] = (
            f"<fantasy_content><team><team_key>{TEAMS[0]}</team_key>"
            "<roster><players/></roster></team></fantasy_content>"
        )
        with self.assertRaisesRegex(YahooTruthParseError, "empty or has duplicate"):
            self.parse(payloads, times)

    def test_rejects_wrong_league_size(self):
        payloads, times = fixtures()
        payloads[f"league/{LEAGUE}/settings"] = settings_xml("12")
        with self.assertRaisesRegex(YahooTruthParseError, "num_teams"):
            self.parse(payloads, times)


    def test_rejects_settings_without_scoring_modifiers(self):
        payloads, times = fixtures()
        payloads[f"league/{LEAGUE}/settings"] = settings_xml().replace(
            "<stat_id>4</stat_id><value>6</value>",
            ""
        )
        with self.assertRaisesRegex(YahooTruthParseError, "scoring modifiers"):
            self.parse(payloads, times)



    def test_rejects_duplicate_scoring_modifier_ids(self):
        payloads, times = fixtures()
        resource = f"league/{LEAGUE}/settings"
        payloads[resource] = settings_xml().replace(
            "</stat_modifiers>",
            "<stat><stat_id>4</stat_id><value>8</value></stat></stat_modifiers>"
        )
        with self.assertRaisesRegex(YahooTruthParseError, "duplicate Yahoo scoring modifier"):
            self.parse(payloads, times)

    def test_rejects_scoring_modifier_without_stat_category_mapping(self):
        payloads, times = fixtures()
        payloads["game/470/stat_categories"] = stat_categories_xml().replace(
            "<stat_id>4</stat_id>", "<stat_id>5</stat_id>"
        )
        with self.assertRaisesRegex(YahooTruthParseError, "unknown stat IDs"):
            self.parse(payloads, times)

    def test_rejects_stat_categories_for_wrong_game(self):
        payloads, times = fixtures()
        payloads["game/470/stat_categories"] = stat_categories_xml().replace(
            "<game_key>470</game_key>", "<game_key>461</game_key>"
        )
        with self.assertRaisesRegex(YahooTruthParseError, "another game"):
            self.parse(payloads, times)

    def test_rejects_roster_player_without_selected_position(self):
        payloads, times = fixtures()
        payloads[f"team/{TEAMS[0]}/roster;week={WEEK}"] = payloads[
            f"team/{TEAMS[0]}/roster;week={WEEK}"
        ].replace(
            "<selected_position><position>QB</position></selected_position>", ""
        )
        with self.assertRaisesRegex(YahooTruthParseError, "selected roster position"):
            self.parse(payloads, times)

    def test_converts_to_fail_closed_readiness_snapshot(self):
        result = self.parse()
        schedule = YahooScheduleResult((), TEAMS, TEAMS, (), (), ())
        snapshot = result.as_readiness_snapshot(schedule)
        self.assertEqual(snapshot.league_key, LEAGUE)
        self.assertEqual(snapshot.roster_team_keys, TEAMS)
        self.assertEqual(snapshot.standings_team_keys, TEAMS)
        self.assertFalse(snapshot.available_players_retrieved)


if __name__ == "__main__":
    unittest.main()
