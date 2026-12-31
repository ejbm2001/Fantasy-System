import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import (
    ConflictRow,
    EvidenceRow,
    NFLPlayerRow,
    PlayerCrosswalkRow,
    SourceRegistryRow,
)
from app.db.repositories import register_source
from app.services.integrity_firewall import EvidenceCategory, EvidenceState
from app.services.sportsdataio_ingestion import (
    SOURCE_KEY,
    SportsDataIOMappingError,
    ingest_sportsdataio_feeds,
)

NOW = datetime(2026, 12, 7, 12, tzinfo=UTC)
ALL_CATEGORIES = [
    category.value
    for category in (
        EvidenceCategory.PLAYER_IDENTITY,
        EvidenceCategory.TEAM_ASSIGNMENT,
        EvidenceCategory.INJURY,
        EvidenceCategory.GAME_STATUS,
        EvidenceCategory.TRANSACTION,
        EvidenceCategory.DEPTH_CHART,
        EvidenceCategory.PROJECTION,
    )
]


class FakeSportsDataIO:
    def __init__(
        self,
        *,
        bad_projection=False,
        profile_team="NYJ",
        injury_status="Questionable",
        include_injury=True,
        declared_inactive=True,
        game_date="2026-12-13T13:00:00",
        sportradar_id=None,
    ):
        self.bad_projection = bad_projection
        self.profile_team = profile_team
        self.injury_status = injury_status
        self.include_injury = include_injury
        self.declared_inactive = declared_inactive
        self.game_date = game_date
        self.sportradar_id = sportradar_id
        self.calls = []

    def fetch_player_profiles(self):
        self.calls.append("profiles")
        return [
            {
                "PlayerID": 123,
                "FirstName": "Test",
                "LastName": "Player",
                "Position": "WR",
                "Team": self.profile_team,
            }
        ]

    def fetch_player_details(self):
        self.calls.append("player_details")
        row = {"PlayerID": 123, "InjuryStatus": self.injury_status}
        if self.sportradar_id is not None:
            row["SportRadarPlayerID"] = self.sportradar_id
        return [row]

    def fetch_injuries(self, season, week):
        self.calls.append(("injuries", season, week))
        if not self.include_injury:
            return []
        return [
            {
                "PlayerID": 123,
                "InjuryID": 45,
                "Status": "Questionable",
            }
        ]

    def fetch_depth_charts(self):
        self.calls.append("depth")
        return [
            {
                "TeamID": 12,
                "Offense": [
                    {
                        "DepthChartID": 9,
                        "PlayerID": 123,
                        "DepthOrder": 1,
                        "Position": "WR",
                    }
                ],
                "Defense": [],
                "SpecialTeams": [],
            }
        ]

    def fetch_transactions(self, transaction_date):
        self.calls.append(("transactions", transaction_date))
        return [
            {
                "PlayerID": 123,
                "Type": "Traded",
                "Team": "NYJ",
                "FormerTeam": "KC",
                "Date": "2026-12-07T10:00:00",
                "Note": "Test Player traded",
            }
        ]

    def fetch_weekly_projections(self, season, week):
        self.calls.append(("projections", season, week))
        row = {
            "PlayerID": 123,
            "DeclaredInactive": self.declared_inactive,
            "ScoringFormat": "ppr",
            "StandardDeviation": 5.0,
        }
        if self.game_date is not None:
            row["GameDate"] = self.game_date
        if not self.bad_projection:
            row["FantasyPoints"] = 15.2
        return [row]


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(
            NFLPlayerRow(
                canonical_player_id="nfl:player:test",
                full_name="Test Player",
                position="WR",
                current_team="KC",
                roster_status="active",
                source_provider="seed",
                source_record_id="seed-1",
                retrieved_at=NOW,
            )
        )
        db.add(
            PlayerCrosswalkRow(
                provider=SOURCE_KEY,
                provider_player_id="123",
                canonical_player_id="nfl:player:test",
            )
        )
        register_source(
            db,
            provider_key=SOURCE_KEY,
            display_name="SportsDataIO NFL",
            source_type="commercial_api",
            supported_categories=ALL_CATEGORIES,
            enabled=True,
        )
        db.flush()
        yield db
    engine.dispose()


