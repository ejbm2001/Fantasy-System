"""Construct League Truth only from authenticated Yahoo persistence and verified claims."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    LeagueProfileRow,
    SourceClaimRow,
    SourceRegistryRow,
    YahooTeamRosterPlayerRow,
    YahooTeamRosterSnapshotRow,
)
from app.services.league_truth_gate import (
    DecisionKind,
    DecisionRequest,
    LeagueScope,
    LeagueTruthSnapshot,
)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _metadata_time(value: object, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"verified matchup claim is missing {field}")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"verified matchup claim has invalid {field}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"verified matchup claim {field} must include a timezone")
    return parsed.astimezone(UTC)


def _enabled_claim(
    session: Session,
    *,
    claim: SourceClaimRow,
    category: str,
    evidence_class: str = "verified_fact",
) -> None:
    registry = session.scalar(select(SourceRegistryRow).where(
        SourceRegistryRow.provider_key == claim.source_key
    ))
    if (
        registry is None
        or not registry.enabled
        or category not in registry.supported_categories
        or claim.claim_type != category
        or claim.evidence_class != evidence_class
    ):
        raise PermissionError(f"source claim is not authorized for {category}")


def build_authenticated_yahoo_matchup_snapshot(
    session: Session,
    *,
    owner_id: str,
    provider_user_id: str,
    league_id: str,
    season: int,
    week: int,
    relevant_player_ids: frozenset[str],
    now: datetime | None = None,
) -> tuple[LeagueTruthSnapshot, str]:
    """Build exact own/opponent truth from fresh authenticated team snapshots.

    A point-in-time, verified matchup-schedule claim supplies opponent identity and
    lock/cutoff timestamps. Verified player-status claims supply active/inactive state.
    No caller-supplied roster, opponent ID, schedule time, or verification boolean is
    trusted by this builder.
    """
    checked_at = _utc(now or datetime.now(UTC))
    if not owner_id.strip() or not provider_user_id.strip() or not league_id.strip():
        raise ValueError("authenticated owner, Yahoo user, and league IDs are required")
    if not 2000 <= season <= 2100 or not 1 <= week <= 22:
        raise ValueError("season or week is outside the supported range")
    if not relevant_player_ids or any(not value.strip() for value in relevant_player_ids):
        raise ValueError("complete user and opponent lineup player IDs are required")

    profile = session.scalar(select(LeagueProfileRow).where(
        LeagueProfileRow.owner_id == owner_id,
        LeagueProfileRow.provider == "yahoo",
        LeagueProfileRow.provider_user_id == provider_user_id,
        LeagueProfileRow.provider_league_id == league_id,
        LeagueProfileRow.season == season,
    ))
    if (
        profile is None
        or profile.verification_state != "verified"
        or not profile.provider_team_id
    ):
        raise ValueError("exact authenticated Yahoo league/team profile is required")
    profile_time = _utc(profile.retrieved_at)
    if checked_at < profile_time or checked_at - profile_time > timedelta(hours=24):
        raise ValueError("authenticated Yahoo league settings are stale or future-dated")
    dna = profile.configuration.get("_dna", {}) if isinstance(profile.configuration, dict) else {}
    league_key = str(dna.get("league_key", "")).strip()
    league_key_parts = league_key.split(".")
    if (
        dna.get("verification_source") != "authenticated_yahoo_oauth_import"
        or dna.get("provider_user_id") != provider_user_id
        or dna.get("team_key") != f"{league_key}.t.{profile.provider_team_id}"
        or len(league_key_parts) != 3
        or league_key_parts[1] != "l"
        or league_key_parts[2] != league_id
    ):
        raise PermissionError("league profile lacks exact authenticated Yahoo OAuth provenance")

    schedule_subject = f"{league_id}:{profile.provider_team_id}:{season}:w{week}"
    schedule_claim = session.scalar(
        select(SourceClaimRow)
        .where(
            SourceClaimRow.subject_type == "league_matchup",
            SourceClaimRow.subject_id == schedule_subject,
            SourceClaimRow.claim_type == "matchup_schedule",
            SourceClaimRow.evidence_class == "verified_fact",
        )
        .order_by(SourceClaimRow.captured_at.desc(), SourceClaimRow.created_at.desc())
        .limit(1)
    )
    if schedule_claim is None:
        raise ValueError("verified point-in-time matchup schedule claim is required")
    _enabled_claim(session, claim=schedule_claim, category="matchup_schedule")
    schedule_time = _utc(schedule_claim.captured_at)
    if checked_at < schedule_time or checked_at - schedule_time > timedelta(hours=1):
        raise ValueError("matchup schedule claim is stale or future-dated")
    metadata = schedule_claim.metadata_json or {}
    try:
        schedule_season = int(metadata.get("season", -1))
        schedule_week = int(metadata.get("week", -1))
    except (TypeError, ValueError) as exc:
        raise ValueError("matchup schedule claim has invalid season/week metadata") from exc
    if (
        str(metadata.get("league_id")) != league_id
        or str(metadata.get("team_id")) != profile.provider_team_id
        or isinstance(metadata.get("season"), bool)
        or isinstance(metadata.get("week"), bool)
        or schedule_season != season
        or schedule_week != week
    ):
        raise ValueError("matchup schedule claim does not match the exact league/team/week")
    opponent_team_id = str(metadata.get("opponent_team_id", "")).strip()
    if not opponent_team_id.isdigit() or opponent_team_id == profile.provider_team_id:
        raise ValueError("verified matchup schedule has an invalid opponent team ID")
    lineup_lock_at = _metadata_time(metadata.get("lineup_lock_at"), "lineup_lock_at")
    event_cutoff_at = _metadata_time(metadata.get("event_cutoff_at"), "event_cutoff_at")
    if not checked_at < lineup_lock_at <= event_cutoff_at:
        raise ValueError("verified matchup lock/cutoff times are not in the future")

    roster_snapshots = session.scalars(select(YahooTeamRosterSnapshotRow).where(
        YahooTeamRosterSnapshotRow.owner_id == owner_id,
        YahooTeamRosterSnapshotRow.provider == "yahoo",
        YahooTeamRosterSnapshotRow.provider_user_id == provider_user_id,
        YahooTeamRosterSnapshotRow.provider_league_id == league_id,
        YahooTeamRosterSnapshotRow.season == season,
        YahooTeamRosterSnapshotRow.week == week,
        YahooTeamRosterSnapshotRow.provider_team_id.in_(
            [profile.provider_team_id, opponent_team_id]
        ),
    )).all()
    latest: dict[str, YahooTeamRosterSnapshotRow] = {}
    for row in roster_snapshots:
        previous = latest.get(row.provider_team_id)
        if previous is None or _utc(row.retrieved_at) > _utc(previous.retrieved_at):
            latest[row.provider_team_id] = row
    expected_teams = {profile.provider_team_id, opponent_team_id}
    if set(latest) != expected_teams:
        raise ValueError("fresh authenticated Yahoo snapshots for both matchup teams are required")
    snapshot_times = {_utc(row.retrieved_at) for row in latest.values()}
    if len(snapshot_times) != 1:
        raise ValueError("both authenticated team snapshots must share one retrieval timestamp")
    retrieved_at = next(iter(snapshot_times))
    if checked_at < retrieved_at or checked_at - retrieved_at > timedelta(minutes=15):
        raise ValueError("authenticated Yahoo team roster snapshots are stale or future-dated")

    players = session.scalars(select(YahooTeamRosterPlayerRow).where(
        YahooTeamRosterPlayerRow.snapshot_id.in_([row.id for row in latest.values()])
    )).all()
    by_snapshot: dict[str, dict[str, YahooTeamRosterPlayerRow]] = {}
    for player in players:
        by_snapshot.setdefault(player.snapshot_id, {})[player.canonical_player_id] = player
    for team_id, row in latest.items():
        members = by_snapshot.get(row.id, {})
        if (
            row.completeness_state != "authenticated_verified"
            or row.source_provider != "yahoo"
            or not row.source_record_id.startswith("yahoo:authenticated:")
            or row.provider_team_key != f"{league_key}.t.{team_id}"
            or row.player_count < 1
            or len(members) != row.player_count
            or any(
                member.eligibility_state != "verified"
                or not member.eligible_positions
                for member in members.values()
            )
        ):
            raise ValueError(f"authenticated Yahoo roster or eligibility is incomplete for team {team_id}")

    own_row = latest[profile.provider_team_id]
    opponent_row = latest[opponent_team_id]
    own_ids = frozenset(by_snapshot[own_row.id])
    opponent_ids = frozenset(by_snapshot[opponent_row.id])
    if not relevant_player_ids.issubset(own_ids | opponent_ids):
        raise ValueError("lineup contains a player outside the authenticated matchup rosters")
    if own_ids.intersection(opponent_ids):
        raise ValueError("authenticated Yahoo rosters contain overlapping player identities")

    statuses: dict[str, str] = {}
    status_times: list[datetime] = []
    conflicts: set[str] = set()
    for player_id in relevant_player_ids:
        claims = session.scalars(
            select(SourceClaimRow)
            .where(
                SourceClaimRow.subject_type == "player",
                SourceClaimRow.subject_id == player_id,
                SourceClaimRow.claim_type == "player_status",
                SourceClaimRow.evidence_class == "verified_fact",
            )
            .order_by(SourceClaimRow.captured_at.desc(), SourceClaimRow.created_at.desc())
            .limit(5)
        ).all()
        if not claims:
            raise ValueError(f"verified current player-status claim is missing for {player_id}")
        newest_time = _utc(claims[0].captured_at)
        if checked_at < newest_time or checked_at - newest_time > timedelta(minutes=15):
            raise ValueError(f"player-status claim is stale or future-dated for {player_id}")
        newest = [claim for claim in claims if _utc(claim.captured_at) == newest_time]
        values = set()
        for claim in newest:
            _enabled_claim(session, claim=claim, category="player_status")
            value = str((claim.metadata_json or {}).get("status", "")).strip().lower()
            if not value:
                raise ValueError(f"player-status claim has no normalized status for {player_id}")
            values.add(value)
        if len(values) > 1:
            conflicts.add(player_id)
            statuses[player_id] = "unknown"
        else:
            statuses[player_id] = next(iter(values))
        status_times.append(newest_time)

    opponent_eligibility = {
        player_id: tuple(sorted(str(value).strip().upper() for value in row.eligible_positions))
        for player_id, row in by_snapshot[opponent_row.id].items()
    }
    snapshot = LeagueTruthSnapshot(
        scope=LeagueScope(
            owner_id=owner_id,
            provider="yahoo",
            sport="nfl",
            league_id=league_id,
            season=season,
            team_id=profile.provider_team_id,
        ),
        retrieved_at=retrieved_at,
        verification_state="provider_verified",
        complete=True,
        roster_player_ids=own_ids,
        evidence_times={
            "roster": retrieved_at,
            "settings": profile_time,
            "player_news": min(status_times),
            "matchup": schedule_time,
            "opponent_roster": retrieved_at,
            "schedule": schedule_time,
        },
        player_status=statuses,
        player_conflicts=frozenset(conflicts),
        opponent_roster_complete=True,
        schedule_complete=True,
        scoring_settings_verified=True,
        opponent_team_id=opponent_team_id,
        opponent_roster_player_ids=opponent_ids,
        opponent_eligible_positions=opponent_eligibility,
        lineup_lock_at=lineup_lock_at,
        matchup_event_cutoff_at=event_cutoff_at,
    )
    return snapshot, opponent_team_id


def build_matchup_decision_request(
    snapshot: LeagueTruthSnapshot,
    *,
    evaluated_at: datetime,
    relevant_player_ids: frozenset[str],
) -> DecisionRequest:
    """Build the MATCHUP request from the already server-verified snapshot scope."""
    return DecisionRequest(
        scope=snapshot.scope,
        kind=DecisionKind.MATCHUP,
        evaluated_at=evaluated_at,
        relevant_player_ids=relevant_player_ids,
    )
