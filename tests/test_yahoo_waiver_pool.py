from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import (
    LeagueProfileRow,
    LeagueRosterPlayerRow,
    NFLPlayerRow,
    PlayerCrosswalkRow,
)
from app.services.waiver_availability import evaluate_waiver_move_eligibility
from app.services.yahoo_waiver_pool import build_yahoo_waiver_pool_snapshot

NOW = datetime(2026, 12, 7, 12, tzinfo=UTC)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(
            LeagueProfileRow(
                owner_id="tenant-a",
                provider="yahoo",
                provider_user_id="yahoo-user-a",
                provider_league_id="131831",
                provider_team_id="8",
                season=2026,
                configuration={"scoring_format": "ppr"},
                configuration_hash="a" * 64,
                verification_state="verified",
                retrieved_at=NOW,
            )
        )
        for provider_id in ("101", "102", "103"):
            canonical_id = f"nfl:{provider_id}"
            db.add(
                NFLPlayerRow(
                    canonical_player_id=canonical_id,
                    full_name=f"Player {provider_id}",
                    position="WR",
                    current_team="AAA",
                    roster_status="active",
                    source_provider="test",
                    source_record_id=f"test:{provider_id}",
                    retrieved_at=NOW,
                )
            )
            db.add(
                PlayerCrosswalkRow(
                    provider="yahoo",
                    provider_player_id=provider_id,
                    canonical_player_id=canonical_id,
                )
            )
        db.flush()
        yield db
    engine.dispose()


def page(*ids):
    return {
        "fantasy_content": {
            "league": {
                "players": {
                    "player": [{"player_id": player_id} for player_id in ids]
                }
            }
        }
    }


def build(session, fetch_page, **overrides):
    values = {
        "owner_id": "tenant-a",
        "provider_user_id": "yahoo-user-a",
        "league_id": "131831",
        "season": 2026,
        "league_key": "470.l.131831",
        "access_token": "server-token",
        "now": NOW,
        "page_size": 2,
        "max_pages": 4,
        "fetch_page": fetch_page,
    }
    values.update(overrides)
    return build_yahoo_waiver_pool_snapshot(session, **values)


def test_fetches_all_pages_and_resolves_only_exact_provider_ids(session):
    calls = []

    def fetch_page(token, league_key, *, start, count):
        calls.append((token, league_key, start, count))
        return {0: page("101", "102"), 2: page("103")}[start]

    snapshot = build(session, fetch_page)

    assert calls == [
        ("server-token", "470.l.131831", 0, 2),
        ("server-token", "470.l.131831", 2, 2),
    ]
    assert snapshot.complete is True
    assert snapshot.verification_state == "verified"
    assert snapshot.available_player_ids == ("nfl:101", "nfl:102", "nfl:103")
    assert snapshot.source_record_id.startswith("yahoo-waiver-pool:131831:")


def test_exact_multiple_pages_requires_terminal_empty_page(session):
    starts = []

    def fetch_page(token, league_key, *, start, count):
        starts.append(start)
        return page("101", "102") if start == 0 else page()

    snapshot = build(session, fetch_page)

    assert starts == [0, 2]
    assert snapshot.complete is True
    assert snapshot.available_player_ids == ("nfl:101", "nfl:102")


def test_unknown_provider_identity_fails_closed(session):
    def fetch_page(token, league_key, *, start, count):
        return page("unknown-provider-id")

    with pytest.raises(LookupError, match="crosswalk"):
        build(session, fetch_page)


def test_duplicate_identity_across_pages_fails_closed(session):
    def fetch_page(token, league_key, *, start, count):
        return page("101", "102") if start == 0 else page("102")

    with pytest.raises(ValueError, match="duplicate player identities"):
        build(session, fetch_page)


def test_page_limit_never_claims_a_partial_pool_is_complete(session):
    def fetch_page(token, league_key, *, start, count):
        return page("101", "102")

    with pytest.raises(ValueError, match="incomplete"):
        build(session, fetch_page, max_pages=1)


def test_wrong_tenant_or_yahoo_identity_is_rejected_before_fetch(session):
    calls = []

    def fetch_page(*args, **kwargs):
        calls.append((args, kwargs))
        return page("101")

    with pytest.raises(ValueError, match="verified Yahoo league profile"):
        build(session, fetch_page, owner_id="tenant-b")
    with pytest.raises(ValueError, match="verified Yahoo league profile"):
        build(session, fetch_page, provider_user_id="another-yahoo-user")
    assert calls == []


def test_league_key_must_match_profile_scope(session):
    calls = []

    def fetch_page(*args, **kwargs):
        calls.append((args, kwargs))
        return page("101")

    with pytest.raises(ValueError, match="does not match"):
        build(session, fetch_page, league_key="470.l.999999")
    assert calls == []


def test_complete_yahoo_pool_flows_into_scoped_add_drop_safety_gate(session):
    session.add(
        LeagueRosterPlayerRow(
            owner_id="tenant-a",
            provider="yahoo",
            provider_user_id="yahoo-user-a",
            provider_league_id="131831",
            season=2026,
            canonical_player_id="nfl:103",
            position="WR",
            eligible_positions=["WR"],
            verification_state="verified",
            source_provider="yahoo",
            source_record_id="yahoo-roster:103",
            retrieved_at=NOW,
        )
    )
    session.flush()

    def fetch_page(token, league_key, *, start, count):
        return page("101", "102") if start == 0 else page()

    pool = build(session, fetch_page)
    result = evaluate_waiver_move_eligibility(
        session,
        owner_id="tenant-a",
        provider="yahoo",
        league_id="131831",
        season=2026,
        add_player_id="nfl:101",
        drop_player_id="nfl:103",
        pool=pool,
        now=NOW,
    )

    assert result.status == "allow"
    assert result.reasons == ()