def test_ingests_documented_provider_feeds_through_crosswalk_and_safety_store(session):
    client = FakeSportsDataIO(game_date="2026-12-13T13:00:00")
    assert client.fetch_weekly_projections("2026REG", 14)[0]["GameDate"] == "2026-12-13T13:00:00"
    result = ingest_sportsdataio_feeds(
        session,
        client,
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )
    rows = session.scalars(select(EvidenceRow)).all()
    by_category = {row.category: row for row in rows}
    assert set(by_category) == set(ALL_CATEGORIES)
    assert all(row.entity_id == "nfl:player:test" for row in rows)
    assert all(row.provider == SOURCE_KEY and row.state == "verified" for row in rows)
    assert by_category["player_identity"].value == "Test Player"
    assert by_category["team_assignment"].value == "NYJ"
    assert by_category["injury"].value == "questionable"
    assert by_category["game_status"].value == "inactive"
    assert by_category["depth_chart"].value == "starter"
    assert by_category["transaction"].value == "completed:traded:NYJ"
    projection = json.loads(by_category["projection"].value)
    assert projection["player_id"] == "nfl:player:test"
    assert projection["projected_points"] == 15.2
    assert projection["scoring_format"] == "ppr"
    assert projection["standard_deviation"] == 5.0
    assert projection["kickoff_at"] == "2026-12-13T18:00:00+00:00"
    assert result["status"] == "ingested"
    assert result["unmapped_count"] == 0
    assert result["new_conflict_count"] == 0


def test_sportsdataio_player_id_is_bridged_by_exact_sportradar_uuid(session):
    session.query(PlayerCrosswalkRow).filter_by(provider=SOURCE_KEY).delete()
    session.add(
        PlayerCrosswalkRow(
            provider="sportradar",
            provider_player_id="verified-sportradar-uuid",
            canonical_player_id="nfl:player:test",
        )
    )
    session.flush()

    result = ingest_sportsdataio_feeds(
        session,
        FakeSportsDataIO(sportradar_id="verified-sportradar-uuid"),
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )
    mapping = session.scalar(
        select(PlayerCrosswalkRow).where(
            PlayerCrosswalkRow.provider == SOURCE_KEY,
            PlayerCrosswalkRow.provider_player_id == "123",
        )
    )
    assert mapping is not None
    assert mapping.canonical_player_id == "nfl:player:test"
    assert result["unmapped_count"] == 0


def test_missing_provider_game_date_does_not_invent_kickoff(session):
    ingest_sportsdataio_feeds(
        session,
        FakeSportsDataIO(game_date=None),
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )
    projection = session.scalar(
        select(EvidenceRow).where(EvidenceRow.category == "projection")
    )
    assert "kickoff_at" not in json.loads(projection.value)


def test_invalid_provider_game_date_rolls_back_ingestion(session):
    with pytest.raises(SportsDataIOMappingError, match="GameDate"):
        ingest_sportsdataio_feeds(
            session,
            FakeSportsDataIO(game_date="not-a-timestamp"),
            season="2026REG",
            week=14,
            transaction_date=date(2026, 12, 7),
            retrieved_at=NOW,
        )
    assert session.query(EvidenceRow).count() == 0


def test_inconsistent_profile_and_transaction_team_claims_create_conflict(session):
    result = ingest_sportsdataio_feeds(
        session,
        FakeSportsDataIO(profile_team="KC"),
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )
    conflicts = session.query(ConflictRow).filter_by(category="team_assignment").all()
    assert len(conflicts) == 1
    assert conflicts[0].values == ["KC", "NYJ"]
    assert conflicts[0].providers == [SOURCE_KEY]
    assert result["new_conflict_count"] == 1
    assert result["status"] == "ingested_with_conflicts"


