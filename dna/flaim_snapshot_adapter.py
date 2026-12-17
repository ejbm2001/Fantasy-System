"""Normalize connected Flaim league snapshots for D.N.A. opponent intelligence.

This is a pure adapter: callers pass snapshots already retrieved through authorized
Flaim tools. It performs no network calls and never treats a partial roster/transaction
window as complete.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .opponent_transaction_intelligence import (
    LeagueTransaction, PlayerAvailability, TeamTransactionLeg, TransactionPlayer,
)


def _iso_timestamp(value: Any) -> str:
    if not isinstance(value, (int, float)):
        raise ValueError("Flaim transaction timestamp must be Unix milliseconds.")
    return datetime.fromtimestamp(value / 1000, tz=timezone.utc).isoformat()


def _player(value: dict[str, Any]) -> TransactionPlayer:
    return TransactionPlayer(
        player_id=str(value.get("id", "")).strip(),
        player_name=str(value.get("name", "")).strip(),
        position=value.get("position"),
        nfl_team=value.get("team"),
    )


def normalize_flaim_opponent_snapshot(
    transaction_snapshot: dict[str, Any],
    roster_snapshot: dict[str, Any],
    *,
    league_id: str,
    user_team_id: str,
    retrieved_at: str,
    history_window_complete: bool = False,
) -> dict[str, Any]:
    """Convert Flaim Yahoo/ESPN/Sleeper-shaped snapshots into D.N.A. records.

    Team IDs must use the exact same provider-native representation in both snapshots
    and in user_team_id. Roster absence proves availability only when the all-team
    roster snapshot is explicitly complete. retrieved_at must be a timezone-aware
    ISO 8601 string; the normalized output preserves its parsed timestamp.
    """
    if not league_id.strip() or not user_team_id.strip():
        raise ValueError("League and user team IDs are required.")
    retrieved = datetime.fromisoformat(retrieved_at.replace("Z", "+00:00"))
    if retrieved.tzinfo is None:
        raise ValueError("retrieved_at must include a timezone.")

    tx_data = transaction_snapshot.get("data", transaction_snapshot)
    roster_data = roster_snapshot.get("data", roster_snapshot)
    tx_league = str(tx_data.get("league_id", tx_data.get("leagueId", league_id)))
    roster_league = str(roster_data.get("leagueId", roster_data.get("league_id", league_id)))
    if tx_league != league_id or roster_league != league_id:
        raise ValueError("Flaim snapshot league identity mismatch.")

    teams = roster_data.get("teams") or []
    team_names = {str(t.get("teamId")): str(t.get("teamName") or t.get("ownerName") or t.get("teamId")) for t in teams}
    transactions = []
    for raw in tx_data.get("transactions") or []:
        raw_type = str(raw.get("type", "")).lower()
        if raw_type not in {"add", "drop", "waiver", "trade", "failed_bid"}:
            continue
        timestamp = raw.get("timestamp")
        if timestamp is None:
            # Undated activity cannot be normalized into a verified, time-bounded event.
            continue
        occurred_at = _iso_timestamp(timestamp)
        raw_team_ids = [str(x) for x in (raw.get("team_ids") or [])]
        added = tuple(_player(p) for p in (raw.get("players_added") or []) if p.get("id") and p.get("name"))
        dropped = tuple(_player(p) for p in (raw.get("players_dropped") or []) if p.get("id") and p.get("name"))
        details_complete = not bool(raw.get("trade_details_unavailable"))
        legs = []
        if raw_type == "trade" and raw.get("trade_sides"):
            for side in raw["trade_sides"]:
                tid = str(side.get("team_id", ""))
                if not tid:
                    details_complete = False
                    continue
                legs.append(TeamTransactionLeg(
                    tid, team_names.get(tid, tid),
                    tuple(_player(p) for p in (side.get("acquired") or []) if p.get("id") and p.get("name")),
                    tuple(_player(p) for p in (side.get("gave_up") or []) if p.get("id") and p.get("name")),
                ))
        else:
            if raw_type == "trade" and len(raw_team_ids) > 1:
                # Without explicit trade sides, don't guess which team acquired which player.
                details_complete = False
                legs = [TeamTransactionLeg(tid, team_names.get(tid, tid)) for tid in raw_team_ids]
            else:
                legs = [
                    TeamTransactionLeg(
                        tid, team_names.get(tid, tid),
                        added if index == 0 else (),
                        dropped if index == 0 else (),
                    )
                    for index, tid in enumerate(raw_team_ids)
                ]
        if not legs:
            continue
        event_status = "verified" if raw.get("status") == "complete" else "unknown"
        if raw_type == "failed_bid":
            event_status = "verified" if raw.get("status") in {"failed", "complete"} else "unknown"
        transactions.append(LeagueTransaction(
            transaction_id=str(raw.get("transaction_id") or ""),
            league_id=league_id,
            transaction_type=raw_type,
            status=event_status,
            occurred_at=occurred_at,
            retrieved_at=retrieved_at,
            source=f"Flaim:{tx_data.get('source') or 'league_transactions'}",
            team_legs=tuple(legs),
            details_complete=details_complete,
            faab_bid=raw.get("faab_bid"),
            waiver_priority=raw.get("waiver_priority"),
        ))

    roster_complete = bool(roster_data.get("complete")) and not roster_data.get("missingTeams")
    owners: dict[str, str] = {}
    for team in teams:
        tid = str(team.get("teamId", ""))
        for player in team.get("players") or []:
            pid = str(player.get("playerId", player.get("id", "")))
            if pid:
                owners[pid] = tid

    dropped_ids = {
        p.player_id for event in transactions for leg in event.team_legs for p in leg.players_dropped
    }
    availability = []
    for pid in sorted(dropped_ids):
        owner = owners.get(pid)
        if owner:
            status = "rostered"
        elif roster_complete:
            status = "available"
        else:
            status = "unknown"
        availability.append(PlayerAvailability(
            player_id=pid, league_id=league_id, status=status,
            as_of=retrieved_at, current_owner_team_id=owner,
        ))

    limitations = tx_data.get("limitations") or {}
    transaction_complete = (
        history_window_complete
        and not tx_data.get("warning")
        and not tx_data.get("possibly_truncated")
        and not tx_data.get("truncated")
        and not tx_data.get("dropped_invalid_timestamp_count")
        and not any(bool(v) for v in limitations.values())
    )
    return {
        "league_id": league_id,
        "user_team_id": user_team_id,
        "as_of": retrieved.isoformat(),
        "transactions": tuple(transactions),
        "availability": tuple(availability),
        "transaction_history_complete": transaction_complete,
        "roster_snapshot_complete": roster_complete,
        "coverage": {
            "transaction_count_returned": len(transactions),
            "roster_team_count_returned": len(teams),
            "roster_snapshot_complete": roster_complete,
            "transaction_history_complete": transaction_complete,
            "source": tx_data.get("source"),
            "window": tx_data.get("window"),
            "limitations": limitations,
            "warning": tx_data.get("warning"),
        },
    }
