"""Evidence-gated resolution of ESPN transaction descriptions to Yahoo roster players.

ESPN's observed transaction feed lacks stable player IDs. This resolver only
links a transaction when exactly one rostered Yahoo player full name appears
as an exact normalized substring in the source description. Ambiguous/unmatched
transactions are held and never guessed.
"""
from collections.abc import Iterable
from __future__ import annotations

from dataclasses import dataclass
import re

from .data_ingestion import RawNFLUpdate
from .models import EventKind, EvidenceStatus
from .transaction_feed import NFLTransaction
from .yahoo_truth import YahooTeamRoster

@dataclass(frozen=True)
class TransactionResolution:
    league_key: str
    transaction_id: str
    status: str
    candidate_count: int
    player_key: str | None
    player_name: str | None
    reason: str
    update: RawNFLUpdate | None

def _normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())

def resolve_transaction_for_league(
    transaction: NFLTransaction,
    *,
    league_key: str,
    rosters: Iterable[YahooTeamRoster],
) -> TransactionResolution:
    if not league_key.strip():
        raise ValueError("league_key is required")
    roster_rows = tuple(rosters)
    if not roster_rows:
        raise ValueError("league rosters are required")
    if any(not roster.team_key.startswith(league_key + ".t.") for roster in roster_rows):
        raise ValueError("roster set contains a team from another Yahoo league")

    description = _normalize(transaction.description)
    if not description:
        return TransactionResolution(
            league_key, transaction.record_id, "unmatched", 0, None, None,
            "transaction description is blank", None,
        )

    matches: dict[str, str] = {}
    for roster in roster_rows:
        for player in roster.players:
            normalized_name = _normalize(player.full_name)
            if len(normalized_name) < 5:
                continue
            if normalized_name in description:
                matches[player.player_key] = player.full_name

    if not matches:
        return TransactionResolution(
            league_key, transaction.record_id, "unmatched", 0, None, None,
            "no exact rostered-player name match in source description", None,
        )
    if len(matches) != 1:
        return TransactionResolution(
            league_key, transaction.record_id, "ambiguous", len(matches), None, None,
            "multiple rostered players match source description; identity held",
            None,
        )

    player_key, player_name = next(iter(matches.items()))
    update = RawNFLUpdate(
        source=transaction.evidence.source,
        source_record_id=transaction.record_id,
        kind=EventKind.TRANSACTION,
        player_name=player_name,
        team=transaction.team,
        occurred_at=transaction.occurred_at,
        retrieved_at=transaction.retrieved_at,
        status=EvidenceStatus.INFERRED,
        statement=(
            f"Roster-linked ESPN transaction for {player_name} ({transaction.team}): "
            f"{transaction.transaction_type}; source description: {transaction.description}"
        ),
        source_url=transaction.evidence.source_url,
    )
    return TransactionResolution(
        league_key, transaction.record_id, "resolved", 1, player_key,
        player_name, "exact unique full-name match in this league's rosters", update,
    )