def test_no_injury_report_is_not_mislabeled_as_healthy(session):
    client = FakeSportsDataIO(injury_status=None, include_injury=False)
    ingest_sportsdataio_feeds(
        session,
        client,
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )
    injury = session.scalar(select(EvidenceRow).where(EvidenceRow.category == "injury"))
    assert injury is not None
    assert injury.value == "not_reported"
    assert injury.state == EvidenceState.NOT_REPORTED.value


def test_not_declared_inactive_is_not_claimed_as_confirmed_active(session):
    client = FakeSportsDataIO(declared_inactive=False)
    ingest_sportsdataio_feeds(
        session,
        client,
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )
    status = session.scalar(select(EvidenceRow).where(EvidenceRow.category == "game_status"))
    assert status is not None
    assert status.value == "not_declared_inactive"
    assert status.state == EvidenceState.NOT_DECLARED_INACTIVE.value


def test_unknown_provider_player_id_is_not_guessed_or_persisted(session):
    session.execute(
        select(PlayerCrosswalkRow).where(
            PlayerCrosswalkRow.provider == SOURCE_KEY,
            PlayerCrosswalkRow.provider_player_id == "123",
        )
    )
    session.query(PlayerCrosswalkRow).delete()
    session.flush()
    result = ingest_sportsdataio_feeds(
        session,
        FakeSportsDataIO(),
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )
    assert result["status"] == "ingested_with_unmapped_players"
    assert result["unmapped_count"] == 6
    assert session.query(EvidenceRow).count() == 0


def test_optional_bootstrap_creates_internal_id_without_name_based_crosswalk(session):
    session.query(PlayerCrosswalkRow).delete()
    session.query(NFLPlayerRow).delete()
    session.flush()
    result = ingest_sportsdataio_feeds(
        session,
        FakeSportsDataIO(),
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
        bootstrap_new_players=True,
    )
    mapping = session.scalar(
        select(PlayerCrosswalkRow).where(
            PlayerCrosswalkRow.provider == SOURCE_KEY,
            PlayerCrosswalkRow.provider_player_id == "123",
        )
    )
    assert mapping is not None
    assert mapping.canonical_player_id.startswith("nfl:player:")
    assert mapping.canonical_player_id != "nfl:player:test"
    assert result["unmapped_count"] == 0


def test_bootstrap_refuses_ambiguous_existing_name_and_position(session):
    session.query(PlayerCrosswalkRow).delete()
    session.add(
        NFLPlayerRow(
            canonical_player_id="nfl:player:duplicate",
            full_name="Test Player",
            position="WR",
            current_team="NYJ",
            roster_status="unknown",
            source_provider="other",
            source_record_id="other-1",
            retrieved_at=NOW,
        )
    )
    session.flush()
    result = ingest_sportsdataio_feeds(
        session,
        FakeSportsDataIO(),
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
        bootstrap_new_players=True,
    )
    assert result["unmapped_count"] == 6
    assert session.query(EvidenceRow).count() == 0


def test_invalid_feed_payload_rolls_back_entire_ingestion_batch(session):
    with pytest.raises(SportsDataIOMappingError, match="FantasyPoints"):
        ingest_sportsdataio_feeds(
            session,
            FakeSportsDataIO(bad_projection=True),
            season="2026REG",
            week=14,
            transaction_date=date(2026, 12, 7),
            retrieved_at=NOW,
        )
    assert session.query(EvidenceRow).count() == 0


def test_disabled_or_incomplete_source_registry_blocks_before_fetch(session):
    source = session.scalar(
        select(SourceRegistryRow).where(SourceRegistryRow.provider_key == SOURCE_KEY)
    )
    source.enabled = False
    client = FakeSportsDataIO()
    with pytest.raises(PermissionError, match="not enabled"):
        ingest_sportsdataio_feeds(
            session,
            client,
            season="2026REG",
            week=14,
            transaction_date=date(2026, 12, 7),
            retrieved_at=NOW,
        )
    assert client.calls == []


def test_settings_backed_sync_fails_closed_without_api_key(session):
    from types import SimpleNamespace

    from app.services.sportsdataio_ingestion import sync_sportsdataio_nfl

    with pytest.raises(RuntimeError, match="API key is not configured"):
        sync_sportsdataio_nfl(
            session,
            settings=SimpleNamespace(sportsdataio_api_key=None),
            season="2026REG",
            week=14,
            transaction_date=date(2026, 12, 7),
            retrieved_at=NOW,
        )


