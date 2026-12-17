"""Opponent transaction intelligence for D.N.A.

Consumes sourced league transaction events and a current league-specific availability
snapshot. It describes observable roster moves, cautious intent hypotheses, dropped-player
opportunities, and response questions. It does not infer motives as facts or execute moves.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Literal

TransactionType = Literal["add", "drop", "waiver", "trade", "failed_bid"]
EvidenceStatus = Literal["verified", "unknown"]
Availability = Literal["available", "rostered", "unknown"]


def _time(value: str, field: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone.")
    return parsed


@dataclass(frozen=True)
class TransactionPlayer:
    player_id: str
    player_name: str
    position: str | None = None
    nfl_team: str | None = None

    def validate(self) -> None:
        if not self.player_id.strip() or not self.player_name.strip():
            raise ValueError("Transaction player identity is required.")


@dataclass(frozen=True)
class TeamTransactionLeg:
    team_id: str
    team_name: str
    players_added: tuple[TransactionPlayer, ...] = ()
    players_dropped: tuple[TransactionPlayer, ...] = ()

    def validate(self) -> None:
        if not self.team_id.strip() or not self.team_name.strip():
            raise ValueError("Transaction team identity is required.")
        for player in self.players_added + self.players_dropped:
            player.validate()


@dataclass(frozen=True)
class LeagueTransaction:
    transaction_id: str
    league_id: str
    transaction_type: TransactionType
    status: EvidenceStatus
    occurred_at: str
    retrieved_at: str
    source: str
    team_legs: tuple[TeamTransactionLeg, ...]
    details_complete: bool = True
    faab_bid: float | None = None
    waiver_priority: int | None = None

    def validate(self, *, league_id: str, as_of: str) -> None:
        if not self.transaction_id.strip() or not self.league_id.strip():
            raise ValueError("Transaction and league identities are required.")
        if self.league_id != league_id:
            raise ValueError("Transaction league does not match the report league.")
        if self.transaction_type not in ("add", "drop", "waiver", "trade", "failed_bid"):
            raise ValueError("Unsupported transaction type.")
        if self.status not in ("verified", "unknown"):
            raise ValueError("Unsupported transaction evidence status.")
        if self.status == "verified" and not self.source.strip():
            raise ValueError("Verified transactions require a source.")
        occurred = _time(self.occurred_at, "occurred_at")
        retrieved = _time(self.retrieved_at, "retrieved_at")
        cutoff = _time(as_of, "as_of")
        if retrieved < occurred:
            raise ValueError("Transaction retrieval cannot predate the transaction.")
        if retrieved > cutoff or occurred > cutoff:
            raise ValueError("Transaction timestamps cannot be after report cutoff.")
        if not self.team_legs:
            raise ValueError("At least one team transaction leg is required.")
        for leg in self.team_legs:
            leg.validate()
        if self.transaction_type == "trade" and len(self.team_legs) < 2 and self.details_complete:
            raise ValueError("A complete trade requires at least two team legs.")
        if self.faab_bid is not None and self.faab_bid < 0:
            raise ValueError("FAAB bid cannot be negative.")
        if self.waiver_priority is not None and self.waiver_priority < 1:
            raise ValueError("Waiver priority must be positive.")


@dataclass(frozen=True)
class PlayerAvailability:
    player_id: str
    league_id: str
    status: Availability
    as_of: str
    current_owner_team_id: str | None = None

    def validate(self, *, league_id: str, as_of: str) -> None:
        if not self.player_id.strip() or self.league_id != league_id:
            raise ValueError("Availability identity must match the report league.")
        if self.status not in ("available", "rostered", "unknown"):
            raise ValueError("Unsupported availability status.")
        if self.status == "rostered" and not self.current_owner_team_id:
            raise ValueError("Rostered players require a current owner team.")
        if self.status == "available" and self.current_owner_team_id:
            raise ValueError("Available players cannot have a current owner.")
        if _time(self.as_of, "availability as_of") > _time(as_of, "as_of"):
            raise ValueError("Availability snapshot cannot be newer than report cutoff.")


def build_opponent_transaction_report(
    transactions: tuple[LeagueTransaction, ...],
    availability: tuple[PlayerAvailability, ...],
    *,
    league_id: str,
    user_team_id: str,
    as_of: str,
    history_complete: bool = False,
    availability_max_age_hours: float = 6.0,
) -> dict:
    """Summarize league-wide opponent moves and identify verified release opportunities."""
    if not league_id.strip() or not user_team_id.strip():
        raise ValueError("League and user team identities are required.")
    cutoff_time = _time(as_of, "as_of")
    if availability_max_age_hours <= 0:
        raise ValueError("Availability freshness window must be positive.")
    seen_transactions: set[str] = set()
    for event in transactions:
        event.validate(league_id=league_id, as_of=as_of)
        if event.transaction_id in seen_transactions:
            raise ValueError("Duplicate transaction ID.")
        seen_transactions.add(event.transaction_id)

    availability_by_player: dict[str, PlayerAvailability] = {}
    for item in availability:
        item.validate(league_id=league_id, as_of=as_of)
        if item.player_id in availability_by_player:
            raise ValueError("Duplicate player availability record.")
        availability_by_player[item.player_id] = item

    team_activity: dict[str, dict] = {}
    dropped: dict[str, dict] = {}
    verified_events = 0
    incomplete_events = 0
    for event in sorted(transactions, key=lambda x: x.occurred_at, reverse=True):
        if event.status != "verified":
            incomplete_events += 1
        else:
            verified_events += 1
        if not event.details_complete:
            incomplete_events += 1
        for leg in event.team_legs:
            if leg.team_id == user_team_id:
                continue
            stats = team_activity.setdefault(leg.team_id, {
                "team_id": leg.team_id, "team_name": leg.team_name,
                "transaction_count": 0, "adds": [], "drops": [],
                "position_add_counts": {}, "position_drop_counts": {},
                "trade_involvement": 0,
            })
            stats["transaction_count"] += 1
            if event.transaction_type == "trade":
                stats["trade_involvement"] += 1
            for player in leg.players_added:
                stats["adds"].append({
                    "player_id": player.player_id, "player_name": player.player_name,
                    "position": player.position, "transaction_id": event.transaction_id,
                    "occurred_at": event.occurred_at, "status": event.status,
                    "source": event.source,
                })
                if player.position:
                    stats["position_add_counts"][player.position] = stats["position_add_counts"].get(player.position, 0) + 1
            for player in leg.players_dropped:
                record = {
                    "player_id": player.player_id, "player_name": player.player_name,
                    "position": player.position, "team_id": leg.team_id,
                    "team_name": leg.team_name, "transaction_id": event.transaction_id,
                    "occurred_at": event.occurred_at, "status": event.status,
                    "source": event.source, "details_complete": event.details_complete,
                }
                stats["drops"].append(record)
                if player.position:
                    stats["position_drop_counts"][player.position] = stats["position_drop_counts"].get(player.position, 0) + 1
                dropped.setdefault(player.player_id, record)

    release_opportunities = []
    unresolved_releases = []
    for player_id, record in dropped.items():
        current = availability_by_player.get(player_id)
        if record["status"] != "verified" or not record["details_complete"]:
            action = "verify_release_and_current_availability"
            unresolved_releases.append({**record, "response": action, "reason": "release_evidence_incomplete"})
        elif current is None or current.status == "unknown":
            unresolved_releases.append({**record, "response": "check_current_league_availability", "reason": "availability_unverified"})
        elif (cutoff_time - _time(current.as_of, "availability as_of")).total_seconds() > availability_max_age_hours * 3600:
            unresolved_releases.append({**record, "response": "refresh_current_league_availability", "reason": "availability_stale", "availability_as_of": current.as_of})
        elif current.status == "available":
            release_opportunities.append({
                **record, "availability_as_of": current.as_of,
                "response": "evaluate_as_waiver_or_free_agent_target",
                "guardrail": "Check player role, health, schedule, scoring fit, roster cost and waiver rules before recommending a claim.",
            })
        else:
            unresolved_releases.append({
                **record, "response": "monitor_current_owner",
                "reason": "player_is_now_rostered",
                "current_owner_team_id": current.current_owner_team_id,
            })

    teams = []
    for stats in team_activity.values():
        add_positions = sorted(stats["position_add_counts"], key=lambda p: (-stats["position_add_counts"][p], p))
        drop_positions = sorted(stats["position_drop_counts"], key=lambda p: (-stats["position_drop_counts"][p], p))
        hypotheses = []
        if add_positions:
            hypotheses.append({
                "hypothesis": "recent_roster_investment",
                "positions": add_positions,
                "basis": "Observed acquisitions at these positions; motive and expected role are unconfirmed.",
                "confidence": "low",
            })
        if drop_positions:
            hypotheses.append({
                "hypothesis": "roster_slot_reallocation",
                "positions": drop_positions,
                "basis": "Observed releases at these positions; this does not prove the team considers those positions weak.",
                "confidence": "low",
            })
        stats["likely_roster_focus_hypotheses"] = hypotheses
        stats["response_questions"] = [
            "Did the move create a new starter, handcuff, or matchup-specific option?",
            "Did the move expose a newly available player worth adding?",
            "Does this opponent now have a positional or schedule advantage that needs a counter?",
            "Is the move temporary, injury-driven, or supported by a lasting role change?",
        ]
        teams.append(stats)

    teams.sort(key=lambda item: (-item["transaction_count"], item["team_name"].casefold()))
    report_ready = history_complete and incomplete_events == 0
    return {
        "league_id": league_id, "user_team_id": user_team_id, "as_of": as_of,
        "transaction_count": len(transactions), "history_complete": history_complete, "verified_transaction_count": verified_events,
        "incomplete_transaction_evidence_count": incomplete_events,
        "opponent_activity": teams,
        "dropped_player_opportunities": release_opportunities,
        "unresolved_dropped_players": unresolved_releases,
        "assessment_status": "ready_for_human_review" if report_ready else "incomplete_evidence",
        "guardrails": [
            "Analyze opponent activity league-wide but exclude the user's own team from opponent strategy summaries.",
            "A drop is a historical transaction, not proof the player is currently available; current league-specific availability is required.",
            "Transaction behavior supports cautious intent hypotheses only; motives, role changes and strategic plans are not facts.",
            "Trades with incomplete sides cannot be described as complete player exchanges.",
            "Do not recommend a counter-move without checking current rosters, player status, role, matchup, league scoring and acquisition rules.",
            "No roster moves, waiver claims or trades are executed by this report.",
        ],
        "limitations": [
            "The caller must supply fresh, league-scoped provider transaction history and current player availability.",
            "A provider's bounded or truncated transaction history must be reflected as incomplete evidence by the caller through history_complete=False.",
            "This module does not fetch provider data, player news, projections or waiver rules.",
        ],
    }
