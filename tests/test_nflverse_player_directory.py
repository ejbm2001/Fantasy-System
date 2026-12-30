from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import NFLPlayerRow, PlayerCrosswalkRow
from app.integrations.nflverse_player_directory import (
    PlayerDirectoryError,
    import_ffverse_player_id_bridge,
    import_nflverse_player_directory,
    fetch_ffverse_player_id_bridge_with_revision,
    parse_ffverse_player_id_bridge,
    parse_nflverse_player_directory,
)
from app.services.player_identity import resolve_canonical_player_id

NOW = datetime(2026, 12, 18, 12, tzinfo=UTC)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def test_nflverse_directory_parser_requires_gsis_and_ignores_non_gsis_rows():
    rows = parse_nflverse_player_directory(
        "gsis_id,display_name,position,latest_team,status\n"
        "00-0039999,Test Receiver,WR,BUF,ACT\n"
        "NA,College Prospect,WR,NA,NA\n",
        retrieved_at=NOW,
    )
    assert rows == [{
        "gsis_id": "00-0039999",
        "full_name": "Test Receiver",
        "position": "WR",
        "team": "BUF",
        "status": "act",
    }]


def test_nflverse_directory_skips_incomplete_rows_and_uses_name_components():
    rows = parse_nflverse_player_directory(
        "gsis_id,display_name,first_name,last_name,position,latest_team,status\n"
        "gsis-1,,Test,Receiver,WR,BUF,ACT\n"
        "gsis-2,Placeholder,,,NA,NA,NA\n",
        retrieved_at=NOW,
    )
    assert rows == [{
        "gsis_id": "gsis-1",
        "full_name": "Test Receiver",
        "position": "WR",
        "team": "BUF",
        "status": "act",
    }]


def test_nflverse_directory_rejects_missing_columns_and_duplicate_gsis_ids():
    with pytest.raises(PlayerDirectoryError, match="missing required columns"):
        parse_nflverse_player_directory("display_name,position\nPlayer,WR\n")
    duplicate = (
        "gsis_id,display_name,position\n"
        "gsis-1,Player One,WR\n"
        "gsis-1,Player Two,RB\n"
    )
    with pytest.raises(PlayerDirectoryError, match="duplicate GSIS"):
        parse_nflverse_player_directory(duplicate)


def test_ffverse_bridge_parser_keeps_provider_ids_as_strings_and_skips_na():
    # Header mirrors the published DynastyProcess/ffverse CSV schema.
    sample = (
        "mfl_id,sportradar_id,fantasypros_id,gsis_id,pff_id,sleeper_id,nfl_id,"
        "espn_id,yahoo_id,fleaflicker_id,cbs_id,pfr_id,cfbref_id,rotowire_id,"
        "rotoworld_id,ktc_id,stats_id,stats_global_id,fantasy_data_id,swish_id,"
        "name,merge_name,position,team,birthdate,age,draft_year,draft_round,"
        "draft_pick,draft_ovr,twitter_username,height,weight,college,db_season\n"
        "1,uuid-1,NA,gsis-1,NA,00406,NA,000123,000045,NA,NA,NA,NA,NA,NA,"
        "NA,NA,NA,56789,NA,Test Player,test player,WR,BUF,NA,NA,NA,NA,NA,NA,"
        "NA,NA,NA,NA,2026\n"
    )
    parsed = parse_ffverse_player_id_bridge(sample)
    assert parsed == [{
        "gsis_id": "gsis-1",
        "sportradar_id": "uuid-1",
        "sleeper_id": "00406",
        "espn_id": "000123",
        "yahoo_id": "000045",
        "fantasy_data_id": "56789",
        "mfl_id": "1",
    }]


def test_directory_import_creates_gsis_canonical_player(session):
    counts = import_nflverse_player_directory(
        session,
        [{
            "gsis_id": "gsis-1", "full_name": "Test Receiver",
            "position": "WR", "team": "BUF", "status": "active",
        }],
        retrieved_at=NOW,
    )
    assert counts == {
        "players_created": 1, "players_updated": 0, "crosswalks_created": 1
    }
    assert resolve_canonical_player_id(
        session, provider="nflverse", provider_player_id="gsis-1"
    ) == "gsis:gsis-1"