class RecordedSportsDataIO:
    """Deterministic provider replay backed by sanitized, versioned JSON fixtures."""

    def __init__(self, fixture_dir: Path):
        self.fixture_dir = fixture_dir
        self.calls = []

    def _load(self, name: str):
        self.calls.append(name)
        with (self.fixture_dir / f"{name}.json").open(encoding="utf-8") as fixture:
            payload = json.load(fixture)
        if not isinstance(payload, list):
            raise ValueError(f"{name} replay fixture must contain a JSON array")
        return payload

    def fetch_player_profiles(self):
        return self._load("player_profiles")

    def fetch_player_details(self):
        return self._load("player_details")

    def fetch_injuries(self, season, week):
        payload = self._load("injuries")
        self.calls[-1] = f"injuries:{season}:{week}"
        return payload

    def fetch_depth_charts(self):
        return self._load("depth_charts")

    def fetch_transactions(self, transaction_date):
        payload = self._load("transactions")
        self.calls[-1] = f"transactions:{transaction_date.isoformat()}"
        return payload

    def fetch_weekly_projections(self, season, week):
        payload = self._load("weekly_projections")
        self.calls[-1] = f"weekly_projections:{season}:{week}"
        return payload


def test_recorded_week_14_feed_replay_is_deterministic_and_safe(session):
    fixture_dir = Path(__file__).parent / "fixtures" / "sportsdataio" / "2026REG-week14"
    client = RecordedSportsDataIO(fixture_dir)

    result = ingest_sportsdataio_feeds(
        session,
        client,
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )

    rows = session.scalars(select(EvidenceRow).order_by(EvidenceRow.category)).all()
    by_category = {row.category: row for row in rows}

    assert client.calls == [
        "player_profiles",
        "player_details",
        "injuries:2026REG:14",
        "depth_charts",
        "transactions:2026-12-07",
        "weekly_projections:2026REG:14",
    ]
    assert set(by_category) == set(ALL_CATEGORIES)
    assert all(row.entity_id == "nfl:player:test" for row in rows)
    assert all(row.provider == SOURCE_KEY for row in rows)
    assert by_category["team_assignment"].value == "NYJ"
    assert by_category["injury"].value == "questionable"
    assert by_category["game_status"].value == "inactive"
    assert by_category["transaction"].value == "completed:traded:NYJ"
    assert by_category["depth_chart"].value == "starter"
    projection = json.loads(by_category["projection"].value)
    assert projection["player_id"] == "nfl:player:test"
    assert projection["projected_points"] == 15.2
    assert projection["scoring_format"] == "ppr"
    assert projection["standard_deviation"] == 5.0
    assert all(len(row.payload_sha256) == 64 for row in rows)
    assert result["status"] == "ingested"
    assert result["unmapped_count"] == 0
    assert result["new_conflict_count"] == 0


def test_sportsdataio_projection_without_source_observation_metadata_is_blocked(session):
    """Retrieval time alone cannot promote a provider projection to governed evidence."""
    from app.services.decision_engine import ScoringFormat
    from app.services.projection_evidence import load_verified_player_projection

    ingest_sportsdataio_feeds(
        session,
        FakeSportsDataIO(),
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )

    with pytest.raises(ValueError, match="no current, verified, authorized projection"):
        load_verified_player_projection(
            session,
            player_id="nfl:player:test",
            season=2026,
            week=14,
            season_type="REG",
            scoring_format=ScoringFormat.PPR,
            now=NOW,
        )
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import (
    ConflictRow,
    EvidenceRow,
    NFLPlayerRow,
    PlayerCrosswalkRow,
    SourceRegistryRow,
)
from app.db.repositories import register_source
from app.services.integrity_firewall import EvidenceCategory, EvidenceState
from app.services.sportsdataio_ingestion import (
    SOURCE_KEY,
    SportsDataIOMappingError,
    ingest_sportsdataio_feeds,
)

