from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from dna.models import Base, League, ScoringRule


def _league(provider_league_id: str, season: int, name: str) -> League:
    return League(
        provider="yahoo",
        provider_league_id=provider_league_id,
        display_name=name,
        season=season,
        source="provider-api",
        retrieved_at=datetime.now(timezone.utc),
        verification_status="verified",
    )


def test_same_provider_league_can_be_stored_for_distinct_seasons():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(
            [_league("league-1", 2025, "Test 2025"), _league("league-1", 2026, "Test 2026")]
        )
        session.commit()
        assert session.query(League).count() == 2


def test_duplicate_provider_league_season_is_rejected():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(_league("league-1", 2026, "Test"))
        session.commit()
        session.add(_league("league-1", 2026, "Duplicate"))
        with pytest.raises(IntegrityError):
            session.commit()


def test_scoring_rules_are_scoped_to_league_and_stat():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        first = _league("league-1", 2026, "First")
        second = _league("league-2", 2026, "Second")
        session.add_all([first, second])
        session.flush()
        now = datetime.now(timezone.utc)
        session.add_all(
            [
                ScoringRule(
                    league_id=first.id,
                    stat_key="pass_td",
                    points_per_unit=6,
                    source="api",
                    retrieved_at=now,
                ),
                ScoringRule(
                    league_id=second.id,
                    stat_key="pass_td",
                    points_per_unit=4,
                    source="api",
                    retrieved_at=now,
                ),
            ]
        )
        session.commit()
        assert session.query(ScoringRule).count() == 2