def test_ffverse_bridge_imports_yahoo_and_sportsradar_ids_by_exact_gsis(session):
    import_nflverse_player_directory(
        session,
        [{
            "gsis_id": "gsis-1", "full_name": "Test Receiver",
            "position": "WR", "team": "BUF",
        }],
        retrieved_at=NOW,
    )
    counts = import_ffverse_player_id_bridge(
        session,
        [{
            "gsis_id": "gsis-1",
            "yahoo_id": "yahoo-1",
            "sportradar_id": "uuid-1",
            "fantasy_data_id": "fantasydata-1",
        }],
    )
    assert counts["safe_candidate_count"] == 3
    assert counts["crosswalks_created"] == 0
    with pytest.raises(LookupError):
        resolve_canonical_player_id(session, provider="yahoo", provider_player_id="yahoo-1")
    with pytest.raises(LookupError):
        resolve_canonical_player_id(session, provider="sportradar", provider_player_id="uuid-1")
    # FantasyData's numeric ID is not assumed to equal SportsDataIO's PlayerID.
    with pytest.raises(LookupError):
        resolve_canonical_player_id(
            session, provider="sportsdataio", provider_player_id="fantasydata-1"
        )


def test_directory_import_is_idempotent_and_refreshes_metadata(session):
    initial = {
        "gsis_id": "gsis-1", "full_name": "Test Receiver",
        "position": "WR", "team": "BUF", "status": "active",
    }
    import_nflverse_player_directory(session, [initial], retrieved_at=NOW)
    updated = {**initial, "team": "PIT", "status": "practice squad"}
    counts = import_nflverse_player_directory(
        session, [updated], retrieved_at=datetime(2026, 12, 19, tzinfo=UTC)
    )
    player = session.get(NFLPlayerRow, "gsis:gsis-1")
    assert counts == {
        "players_created": 0, "players_updated": 1, "crosswalks_created": 0
    }
    assert player.current_team == "PIT"
    assert player.roster_status == "practice squad"
    assert session.query(PlayerCrosswalkRow).count() == 1


def test_identity_conflict_rolls_back_entire_directory_batch(session):
    original = {
        "gsis_id": "gsis-1", "full_name": "Test Receiver",
        "position": "WR", "team": "BUF",
    }
    import_nflverse_player_directory(session, [original], retrieved_at=NOW)
    with pytest.raises(ValueError, match="conflicts with existing canonical name"):
        import_nflverse_player_directory(
            session,
            [
                {"gsis_id": "gsis-2", "full_name": "New Player", "position": "RB"},
                {**original, "full_name": "Different Person"},
            ],
            retrieved_at=NOW,
        )
    assert session.get(NFLPlayerRow, "gsis:gsis-2") is None


def test_bridge_quarantines_provider_ids_reused_across_gsis_rows(session):
    import_nflverse_player_directory(
        session,
        [
            {"gsis_id": "gsis-1", "full_name": "Player One", "position": "WR"},
            {"gsis_id": "gsis-2", "full_name": "Player Two", "position": "RB"},
        ],
        retrieved_at=NOW,
    )
    counts = import_ffverse_player_id_bridge(
        session,
        [
            {"gsis_id": "gsis-1", "yahoo_id": "shared", "sleeper_id": "s-1"},
            {"gsis_id": "gsis-2", "yahoo_id": "shared", "sleeper_id": "s-2"},
        ],
    )
    assert counts["crosswalks_created"] == 0
    assert counts["review_required_count"] == 2
    assert counts["safe_candidate_count"] == 2
    assert session.query(PlayerCrosswalkRow).filter_by(provider="yahoo").count() == 0
    assert session.query(PlayerCrosswalkRow).filter_by(provider="sleeper").count() == 0
    with pytest.raises(LookupError):
        resolve_canonical_player_id(
            session, provider="yahoo", provider_player_id="shared"
        )