NOW = datetime(2026, 12, 7, 12, tzinfo=UTC)
ALL_CATEGORIES = [
    category.value
    for category in (
        EvidenceCategory.PLAYER_IDENTITY,
        EvidenceCategory.TEAM_ASSIGNMENT,
        EvidenceCategory.INJURY,
        EvidenceCategory.GAME_STATUS,
        EvidenceCategory.TRANSACTION,
        EvidenceCategory.DEPTH_CHART,
        EvidenceCategory.PROJECTION,
    )
]


class FakeSportsDataIO:
    def __init__(
        self,
        *,
        bad_projection=False,
        profile_team="NYJ",
        injury_status="Questionable",
        include_injury=True,
        declared_inactive=True,
        game_date="2026-12-13T13:00:00",
        sportradar_id=None,
    ):
        self.bad_projection = bad_projection
        self.profile_team = profile_team
        self.injury_status = injury_status
        self.include_injury = include_injury
        self.declared_inactive = declared_inactive
        self.game_date = game_date
        self.sportradar_id = sportradar_id
        self.calls = []

    def fetch_player_profiles(self):
        self.calls.append("profiles")
        return [
            {
                "PlayerID": 123,
                "FirstName": "Test",
                "LastName": "Player",
                "Position": "WR",
                "Team": self.profile_team,
            }
        ]

    def fetch_player_details(self):
        self.calls.append("player_details")
        row = {"PlayerID": 123, "InjuryStatus": self.injury_status}
        if self.sportradar_id is not None:
            row["SportRadarPlayerID"] = self.sportradar_id
        return [row]

    def fetch_injuries(self, season, week):
        self.calls.append(("injuries", season, week))
        if not self.include_injury:
            return []
        return [
            {
                "PlayerID": 123,
                "InjuryID": 45,
                "Status": "Questionable",
            }
        ]

    def fetch_depth_charts(self):
        self.calls.append("depth")
        return [
            {
                "TeamID": 12,
                "Offense": [
                    {
                        "DepthChartID": 9,
                        "PlayerID": 123,
                        "DepthOrder": 1,
                        "Position": "WR",
                    }
                ],
                "Defense": [],
                "SpecialTeams": [],
            }
        ]

    def fetch_transactions(self, transaction_date):
        self.calls.append(("transactions", transaction_date))
        return [
            {
                "PlayerID": 123,
                "Type": "Traded",
                "Team": "NYJ",
                "FormerTeam": "KC",
                "Date": "2026-12-07T10:00:00",
                "Note": "Test Player traded",
            }
        ]

    def fetch_weekly_projections(self, season, week):
        self.calls.append(("projections", season, week))
        row = {
            "PlayerID": 123,
            "DeclaredInactive": self.declared_inactive,
            "ScoringFormat": "ppr",
            "StandardDeviation": 5.0,
        }
        if self.game_date is not None:
            row["GameDate"] = self.game_date
        if not self.bad_projection:
            row["FantasyPoints"] = 15.2
        return [row]


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(
            NFLPlayerRow(
                canonical_player_id="nfl:player:test",
                full_name="Test Player",
                position="WR",
                current_team="KC",
                roster_status="active",
                source_provider="seed",
                source_record_id="seed-1",
                retrieved_at=NOW,
            )
        )
        db.add(
            PlayerCrosswalkRow(
                provider=SOURCE_KEY,
                provider_player_id="123",
                canonical_player_id="nfl:player:test",
            )
        )
        register_source(
            db,
            provider_key=SOURCE_KEY,
            display_name="SportsDataIO NFL",
            source_type="commercial_api",
            supported_categories=ALL_CATEGORIES,
            enabled=True,
        )
        db.flush()
        yield db
    engine.dispose()


