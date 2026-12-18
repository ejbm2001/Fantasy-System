"""SportsDataIO-to-D.N.A. NFL evidence adapter.
Only documented provider IDs are used. A provider PlayerID must already have an
explicit PlayerCrosswalkRow; the adapter never guesses identity from a name.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    ConflictRow,
    NFLPlayerRow,
    PlayerCrosswalkRow,
    SourceRegistryRow,
    new_id,
)
from app.services.integrity_firewall import (
    EvidenceCategory,
    EvidenceState,
    hash_payload,
)
from app.services.nfl_ingestion import NFLClaim, ingest_nfl_claim
from app.services.player_identity import register_player_crosswalk
from app.services.sportsdataio_api import SportsDataIOClient

SOURCE_KEY = "sportsdataio"
SOURCE_DOCS = "https://sportsdata.io/developers/api-documentation/nfl"
_REQUIRED_CATEGORIES = {
    EvidenceCategory.PLAYER_IDENTITY.value,
    EvidenceCategory.TEAM_ASSIGNMENT.value,
    EvidenceCategory.INJURY.value,
    EvidenceCategory.GAME_STATUS.value,
    EvidenceCategory.TRANSACTION.value,
    EvidenceCategory.DEPTH_CHART.value,
    EvidenceCategory.PROJECTION.value,
}
_INJURY_STATUS = {
    "probable": "probable",
    "questionable": "questionable",
    "doubtful": "doubtful",
    "out": "out",
}
_TRANSACTION_TYPES = {"released", "waived", "signed", "promoted", "elevated", "demoted", "traded"}


class SportsDataIOMappingError(ValueError):
    """Provider payload cannot safely be normalized to the D.N.A. evidence contract."""


def _required_id(row: dict[str, Any], key: str) -> str:
    value = row.get(key)
    if isinstance(value, bool) or value is None or str(value).strip() == "":
        raise SportsDataIOMappingError(f"provider record is missing {key}")
    return str(value).strip()


def _provider_game_datetime(value: Any) -> datetime:
    """Normalize SportsDataIO GameDate, documented as US Eastern, to aware UTC."""
    if not isinstance(value, str) or not value.strip():
        raise SportsDataIOMappingError("projection GameDate must be a non-empty timestamp")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise SportsDataIOMappingError("projection GameDate is not a valid ISO timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=ZoneInfo("America/New_York"))
    return parsed.astimezone(UTC)


def _payload_hash(row: dict[str, Any]) -> str:
    try:
        serialized = json.dumps(row, sort_keys=True, separators=(",", ":"), default=str)
    except (TypeError, ValueError) as exc:
        raise SportsDataIOMappingError("provider record cannot be fingerprinted") from exc
    return hash_payload(serialized.encode("utf-8"))


def _crosswalk(session: Session, provider_player_id: str) -> str | None:
    mapping = session.scalar(
        select(PlayerCrosswalkRow).where(
            PlayerCrosswalkRow.provider == SOURCE_KEY,
            PlayerCrosswalkRow.provider_player_id == provider_player_id,
        )
    )
    if mapping is None:
        return None
    if session.get(NFLPlayerRow, mapping.canonical_player_id) is None:
        raise SportsDataIOMappingError("player crosswalk points to an unknown canonical player")
    return mapping.canonical_player_id


def _claim(
    *,
    canonical_id: str,
    category: EvidenceCategory,
    value: str,
    record_id: str,
    retrieved_at: datetime,
    row: dict[str, Any],
    state: EvidenceState = EvidenceState.VERIFIED,
) -> NFLClaim:
    return NFLClaim(
        canonical_player_id=canonical_id,
        category=category,
        value=value,
        provider_record_id=record_id[:160],
        state=state,
        retrieved_at=retrieved_at,
        source_url=SOURCE_DOCS,
        payload_sha256=_payload_hash(row),
    )


def ingest_sportsdataio_feeds(
    session: Session,
    client: SportsDataIOClient,
    *,
    season: str,
    week: int,
    transaction_date: date,
    retrieved_at: datetime | None = None,
    bootstrap_new_players: bool = False,
) -> dict[str, Any]:
    """Fetch and persist authorized evidence atomically; report unmapped provider IDs.

    Source registration and category authorization must be configured out-of-band.
    It never enables the source or guesses crosswalks automatically.
    """
    current = retrieved_at or datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("retrieved_at must include a timezone")
    current = current.astimezone(UTC)

    source = session.scalar(
        select(SourceRegistryRow).where(SourceRegistryRow.provider_key == SOURCE_KEY)
    )
    if source is None or not source.enabled:
        raise PermissionError("SportsDataIO source is not enabled in the source registry")
    missing = sorted(_REQUIRED_CATEGORIES - set(source.supported_categories))
    if missing:
        raise PermissionError(
            f"SportsDataIO source lacks required categories: {', '.join(missing)}"
        )

    # Fetch every feed before opening the persistence savepoint. A failed provider
    # request therefore cannot leave a partial batch in the caller's transaction.
    profiles = client.fetch_player_profiles()
    player_details = client.fetch_player_details()
    injuries = client.fetch_injuries(season, week)
    depth_charts = client.fetch_depth_charts()
    transactions = client.fetch_transactions(transaction_date)
    projections = client.fetch_weekly_projections(season, week)

    conflicts_before = session.scalar(select(func.count()).select_from(ConflictRow)) or 0
    counts = {
        "player_identity": 0,
        "team_assignment": 0,
        "injury": 0,
        "game_status": 0,
        "transaction": 0,
        "depth_chart": 0,
        "projection": 0,
    }
    unmapped: dict[str, list[str]] = {
        "profiles": [],
        "player_details": [],
        "injuries": [],
        "depth_charts": [],
        "transactions": [],
        "projections": [],
    }

    def resolve(row: dict[str, Any], feed: str) -> str | None:
        provider_id = _required_id(row, "PlayerID")
        canonical_id = _crosswalk(session, provider_id)
        if canonical_id is None:
            if provider_id not in unmapped[feed]:
                unmapped[feed].append(provider_id)
            return None
        return canonical_id

    def persist(claim: NFLClaim) -> None:
        ingest_nfl_claim(session, source_key=SOURCE_KEY, claim=claim, now=current)
        counts[claim.category.value] += 1

    with session.begin_nested():
        # SportsDataIO exposes its own PlayerID plus a SportRadarPlayerID
        # cross-reference in Player Details. Join that UUID to the exact
        # Sportradar ID bridge first; never infer this mapping from names.
        for detail in player_details:
            raw_sportsdata_id = detail.get("PlayerID")
            raw_sportradar_id = detail.get("SportRadarPlayerID")
            if (
                raw_sportsdata_id is None
                or str(raw_sportsdata_id).strip() == ""
                or raw_sportradar_id is None
                or str(raw_sportradar_id).strip() == ""
            ):
                continue
            sportsdata_id = str(raw_sportsdata_id).strip()
            sportradar_id = str(raw_sportradar_id).strip()
            bridge = session.scalar(
                select(PlayerCrosswalkRow).where(
                    PlayerCrosswalkRow.provider == "sportradar",
                    PlayerCrosswalkRow.provider_player_id == sportradar_id,
                )
            )
            if bridge is None:
                continue
            if session.get(NFLPlayerRow, bridge.canonical_player_id) is None:
                raise SportsDataIOMappingError(
                    "SportRadar crosswalk points to an unknown canonical player"
                )
            try:
                register_player_crosswalk(
                    session,
                    provider=SOURCE_KEY,
                    provider_player_id=sportsdata_id,
                    canonical_player_id=bridge.canonical_player_id,
                )
            except (LookupError, ValueError) as exc:
                raise SportsDataIOMappingError(
                    "SportsDataIO PlayerID conflicts with its documented SportRadar cross-reference"
                ) from exc

        for row in profiles:
            provider_id = _required_id(row, "PlayerID")
            first = str(row.get("FirstName") or "").strip()
            last = str(row.get("LastName") or "").strip()
            position = str(row.get("Position") or "").strip().upper()
            if not first or not last or not position:
                raise SportsDataIOMappingError(
                    "player profile lacks FirstName, LastName or Position"
                )
            full_name = f"{first} {last}"
            canonical_id = _crosswalk(session, provider_id)
            if canonical_id is None and bootstrap_new_players:
                possible_existing = session.scalars(
                    select(NFLPlayerRow).where(
                        NFLPlayerRow.full_name == full_name,
                        NFLPlayerRow.position == position,
                    )
                ).all()
                if possible_existing:
                    if provider_id not in unmapped["profiles"]:
                        unmapped["profiles"].append(provider_id)
                    continue
                canonical_id = f"nfl:player:{new_id()}"
                session.add(
                    NFLPlayerRow(
                        canonical_player_id=canonical_id,
                        full_name=full_name,
                        position=position,
                        current_team=str(row.get("Team") or "").strip().upper() or None,
                        roster_status="unknown",
                        source_provider=SOURCE_KEY,
                        source_record_id=provider_id,
                        retrieved_at=current,
                    )
                )
                session.add(
                    PlayerCrosswalkRow(
                        provider=SOURCE_KEY,
                        provider_player_id=provider_id,
                        canonical_player_id=canonical_id,
                    )
                )
                session.flush()
            if canonical_id is None:
                if provider_id not in unmapped["profiles"]:
                    unmapped["profiles"].append(provider_id)
                continue
            persist(
                _claim(
                    canonical_id=canonical_id,
                    category=EvidenceCategory.PLAYER_IDENTITY,
                    value=full_name,
                    record_id=f"profile:{provider_id}",
                    retrieved_at=current,
                    row=row,
                )
            )
            team = row.get("Team")
            if team:
                persist(
                    _claim(
                        canonical_id=canonical_id,
                        category=EvidenceCategory.TEAM_ASSIGNMENT,
                        value=str(team),
                        record_id=f"profile-team:{provider_id}:{team}",
                        retrieved_at=current,
                        row=row,
                    )
                )

        injured_provider_ids = {_required_id(row, "PlayerID") for row in injuries}
        for row in player_details:
            canonical_id = resolve(row, "player_details")
            if canonical_id is None:
                continue
            if "InjuryStatus" not in row:
                continue
            status = str(row.get("InjuryStatus") or "").strip().lower()
            provider_id = _required_id(row, "PlayerID")
            if status in _INJURY_STATUS:
                persist(
                    _claim(
                        canonical_id=canonical_id,
                        category=EvidenceCategory.INJURY,
                        value=_INJURY_STATUS[status],
                        record_id=f"player-detail-injury:{provider_id}",
                        retrieved_at=current,
                        row=row,
                    )
                )
            elif not status and provider_id not in injured_provider_ids:
                persist(
                    _claim(
                        canonical_id=canonical_id,
                        category=EvidenceCategory.INJURY,
                        value="not_reported",
                        record_id=f"player-detail-injury:{provider_id}",
                        retrieved_at=current,
                        row=row,
                        state=EvidenceState.NOT_REPORTED,
                    )
                )
            elif status:
                raise SportsDataIOMappingError(
                    "unrecognized SportsDataIO player-detail injury status"
                )

        for row in injuries:
            canonical_id = resolve(row, "injuries")
            if canonical_id is None:
                continue
            status = str(row.get("Status") or "").strip().lower()
            if status in _INJURY_STATUS:
                injury_id = _required_id(row, "InjuryID")
                persist(
                    _claim(
                        canonical_id=canonical_id,
                        category=EvidenceCategory.INJURY,
                        value=_INJURY_STATUS[status],
                        record_id=f"injury:{injury_id}",
                        retrieved_at=current,
                        row=row,
                    )
                )

        for team_row in depth_charts:
            if not isinstance(team_row, dict):
                raise SportsDataIOMappingError("depth chart team record must be an object")
            for section in ("Offense", "Defense", "SpecialTeams"):
                entries = team_row.get(section) or []
                if not isinstance(entries, list):
                    raise SportsDataIOMappingError(f"depth chart {section} must be a list")
                for row in entries:
                    if not isinstance(row, dict):
                        raise SportsDataIOMappingError(
                            "depth chart player record must be an object"
                        )
                    canonical_id = resolve(row, "depth_charts")
                    if canonical_id is None:
                        continue
                    order = row.get("DepthOrder")
                    if isinstance(order, bool) or not isinstance(order, int) or order < 1:
                        raise SportsDataIOMappingError(
                            "depth chart DepthOrder must be a positive integer"
                        )
                    role = {1: "starter", 2: "backup", 3: "third_string"}.get(order, "rotational")
                    depth_id = _required_id(row, "DepthChartID")
                    persist(
                        _claim(
                            canonical_id=canonical_id,
                            category=EvidenceCategory.DEPTH_CHART,
                            value=role,
                            record_id=f"depth:{depth_id}",
                            retrieved_at=current,
                            row=row,
                        )
                    )

        for row in transactions:
            canonical_id = resolve(row, "transactions")
            if canonical_id is None:
                continue
            transaction_type = str(row.get("Type") or "").strip().lower()
            if transaction_type not in _TRANSACTION_TYPES:
                raise SportsDataIOMappingError("unrecognized SportsDataIO transaction type")
            player_id = _required_id(row, "PlayerID")
            transaction_fingerprint = hashlib.sha256(
                (
                    f"{player_id}|{row.get('Date')}|{transaction_type}|"
                    f"{row.get('Team')}|{row.get('FormerTeam')}|{row.get('Note')}"
                ).encode()
            ).hexdigest()[:32]
            new_team = str(row.get("Team") or "none").strip().lower()
            persist(
                _claim(
                    canonical_id=canonical_id,
                    category=EvidenceCategory.TRANSACTION,
                    value=f"completed:{transaction_type}:{new_team}",
                    record_id=f"transaction:{transaction_fingerprint}",
                    retrieved_at=current,
                    row=row,
                )
            )
            if (
                transaction_type in {"signed", "promoted", "elevated", "traded"}
                and new_team != "none"
            ):
                persist(
                    _claim(
                        canonical_id=canonical_id,
                        category=EvidenceCategory.TEAM_ASSIGNMENT,
                        value=new_team.upper(),
                        record_id=f"transaction-team:{transaction_fingerprint}",
                        retrieved_at=current,
                        row=row,
                    )
                )

        for row in projections:
            canonical_id = resolve(row, "projections")
            if canonical_id is None:
                continue
            fantasy_points = row.get("FantasyPoints")
            if isinstance(fantasy_points, bool) or fantasy_points is None:
                raise SportsDataIOMappingError("projection record lacks numeric FantasyPoints")
            try:
                projected_points = float(fantasy_points)
            except (TypeError, ValueError) as exc:
                raise SportsDataIOMappingError("projection FantasyPoints must be numeric") from exc
            if not math.isfinite(projected_points):
                raise SportsDataIOMappingError("projection FantasyPoints must be finite")

            raw_scoring_format = row.get("ScoringFormat")
            scoring_format = (
                str(raw_scoring_format).strip().lower() if raw_scoring_format is not None else None
            )
            supported_scoring_formats = {"ppr", "half_ppr", "non_ppr", "custom"}
            if scoring_format and scoring_format not in supported_scoring_formats:
                raise SportsDataIOMappingError("projection ScoringFormat is not supported")

            standard_deviation = row.get("StandardDeviation")
            if standard_deviation is not None:
                if isinstance(standard_deviation, bool):
                    raise SportsDataIOMappingError("projection StandardDeviation must be numeric")
                try:
                    standard_deviation = float(standard_deviation)
                except (TypeError, ValueError) as exc:
                    raise SportsDataIOMappingError(
                        "projection StandardDeviation must be numeric"
                    ) from exc
                if (
                    not math.isfinite(standard_deviation)
                    or standard_deviation <= 0
                    or standard_deviation > 40
                ):
                    raise SportsDataIOMappingError(
                        "projection StandardDeviation must be finite and between 0 and 40"
                    )

            provider_player_id = _required_id(row, "PlayerID")
            projection_payload = {
                "player_id": canonical_id,
                "season": int(season[:4]),
                "season_type": season[4:].upper(),
                "week": week,
                "scoring_format": scoring_format,
                "projected_points": projected_points,
                "standard_deviation": standard_deviation,
            }
            if row.get("GameDate") is not None:
                projection_payload["kickoff_at"] = _provider_game_datetime(
                    row["GameDate"]
                ).isoformat()
            persist(
                _claim(
                    canonical_id=canonical_id,
                    category=EvidenceCategory.PROJECTION,
                    value=json.dumps(projection_payload, sort_keys=True, separators=(",", ":")),
                    record_id=f"projection:{season}:{week}:{provider_player_id}",
                    retrieved_at=current,
                    row=row,
                )
            )
            declared_inactive = row.get("DeclaredInactive")
            if isinstance(declared_inactive, bool):
                game_status = "inactive" if declared_inactive else "not_declared_inactive"
                persist(
                    _claim(
                        canonical_id=canonical_id,
                        category=EvidenceCategory.GAME_STATUS,
                        value=game_status,
                        record_id=f"game-status:{season}:{week}:{provider_player_id}",
                        retrieved_at=current,
                        row=row,
                        state=(
                            EvidenceState.VERIFIED
                            if declared_inactive
                            else EvidenceState.NOT_DECLARED_INACTIVE
                        ),
                    )
                )

    conflicts_after = session.scalar(select(func.count()).select_from(ConflictRow)) or 0
    new_conflicts = max(conflicts_after - conflicts_before, 0)
    has_unmapped = any(unmapped.values())
    status = "ingested"
    if has_unmapped and new_conflicts:
        status = "ingested_with_unmapped_players_and_conflicts"
    elif has_unmapped:
        status = "ingested_with_unmapped_players"
    elif new_conflicts:
        status = "ingested_with_conflicts"
    return {
        "provider": SOURCE_KEY,
        "retrieved_at": current.isoformat(),
        "counts": counts,
        "unmapped_provider_player_ids": unmapped,
        "unmapped_count": sum(len(items) for items in unmapped.values()),
        "new_conflict_count": new_conflicts,
        "status": status,
        "note": (
            "Unmapped provider IDs were not guessed; conflicting verified claims "
            "remain blocked until reviewed."
        ),
    }


def sync_sportsdataio_nfl(
    session: Session,
    *,
    settings: Any,
    season: str,
    week: int,
    transaction_date: date,
    retrieved_at: datetime | None = None,
    bootstrap_new_players: bool = False,
) -> dict[str, Any]:
    """Read the protected app setting and execute one feed batch."""
    api_key = getattr(settings, "sportsdataio_api_key", None)
    if not isinstance(api_key, str) or not api_key.strip():
        raise RuntimeError("SportsDataIO NFL API key is not configured")
    client = SportsDataIOClient(api_key)
    return ingest_sportsdataio_feeds(
        session,
        client,
        season=season,
        week=week,
        transaction_date=transaction_date,
        retrieved_at=retrieved_at,
        bootstrap_new_players=bootstrap_new_players,
    )
