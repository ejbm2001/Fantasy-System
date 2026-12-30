from dna.yahoo_schedule import YahooScheduleParseError, parse_yahoo_team_matchups


def _xml(team_key, week="16", matchup_id="801", opponent="449.l.2"):
    return f"""<fantasy_content><team><team_key>{team_key}</team_key><matchups>
    <matchup><week>{week}</week><matchup_id>{matchup_id}</matchup_id><teams>
    <team><team_key>{team_key}</team_key></team><team><team_key>{opponent}</team_key></team>
    </teams></matchup></matchups></team></fantasy_content>"""


def test_combines_team_level_responses_and_deduplicates_same_matchup():
    a, b = "449.l.1", "449.l.2"
    result = parse_yahoo_team_matchups({a: _xml(a, opponent=b), b: _xml(b, opponent=a)}, [a, b], [16])
    assert result.complete
    assert len(result.matchups) == 1
    assert {result.matchups[0].home_team_key, result.matchups[0].away_team_key} == {a, b}


def test_reversed_duplicate_orientation_is_same_matchup():
    a, b = "449.l.1", "449.l.2"
    reverse = _xml(b, opponent=a).replace(
        f"<team><team_key>{b}</team_key></team><team><team_key>{a}</team_key></team>",
        f"<team><team_key>{a}</team_key></team><team><team_key>{b}</team_key></team>",
    )
    result = parse_yahoo_team_matchups({a: _xml(a, opponent=b), b: reverse}, [a, b], [16])
    assert result.complete
    assert len(result.matchups) == 1


def test_missing_team_response_fails_closed():
    a, b = "449.l.1", "449.l.2"
    result = parse_yahoo_team_matchups({a: _xml(a, opponent=b)}, [a, b], [16])
    assert not result.complete
    assert result.missing_team_responses == (b,)


def test_team_response_without_a_matchup_does_not_count_as_covered():
    a, b = "449.l.1", "449.l.2"
    empty = f"<fantasy_content><team><team_key>{b}</team_key><matchups /></team></fantasy_content>"
    result = parse_yahoo_team_matchups({a: _xml(a, opponent=b), b: empty}, [a, b], [16])
    assert not result.complete
    assert result.unmatched_team_keys == (b,)


def test_conflicting_duplicate_matchup_fails_closed():
    a, b, c = "449.l.1", "449.l.2", "449.l.3"
    result = parse_yahoo_team_matchups(
        {a: _xml(a, opponent=b), b: _xml(b, opponent=c)}, [a, b], [16]
    )
    assert not result.complete
    assert any("conflicting matchup" in item for item in result.conflicts)


def test_malformed_xml_raises():
    try:
        parse_yahoo_team_matchups({"449.l.1": "<broken"}, ["449.l.1"])
    except YahooScheduleParseError:
        pass
    else:
        raise AssertionError("expected malformed XML to fail")