def test_ingests_documented_provider_feeds_through_crosswalk_and_safety_store(session):
    client = FakeSportsDataIO(game_date="2026-12-13T13:00:00")
    assert client.fetch_weekly_projections("2026REG", 14)[0]["GameDate"] == "2026-12-13T13:00:00"
    result = ingest_sportsdataio_feeds(
        session,
        client,
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )
    rows = session.scalars(select(EvidenceRow)).all()
    by_category = {row.category: row for row in rows}
    assert set(by_category) == set(ALL_CATEGORIES)
    assert all(row.entity_id == "nfl:player:test" for row in rows)
    assert all(row.provider == SOURCE_KEY and row.state == "verified" for row in rows)
    assert by_category["player_identity"].value == "Test Player"
    assert by_category["team_assignment"].value == "NYJ"
    assert by_category["injury"].value == "questionable"
    assert by_category["game_status"].value == "inactive"
    assert by_category["depth_chart"].value == "starter"
    assert by_category["transaction"].value == "completed:traded:NYJ"
    projection = json.loads(by_category["projection"].value)
    assert projection["player_id"] == "nfl:player:test"
    assert projection["projected_points"] == 15.2
    assert projection["scoring_format"] == "ppr"
    assert projection["standard_deviation"] == 5.0
    assert projection["kickoff_at"] == "2026-12-13T18:00:00+00:00"
    assert result["status"] == "ingested"
    assert result["unmapped_count"] == 0
    assert result["new_conflict_count"] == 0


def test_sportsdataio_player_id_is_bridged_by_exact_sportradar_uuid(session):
    session.query(PlayerCrosswalkRow).filter_by(provider=SOURCE_KEY).delete()
    session.add(
        PlayerCrosswalkRow(
            provider="sportradar",
            provider_player_id="verified-sportradar-uuid",
            canonical_player_id="nfl:player:test",
        )
    )
    session.flush()

    result = ingest_sportsdataio_feeds(
        session,
        FakeSportsDataIO(sportradar_id="verified-sportradar-uuid"),
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )
    mapping = session.scalar(
        select(PlayerCrosswalkRow).where(
            PlayerCrosswalkRow.provider == SOURCE_KEY,
            PlayerCrosswalkRow.provider_player_id == "123",
        )
    )
    assert mapping is not None
    assert mapping.canonical_player_id == "nfl:player:test"
    assert result["unmapped_count"] == 0


def test_missing_provider_game_date_does_not_invent_kickoff(session):
    ingest_sportsdataio_feeds(
        session,
        FakeSportsDataIO(game_date=None),
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )
    projection = session.scalar(
        select(EvidenceRow).where(EvidenceRow.category == "projection")
    )
    assert "kickoff_at" not in json.loads(projection.value)


def test_invalid_provider_game_date_rolls_back_ingestion(session):
    with pytest.raises(SportsDataIOMappingError, match="GameDate"):
        ingest_sportsdataio_feeds(
            session,
            FakeSportsDataIO(game_date="not-a-timestamp"),
            season="2026REG",
            week=14,
            transaction_date=date(2026, 12, 7),
            retrieved_at=NOW,
        )
    assert session.query(EvidenceRow).count() == 0


def test_inconsistent_profile_and_transaction_team_claims_create_conflict(session):
    result = ingest_sportsdataio_feeds(
        session,
        FakeSportsDataIO(profile_team="KC"),
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )
    conflicts = session.query(ConflictRow).filter_by(category="team_assignment").all()
    assert len(conflicts) == 1
    assert conflicts[0].values == ["KC", "NYJ"]
    assert conflicts[0].providers == [SOURCE_KEY]
    assert result["new_conflict_count"] == 1
    assert result["status"] == "ingested_with_conflicts"


def test_no_injury_report_is_not_mislabeled_as_healthy(session):
    client = FakeSportsDataIO(injury_status=None, include_injury=False)
    ingest_sportsdataio_feeds(
        session,
        client,
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )
    injury = session.scalar(select(EvidenceRow).where(EvidenceRow.category == "injury"))
    assert injury is not None
    assert injury.value == "not_reported"
    assert injury.state == EvidenceState.NOT_REPORTED.value


def test_not_declared_inactive_is_not_claimed_as_confirmed_active(session):
    client = FakeSportsDataIO(declared_inactive=False)
    ingest_sportsdataio_feeds(
        session,
        client,
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )
    status = session.scalar(select(EvidenceRow).where(EvidenceRow.category == "game_status"))
    assert status is not None
    assert status.value == "not_declared_inactive"
    assert status.state == EvidenceState.NOT_DECLARED_INACTIVE.value


