import unittest
from datetime import datetime, timezone

from dna.yahoo_api import YahooFantasyReadOnlyClient
from dna.yahoo_api import YahooApiError

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
LEAGUE = "470.l.131831"
TEAMS = (f"{LEAGUE}.t.1", f"{LEAGUE}.t.2")
WEEK = 16


def xml_resources():
    return {
        f"league/{LEAGUE}/settings": f"""<fantasy_content><league><league_key>{LEAGUE}</league_key>
        <num_teams>2</num_teams><settings><scoring_type>head</scoring_type>
        <roster_positions><roster_position><position>QB</position><count>1</count>
        </roster_position></roster_positions><stat_modifiers><stats><stat>
        <stat_id>4</stat_id><value>6</value></stat></stats></stat_modifiers></settings></league></fantasy_content>""",
        f"league/{LEAGUE}/teams": f"""<fantasy_content><league><league_key>{LEAGUE}</league_key>
        <teams><team><team_key>{TEAMS[0]}</team_key></team>
        <team><team_key>{TEAMS[1]}</team_key></team></teams></league></fantasy_content>""",
        f"league/{LEAGUE}/standings": f"""<fantasy_content><league><league_key>{LEAGUE}</league_key>
        <standings><teams><team><team_key>{TEAMS[0]}</team_key><team_standings><rank>1</rank>
        </team_standings></team><team><team_key>{TEAMS[1]}</team_key><team_standings><rank>2</rank>
        </team_standings></team></teams></standings></league></fantasy_content>""",
        "game/470/stat_categories": """<fantasy_content><game><game_key>470</game_key>
        <stat_categories><stats><stat><stat_id>4</stat_id><name>Passing Yards</name>
        <display_name>Pass Yds</display_name><position_type>O</position_type></stat>
        </stats></stat_categories></game></fantasy_content>""",
        f"team/{TEAMS[0]}/roster;week={WEEK}": f"""<fantasy_content><team><team_key>{TEAMS[0]}</team_key>
        <roster><players><player><player_key>p1</player_key><name><full>Player One</full></name>
        <primary_position>QB</primary_position><editorial_team_abbr>BUF</editorial_team_abbr><eligible_positions><position>QB</position>
        </eligible_positions><selected_position><position>QB</position></selected_position></player></players></roster></team></fantasy_content>""",
        f"team/{TEAMS[1]}/roster;week={WEEK}": f"""<fantasy_content><team><team_key>{TEAMS[1]}</team_key>
        <roster><players><player><player_key>p2</player_key><name><full>Player Two</full></name>
        <primary_position>QB</primary_position><eligible_positions><position>QB</position>
        </eligible_positions><selected_position><position>QB</position></selected_position></player></players></roster></team></fantasy_content>""",
    }


class YahooNormalizedTruthClientTests(unittest.TestCase):
    def test_fetches_and_normalizes_all_league_truth_resources(self):
        resources = xml_resources()
        calls = []
        client = YahooFantasyReadOnlyClient(
            "runtime-token",
            transport=lambda url, token, timeout: calls.append((url, token)) or next(
                value for path, value in resources.items() if url.endswith("/" + path)
            ),
            clock=lambda: NOW,
        )
        result = client.fetch_normalized_league_truth(LEAGUE, TEAMS, WEEK)
        self.assertEqual(len(calls), 6)
        self.assertEqual(result.team_keys, TEAMS)
        self.assertEqual(result.roster_team_keys, TEAMS)
        self.assertEqual(result.standings_team_keys, TEAMS)
        self.assertEqual(result.rosters[0].players[0].full_name, "Player One")
        self.assertTrue(result.settings_verified)
        self.assertEqual(result.scoring_rules[0].name, "Passing Yards")
        self.assertTrue(all(token == "runtime-token" for _, token in calls))

    def test_rejects_cross_league_team_key_before_network(self):
        calls = []
        client = YahooFantasyReadOnlyClient(
            "runtime-token",
            transport=lambda *args: calls.append(args) or "",
            clock=lambda: NOW,
        )
        with self.assertRaisesRegex(ValueError, "requested Yahoo league"):
            client.fetch_normalized_league_truth(
                LEAGUE, (TEAMS[0], "470.l.1308208.t.2"), WEEK
            )
        self.assertEqual(calls, [])

    def test_fails_closed_when_one_roster_request_fails(self):
        resources = xml_resources()
        def transport(url, token, timeout):
            if url.endswith(f"team/{TEAMS[1]}/roster;week={WEEK}"):
                raise OSError("private transport error")
            return next(value for path, value in resources.items() if url.endswith("/" + path))
        client = YahooFantasyReadOnlyClient(
            "runtime-token", transport=transport, clock=lambda: NOW
        )
        with self.assertRaisesRegex(YahooApiError, "truth request failed"):
            client.fetch_normalized_league_truth(LEAGUE, TEAMS, WEEK)


if __name__ == "__main__":
    unittest.main()
