"""NFL-wide contract monitoring and descriptive post-signing outcome review.

The module is provider-neutral: upstream adapters must normalize and attest
source records before creating ContractSnapshot instances. Contract changes
are signals to investigate, never causal proof of a fantasy production boost.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum

from .contracts import ContractEventKind
from .models import EvidenceRecord, EvidenceStatus


class ContractChangeClass(str, Enum):
    FIRST_RECORDED_DEAL = "first_recorded_deal"
    EXTENSION = "extension"
    NEW_TEAM = "new_team"
    COMPENSATION_INCREASE = "compensation_increase"
    GUARANTEE_INCREASE = "guarantee_increase"
    TERMS_REVISED = "terms_revised"


@dataclass(frozen=True)
class ContractSnapshot:
    player_id: str
    player_name: str
    team: str
    position: str
    signed_at: datetime
    contract_type: str
    years: int | None
    total_value_usd: int | None
    apy_usd: int | None
    guaranteed_usd: int | None
    free_agency_year: int | None
    evidence: EvidenceRecord

    def __post_init__(self) -> None:
        if not all(value.strip() for value in
                   (self.player_id, self.player_name, self.team, self.position,
                    self.contract_type)):
            raise ValueError("player identity, team, position, and contract type are required")
        if self.signed_at.tzinfo is None or self.signed_at.utcoffset() is None:
            raise ValueError("signed_at must be timezone-aware")
        if self.evidence.status is EvidenceStatus.UNKNOWN:
            raise ValueError("unknown evidence cannot establish a contract snapshot")
        for name in ("years", "total_value_usd", "apy_usd", "guaranteed_usd",
                     "free_agency_year"):
            value = getattr(self, name)
            if value is not None and value < 0:
                raise ValueError(f"{name} cannot be negative")
        if (self.total_value_usd is not None and self.guaranteed_usd is not None
                and self.guaranteed_usd > self.total_value_usd):
            raise ValueError("guaranteed money cannot exceed reported total value")


@dataclass(frozen=True)
class ContractChange:
    player_id: str
    player_name: str
    team: str
    change_class: ContractChangeClass
    event_kind: ContractEventKind
    previous: ContractSnapshot | None
    current: ContractSnapshot
    evidence_status: EvidenceStatus
    reasons: tuple[str, ...]
    production_boost_hypothesis: bool
    projection_effect: str = "not_estimated"


def detect_contract_change(
    current: ContractSnapshot, previous: ContractSnapshot | None = None
) -> ContractChange | None:
    """Identify a material contract change without inferring player motivation."""
    if previous is not None and current.player_id != previous.player_id:
        raise ValueError("contract snapshots must refer to the same player_id")
    if previous is None:
        kind = (ContractEventKind.EXTENSION
                if "extension" in current.contract_type.lower()
                else ContractEventKind.NEW_TEAM_CONTRACT)
        return ContractChange(
            current.player_id, current.player_name, current.team,
            ContractChangeClass.FIRST_RECORDED_DEAL, kind, None, current,
            current.evidence.status,
            ("first observed contract record; prior history is not available",),
            current.evidence.status is EvidenceStatus.VERIFIED,
        )

    if current.signed_at < previous.signed_at:
        raise ValueError("current contract snapshot cannot predate previous snapshot")
    if current == previous:
        return None

    if current.team != previous.team:
        change_class = ContractChangeClass.NEW_TEAM
        kind = ContractEventKind.NEW_TEAM_CONTRACT
        reason = "team changed; evaluate scheme, role, and depth-chart fit separately"
    elif "extension" in current.contract_type.lower():
        change_class = ContractChangeClass.EXTENSION
        kind = ContractEventKind.EXTENSION
        reason = "extension reported; role security or motivation effect remains a hypothesis"
    elif (current.apy_usd is not None and previous.apy_usd is not None
          and current.apy_usd > previous.apy_usd):
        change_class = ContractChangeClass.COMPENSATION_INCREASE
        kind = ContractEventKind.RAISE
        reason = "reported average annual compensation increased"
    elif (current.guaranteed_usd is not None and previous.guaranteed_usd is not None
          and current.guaranteed_usd > previous.guaranteed_usd):
        change_class = ContractChangeClass.GUARANTEE_INCREASE
        kind = ContractEventKind.GUARANTEE_CHANGE
        reason = "reported guaranteed compensation increased"
    else:
        change_class = ContractChangeClass.TERMS_REVISED
        kind = ContractEventKind.RESTRUCTURE
        reason = "contract terms changed; do not infer a raise without comparable figures"

    verified = (current.evidence.status is EvidenceStatus.VERIFIED
                and previous.evidence.status is EvidenceStatus.VERIFIED)
    return ContractChange(
        current.player_id, current.player_name, current.team, change_class, kind,
        previous, current,
        EvidenceStatus.VERIFIED if verified else EvidenceStatus.INFERRED,
        (reason, "contract event alone does not establish a production increase"),
        verified,
    )


@dataclass(frozen=True)
class UsageWindow:
    label: str
    start_date: date
    end_date: date
    games: int
    snaps_per_game: float | None = None
    routes_per_game: float | None = None
    carries_per_game: float | None = None
    targets_per_game: float | None = None
    fantasy_points_per_game: float | None = None

    def __post_init__(self) -> None:
        if not self.label.strip() or self.end_date < self.start_date:
            raise ValueError("usage window requires a label and valid date range")
        if self.games < 0:
            raise ValueError("games cannot be negative")
        for name in ("snaps_per_game", "routes_per_game", "carries_per_game",
                     "targets_per_game", "fantasy_points_per_game"):
            value = getattr(self, name)
            if value is not None and value < 0:
                raise ValueError(f"{name} cannot be negative")


@dataclass(frozen=True)
class ContractProductionReview:
    player_id: str
    before_label: str
    after_label: str
    games_before: int
    games_after: int
    metric_deltas: dict[str, float]
    status: str
    interpretation: str = (
        "descriptive pre/post change only; contract causation and projection impact "
        "are not established"
    )


def compare_contract_usage(
    player_id: str,
    before: UsageWindow,
    after: UsageWindow,
    *,
    minimum_games: int = 3,
) -> ContractProductionReview:
    """Compare usage/production windows while preventing overlap and tiny samples."""
    if not player_id.strip():
        raise ValueError("player_id is required")
    if minimum_games < 1:
        raise ValueError("minimum_games must be positive")
    if after.start_date <= before.end_date:
        raise ValueError("before and after windows must be chronological and non-overlapping")
    metrics = ("snaps_per_game", "routes_per_game", "carries_per_game",
               "targets_per_game", "fantasy_points_per_game")
    deltas = {
        name: getattr(after, name) - getattr(before, name)
        for name in metrics
        if getattr(before, name) is not None and getattr(after, name) is not None
    }
    enough = before.games >= minimum_games and after.games >= minimum_games
    return ContractProductionReview(
        player_id, before.label, after.label, before.games, after.games, deltas,
        "descriptive_review_ready" if enough and deltas else "insufficient_data",
    )