def test_unknown_provider_player_id_is_not_guessed_or_persisted(session):
    session.execute(
        select(PlayerCrosswalkRow).where(
            PlayerCrosswalkRow.provider == SOURCE_KEY,
            PlayerCrosswalkRow.provider_player_id == "123",
        )
    )
    session.query(PlayerCrosswalkRow).delete()
    session.flush()
    result = ingest_sportsdataio_feeds(
        session,
        FakeSportsDataIO(),
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )
    assert result["status"] == "ingested_with_unmapped_players"
    assert result["unmapped_count"] == 6
    assert session.query(EvidenceRow).count() == 0


def test_optional_bootstrap_creates_internal_id_without_name_based_crosswalk(session):
    session.query(PlayerCrosswalkRow).delete()
    session.query(NFLPlayerRow).delete()
    session.flush()
    result = ingest_sportsdataio_feeds(
        session,
        FakeSportsDataIO(),
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
        bootstrap_new_players=True,
    )
    mapping = session.scalar(
        select(PlayerCrosswalkRow).where(
            PlayerCrosswalkRow.provider == SOURCE_KEY,
            PlayerCrosswalkRow.provider_player_id == "123",
        )
    )
    assert mapping is not None
    assert mapping.canonical_player_id.startswith("nfl:player:")
    assert mapping.canonical_player_id != "nfl:player:test"
    assert result["unmapped_count"] == 0


def test_bootstrap_refuses_ambiguous_existing_name_and_position(session):
    session.query(PlayerCrosswalkRow).delete()
    session.add(
        NFLPlayerRow(
            canonical_player_id="nfl:player:duplicate",
            full_name="Test Player",
            position="WR",
            current_team="NYJ",
            roster_status="unknown",
            source_provider="other",
            source_record_id="other-1",
            retrieved_at=NOW,
        )
    )
    session.flush()
    result = ingest_sportsdataio_feeds(
        session,
        FakeSportsDataIO(),
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
        bootstrap_new_players=True,
    )
    assert result["unmapped_count"] == 6
    assert session.query(EvidenceRow).count() == 0


def test_invalid_feed_payload_rolls_back_entire_ingestion_batch(session):
    with pytest.raises(SportsDataIOMappingError, match="FantasyPoints"):
        ingest_sportsdataio_feeds(
            session,
            FakeSportsDataIO(bad_projection=True),
            season="2026REG",
            week=14,
            transaction_date=date(2026, 12, 7),
            retrieved_at=NOW,
        )
    assert session.query(EvidenceRow).count() == 0


def test_disabled_or_incomplete_source_registry_blocks_before_fetch(session):
    source = session.scalar(
        select(SourceRegistryRow).where(SourceRegistryRow.provider_key == SOURCE_KEY)
    )
    source.enabled = False
    client = FakeSportsDataIO()
    with pytest.raises(PermissionError, match="not enabled"):
        ingest_sportsdataio_feeds(
            session,
            client,
            season="2026REG",
            week=14,
            transaction_date=date(2026, 12, 7),
            retrieved_at=NOW,
        )
    assert client.calls == []


def test_settings_backed_sync_fails_closed_without_api_key(session):
    from types import SimpleNamespace

    from app.services.sportsdataio_ingestion import sync_sportsdataio_nfl

    with pytest.raises(RuntimeError, match="API key is not configured"):
        sync_sportsdataio_nfl(
            session,
            settings=SimpleNamespace(sportsdataio_api_key=None),
            season="2026REG",
            week=14,
            transaction_date=date(2026, 12, 7),
            retrieved_at=NOW,
        )


