"""Verify waiver evidence references against the registered point-in-time claim ledger."""
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import SourceClaimRow, SourceRegistryRow
from app.services.waiver_ranking import WaiverRankingCandidate


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _verify_claim(
    session: Session,
    *,
    record_id: str,
    source_key: str,
    player_id: str,
    category: str,
    retrieved_at: datetime,
    now: datetime,
    max_age: timedelta,
) -> None:
    claim = session.get(SourceClaimRow, record_id)
    if (
        claim is None
        or claim.source_key != source_key
        or claim.subject_type != "player"
        or claim.subject_id != player_id
        or claim.claim_type != category
        or claim.evidence_class != "verified_fact"
    ):
        raise PermissionError("waiver evidence does not resolve to a verified source claim for this player")
    registry = session.scalar(select(SourceRegistryRow).where(\n        SourceRegistryRow.provider_key == claim.source_key\n    ))
    if registry is None or not registry.enabled or category not in registry.supported_categories:
        raise PermissionError("waiver evidence source is not enabled for this category")
    captured_at = _utc(claim.captured_at)
    observed_at = _utc(retrieved_at)
    checked_at = _utc(now)
    if captured_at > checked_at or checked_at - captured_at > max_age:
        raise PermissionError("waiver source claim is stale or future-dated")
    if abs((captured_at - observed_at).total_seconds()) > 1:
        raise PermissionError("waiver evidence timestamp does not match its source claim")


def verify_waiver_candidate_claims(
    session: Session,
    candidate: WaiverRankingCandidate,
    *,
    now: datetime,
) -> None:
    """Require each asserted evidence item to resolve to a fresh registered claim."""
    decision = candidate.decision
    for player in (decision.add_player, decision.drop_player):
        for item in player.evidence:
            max_age = {
                "team_assignment": timedelta(hours=24),
                "transaction": timedelta(hours=6),
                "injury": timedelta(hours=4),
                "depth_chart": timedelta(hours=12),
                "player_usage": timedelta(hours=24),
                "opponent_defense": timedelta(hours=24),
                "schedule": timedelta(days=7),
            }.get(item.category)
            if max_age is None:
                raise PermissionError("waiver evidence category is not supported")
            _verify_claim(
                session,
                record_id=item.source_record_id,
                source_key=item.source,
                player_id=player.player_id,
                category=item.category,
                retrieved_at=item.retrieved_at,
                now=now,
                max_age=max_age,
            )
    _verify_claim(
        session,
        record_id=candidate.game_state_record_id,
        source_key=candidate.game_state_source,
        player_id=decision.add_player.player_id,
        category="game_state",
        retrieved_at=candidate.game_state_retrieved_at,
        now=now,
        max_age=timedelta(hours=6),
    )
    game_claim = session.get(SourceClaimRow, candidate.game_state_record_id)
    if (game_claim.metadata_json or {}).get("game_state") != candidate.game_state:
        raise PermissionError("game-state value does not match the registered source claim")
