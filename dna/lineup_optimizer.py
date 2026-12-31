"""Legal roster-slot optimizer for verified fantasy rosters.

This solves the maximum-projected-points assignment problem for explicit league
slots. It is deliberately not a matchup win-probability model: opponent context,
correlated player outcomes, and risk preferences must be supplied by separately
validated decision layers.
"""
from __future__ import annotations

from math import isfinite
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MODEL_VERSION = "dna-legal-lineup-assignment-v1"
_ALLOWED_POSITIONS = {"QB", "RB", "WR", "TE", "K", "DEF"}
_FLEX_POSITIONS = {"RB", "WR", "TE"}


class RosterPlayer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    player_id: str = Field(min_length=1, max_length=160)
    name: str = Field(min_length=1, max_length=160)
    eligible_positions: list[str] = Field(min_length=1, max_length=6)
    projected_points: float
    availability_status: Literal["active", "questionable", "doubtful", "out", "bye", "unknown"]
    availability_verified: bool

    @field_validator("eligible_positions")
    @classmethod
    def normalize_positions(cls, values: list[str]) -> list[str]:
        normalized = list(dict.fromkeys(value.strip().upper() for value in values))
        if not normalized or any(value not in _ALLOWED_POSITIONS for value in normalized):
            raise ValueError("eligible_positions contains an unsupported position")
        return normalized

    @field_validator("projected_points")
    @classmethod
    def finite_projection(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("projected_points must be finite")
        return value

    @model_validator(mode="after")
    def require_verified_availability(self):
        if not self.availability_verified or self.availability_status == "unknown":
            raise ValueError(f"availability must be verified for {self.player_id}")
        return self


class LineupOptimizationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    league_id: str = Field(min_length=1, max_length=160)
    team_id: str = Field(min_length=1, max_length=160)
    scoring_configuration_hash: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
    as_of: str = Field(min_length=1, max_length=64)
    players: list[RosterPlayer] = Field(min_length=1, max_length=40)
    slot_counts: dict[str, int]
    current_lineup: dict[str, str] = Field(default_factory=dict)
    locked_slots: list[str] = Field(default_factory=list)

    @field_validator("slot_counts")
    @classmethod
    def normalize_slots(cls, slots: dict[str, int]) -> dict[str, int]:
        normalized = {key.strip().upper(): value for key, value in slots.items()}
        if not normalized or any(key not in _ALLOWED_POSITIONS | {"FLEX"} for key in normalized):
            raise ValueError("slot_counts contains an unsupported lineup slot")
        if any(not isinstance(value, int) or isinstance(value, bool) or value < 0 for value in normalized.values()):
            raise ValueError("slot counts must be non-negative integers")
        if sum(normalized.values()) < 1 or sum(normalized.values()) > 20:
            raise ValueError("lineup must contain between 1 and 20 slots")
        return {key: value for key, value in normalized.items() if value > 0}

    @model_validator(mode="after")
    def validate_roster_and_locks(self):
        ids = [player.player_id for player in self.players]
        if len(ids) != len(set(ids)):
            raise ValueError("roster player IDs must be unique")
        slots = [f"{position}{index + 1}" for position, count in self.slot_counts.items() for index in range(count)]
        if len(self.current_lineup) != len(set(self.current_lineup)):
            raise ValueError("current lineup slot names must be unique")
        if any(slot not in slots for slot in self.current_lineup):
            raise ValueError("current lineup contains a slot not defined by slot_counts")
        if any(slot not in self.current_lineup for slot in self.locked_slots):
            raise ValueError("every locked slot must have a current assignment")
        locked_players = [self.current_lineup[slot] for slot in self.locked_slots]
        if len(locked_players) != len(set(locked_players)):
            raise ValueError("a player cannot occupy multiple locked slots")
        player_by_id = {player.player_id: player for player in self.players}
        for slot in self.locked_slots:
            player_id = self.current_lineup[slot]
            player = player_by_id.get(player_id)
            if player is None:
                raise ValueError(f"locked player {player_id} is not on the verified roster")
            if not _is_eligible(player, slot.removesuffix(str(int(''.join(filter(str.isdigit, slot)) or '0')))):
                # The explicit slot prefix is checked below without relying on player position order.
                position = ''.join(character for character in slot if not character.isdigit())
                if not _is_eligible(player, position):
                    raise ValueError(f"locked player {player_id} is ineligible for {slot}")
        return self


def _slot_position(slot: str) -> str:
    return "".join(character for character in slot if not character.isdigit())


def _is_eligible(player: RosterPlayer, position: str) -> bool:
    if position == "FLEX":
        return bool(_FLEX_POSITIONS.intersection(player.eligible_positions))
    return position in player.eligible_positions


def _hungarian_min(cost: list[list[float]]) -> list[int]:
    """Minimum-cost rectangular assignment; rows <= columns; returns column per row."""
    n = len(cost)
    m = len(cost[0]) if n else 0
    if n > m:
        raise ValueError("not enough roster players to fill every lineup slot")
    u = [0.0] * (n + 1)
    v = [0.0] * (m + 1)
    p = [0] * (m + 1)
    way = [0] * (m + 1)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [float("inf")] * (m + 1)
        used = [False] * (m + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = float("inf")
            j1 = 0
            for j in range(1, m + 1):
                if not used[j]:
                    current = cost[i0 - 1][j - 1] - u[i0] - v[j]
                    if current < minv[j]:
                        minv[j] = current
                        way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            if not isfinite(delta):
                raise ValueError("no legal lineup assignment exists")
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    assignment = [-1] * n
    for j in range(1, m + 1):
        if p[j]:
            assignment[p[j] - 1] = j - 1
    return assignment


def optimize_legal_lineup(decision: LineupOptimizationInput | dict) -> dict:
    """Maximize projected points under exact roster eligibility and locked-slot rules."""
    item = LineupOptimizationInput.model_validate(decision)
    player_by_id = {player.player_id: player for player in item.players}
    slots = [
        f"{position}{index + 1}"
        for position in sorted(item.slot_counts)
        for index in range(item.slot_counts[position])
    ]
    fixed = {slot: item.current_lineup[slot] for slot in item.locked_slots}
    fixed_player_ids = set(fixed.values())
    remaining_slots = [slot for slot in slots if slot not in fixed]
    candidates = sorted(
        (player for player in item.players
         if player.player_id not in fixed_player_ids
         and player.availability_status not in {"out", "bye"}),
        key=lambda player: player.player_id,
    )
    if len(candidates) < len(remaining_slots):
        raise ValueError("not enough available roster players to fill remaining lineup slots")
    if any(player.availability_status == "unknown" for player in item.players):
        raise ValueError("unknown availability cannot be used in a lineup optimization")

    if remaining_slots:
        max_points = max(player.projected_points for player in candidates)
        forbidden = 1e12
        costs = []
        for slot in remaining_slots:
            position = _slot_position(slot)
            costs.append([
                max_points - player.projected_points if _is_eligible(player, position) else forbidden
                for player in candidates
            ])
        chosen_columns = _hungarian_min(costs)
        for slot, column in zip(remaining_slots, chosen_columns, strict=True):
            player = candidates[column]
            if not _is_eligible(player, _slot_position(slot)):
                raise ValueError(f"no legal player assignment exists for {slot}")
            fixed[slot] = player.player_id

    starters = []
    for slot in slots:
        player = player_by_id[fixed[slot]]
        starters.append({
            "slot": slot,
            "player_id": player.player_id,
            "name": player.name,
            "position": player.eligible_positions[0],
            "projected_points": round(player.projected_points, 4),
            "locked": slot in item.locked_slots,
            "availability_status": player.availability_status,
        })
    started = set(fixed.values())
    bench = [
        {"player_id": player.player_id, "name": player.name,
         "eligible_positions": player.eligible_positions,
         "projected_points": round(player.projected_points, 4),
         "availability_status": player.availability_status}
        for player in sorted(item.players, key=lambda player: (-player.projected_points, player.player_id))
        if player.player_id not in started
    ]
    return {
        "model_version": MODEL_VERSION,
        "league_id": item.league_id,
        "team_id": item.team_id,
        "scoring_configuration_hash": item.scoring_configuration_hash.lower(),
        "as_of": item.as_of,
        "objective": "maximize_expected_projected_points",
        "is_matchup_win_probability_optimized": False,
        "starter_count": len(starters),
        "projected_starter_points": round(sum(row["projected_points"] for row in starters), 4),
        "starters": starters,
        "bench": bench,
        "limitations": [
            "Requires projections already expressed in the exact league scoring format.",
            "Does not model opponent lineup, correlated outcomes, or team win probability.",
            "Questionable and doubtful players remain eligible when availability is verified; their projection must already reflect the risk.",
            "Locked assignments are preserved and cannot be moved.",
        ],
    }