class RecordedSportsDataIO:
    """Deterministic provider replay backed by sanitized, versioned JSON fixtures."""

    def __init__(self, fixture_dir: Path):
        self.fixture_dir = fixture_dir
        self.calls = []

    def _load(self, name: str):
        self.calls.append(name)
        with (self.fixture_dir / f"{name}.json").open(encoding="utf-8") as fixture:
            payload = json.load(fixture)
        if not isinstance(payload, list):
            raise ValueError(f"{name} replay fixture must contain a JSON array")
        return payload

    def fetch_player_profiles(self):
        return self._load("player_profiles")

    def fetch_player_details(self):
        return self._load("player_details")

    def fetch_injuries(self, season, week):
        payload = self._load("injuries")
        self.calls[-1] = f"injuries:{season}:{week}"
        return payload

    def fetch_depth_charts(self):
        return self._load("depth_charts")

    def fetch_transactions(self, transaction_date):
        payload = self._load("transactions")
        self.calls[-1] = f"transactions:{transaction_date.isoformat()}"
        return payload

    def fetch_weekly_projections(self, season, week):
        payload = self._load("weekly_projections")
        self.calls[-1] = f"weekly_projections:{season}:{week}"
        return payload


def test_recorded_week_14_feed_replay_is_deterministic_and_safe(session):
    fixture_dir = Path(__file__).parent / "fixtures" / "sportsdataio" / "2026REG-week14"
    client = RecordedSportsDataIO(fixture_dir)

    result = ingest_sportsdataio_feeds(
        session,
        client,
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )

    rows = session.scalars(select(EvidenceRow).order_by(EvidenceRow.category)).all()
    by_category = {row.category: row for row in rows}

    assert client.calls == [
        "player_profiles",
        "player_details",
        "injuries:2026REG:14",
        "depth_charts",
        "transactions:2026-12-07",
        "weekly_projections:2026REG:14",
    ]
    assert set(by_category) == set(ALL_CATEGORIES)
    assert all(row.entity_id == "nfl:player:test" for row in rows)
    assert all(row.provider == SOURCE_KEY for row in rows)
    assert by_category["team_assignment"].value == "NYJ"
    assert by_category["injury"].value == "questionable"
    assert by_category["game_status"].value == "inactive"
    assert by_category["transaction"].value == "completed:traded:NYJ"
    assert by_category["depth_chart"].value == "starter"
    projection = json.loads(by_category["projection"].value)
    assert projection["player_id"] == "nfl:player:test"
    assert projection["projected_points"] == 15.2
    assert projection["scoring_format"] == "ppr"
    assert projection["standard_deviation"] == 5.0
    assert all(len(row.payload_sha256) == 64 for row in rows)
    assert result["status"] == "ingested"
    assert result["unmapped_count"] == 0
    assert result["new_conflict_count"] == 0


def test_sportsdataio_projection_without_source_observation_metadata_is_blocked(session):
    """Retrieval time alone cannot promote a provider projection to governed evidence."""
    from app.services.decision_engine import ScoringFormat
    from app.services.projection_evidence import load_verified_player_projection

    ingest_sportsdataio_feeds(
        session,
        FakeSportsDataIO(),
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )

    with pytest.raises(ValueError, match="no current, verified, authorized projection"):
        load_verified_player_projection(
            session,
            player_id="nfl:player:test",
            season=2026,
            week=14,
            season_type="REG",
            scoring_format=ScoringFormat.PPR,
            now=NOW,
        )
    """Retrieval time alone cannot promote a provider projection to governed evidence."""
    from app.services.decision_engine import ScoringFormat
    from app.services.projection_evidence import load_verified_player_projection

    ingest_sportsdataio_feeds(
        session,
        FakeSportsDataIO(),
        season="2026REG",
        week=14,
        transaction_date=date(2026, 12, 7),
        retrieved_at=NOW,
    )

    projection = load_verified_player_projection(
        session,
        player_id="nfl:player:test",
        season=2026,
        week=14,
        season_type="REG",
        scoring_format=ScoringFormat.PPR,
        now=NOW,
    )

    assert projection.player_id == "nfl:player:test"
    assert projection.projected_points == 15.2
    assert projection.standard_deviation == 5.0
    assert projection.source == SOURCE_KEY
    assert projection.source_record_id == "projection:2026REG:14:123"
    assert projection.retrieved_at == NOW