def test_candidate_approval_is_explicit_and_audited(session):
    from app.db.models import PlayerIdentityCandidateRow, PlayerIdentityCandidateApprovalRow
    from app.services.player_identity_candidates import approve_identity_candidate
    import_nflverse_player_directory(session, [{
        "gsis_id": "gsis-1", "full_name": "Test Receiver", "position": "WR",
    }], retrieved_at=NOW)
    result = import_ffverse_player_id_bridge(session, [{
        "gsis_id": "gsis-1", "yahoo_id": "yahoo-candidate",
    }], retrieved_at=NOW, source_revision="test-revision")
    assert result["safe_candidate_count"] == 1
    assert result["crosswalks_created"] == 0
    with pytest.raises(LookupError):
        resolve_canonical_player_id(session, provider="yahoo", provider_player_id="yahoo-candidate")
    candidate = session.query(PlayerIdentityCandidateRow).one()
    approve_identity_candidate(
        session, candidate_id=candidate.id, approved_by="reviewer",
        approved_at=NOW, note="Exact GSIS identity reviewed",
    )
    assert resolve_canonical_player_id(
        session, provider="yahoo", provider_player_id="yahoo-candidate"
    ) == "gsis:gsis-1"
    assert session.query(PlayerIdentityCandidateApprovalRow).count() == 1


def test_candidate_batch_replay_and_ambiguous_provider_id_are_safe(session):
    from app.db.models import PlayerIdentityCandidateRow
    import_nflverse_player_directory(session, [
        {"gsis_id": "gsis-1", "full_name": "Player One", "position": "WR"},
        {"gsis_id": "gsis-2", "full_name": "Player Two", "position": "RB"},
    ], retrieved_at=NOW)
    rows = [
        {"gsis_id": "gsis-1", "yahoo_id": "shared"},
        {"gsis_id": "gsis-2", "yahoo_id": "shared"},
        {"gsis_id": "missing", "sleeper_id": "orphan"},
    ]
    first = import_ffverse_player_id_bridge(session, rows, retrieved_at=NOW)
    second = import_ffverse_player_id_bridge(session, rows, retrieved_at=NOW)
    assert first["review_required_count"] == 2
    assert first["rejected_count"] == 1
    assert second["batch_reused"] == 1
    assert session.query(PlayerIdentityCandidateRow).count() == 3
    assert session.query(PlayerCrosswalkRow).filter_by(provider="yahoo").count() == 0

def test_candidate_batch_replay_is_revision_scoped_and_row_order_independent(session):
    from app.db.models import PlayerIdentityCandidateBatchRow, PlayerIdentityCandidateRow

    import_nflverse_player_directory(session, [
        {"gsis_id": "gsis-1", "full_name": "Player One", "position": "WR"},
        {"gsis_id": "gsis-2", "full_name": "Player Two", "position": "RB"},
    ], retrieved_at=NOW)
    rows = [
        {"gsis_id": "gsis-1", "yahoo_id": "y-1"},
        {"gsis_id": "gsis-2", "yahoo_id": "y-2"},
    ]
    first = import_ffverse_player_id_bridge(
        session, rows, retrieved_at=NOW, source_revision="upstream-commit-a"
    )
    replay = import_ffverse_player_id_bridge(
        session, list(reversed(rows)), retrieved_at=NOW, source_revision="upstream-commit-a"
    )
    revised = import_ffverse_player_id_bridge(
        session, rows, retrieved_at=NOW, source_revision="upstream-commit-b"
    )

    assert first["batch_reused"] == 0
    assert replay["batch_reused"] == 1
    assert revised["batch_reused"] == 0
    assert session.query(PlayerIdentityCandidateBatchRow).count() == 2
    assert session.query(PlayerIdentityCandidateRow).count() == 4


def test_bridge_fetch_captures_upstream_revision_validator_and_content_fallback():
    body = (
        "gsis_id,sportradar_id,yahoo_id,espn_id,sleeper_id,fantasy_data_id,"
        "pff_id,pfr_id,mfl_id\\n"
        "gsis-1,sr-1,y-1,e-1,s-1,fd-1,pff-1,pfr-1,mfl-1\\n"
    )

    def with_etag(request):
        return httpx.Response(200, text=body, headers={"ETag": '"upstream-v2"'})

    client = httpx.Client(transport=httpx.MockTransport(with_etag))
    rows, revision = fetch_ffverse_player_id_bridge_with_revision(client=client)
    client.close()
    assert rows[0]["yahoo_id"] == "y-1"
    assert revision == 'etag:"upstream-v2"'

    def without_validator(request):
        return httpx.Response(200, text=body)

    client = httpx.Client(transport=httpx.MockTransport(without_validator))
    _, fallback_revision = fetch_ffverse_player_id_bridge_with_revision(client=client)
    client.close()
    assert fallback_revision.startswith("content-sha256:")
