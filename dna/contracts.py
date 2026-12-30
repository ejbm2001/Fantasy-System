"""Contract, incentive, motivation and shutdown intelligence.

This module records sourced contract events and creates conservative review
flags. It does not claim that a contract causes production changes or assign
uncalibrated probabilities.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from .models import EvidenceRecord, EvidenceStatus


class ContractEventKind(StrEnum):
    EXTENSION = "extension"
    NEW_TEAM_CONTRACT = "new_team_contract"
    RAISE = "raise"
    RESTRUCTURE = "restructure"
    GUARANTEE_CHANGE = "guarantee_change"
    FRANCHISE_TAG = "franchise_tag"
    OPTION = "option"
    CONTRACT_YEAR = "contract_year"
    HOLDOUT = "holdout"
    NEGOTIATION = "negotiation"
    INCENTIVE_MILESTONE = "incentive_milestone"
    INCENTIVE_REACHED = "incentive_reached"
    INCENTIVE_MISSED = "incentive_missed"
    USAGE_RESTRICTION = "usage_restriction"
    SHUTDOWN = "shutdown"
    FIRST_RECORDED_DEAL = "first_recorded_deal"


@dataclass(frozen=True)
class ContractEvent:
    event_id: str
    player_name: str
    team: str
    kind: ContractEventKind
    occurred_at: datetime
    evidence: tuple[EvidenceRecord, ...]
    contract_details: str = ""
    financial_value_usd: int | None = None

    def __post_init__(self) -> None:
        if not all((self.event_id.strip(), self.player_name.strip(), self.team.strip())):
            raise ValueError("event_id, player_name, and team are required")
        if self.occurred_at.tzinfo is None or self.occurred_at.utcoffset() is None:
            raise ValueError("occurred_at must be timezone-aware")
        if not self.evidence:
            raise ValueError("contract events require source evidence")
        if self.financial_value_usd is not None and self.financial_value_usd < 0:
            raise ValueError("financial_value_usd cannot be negative")


@dataclass(frozen=True)
class ContractAssessment:
    event_id: str
    player_name: str
    team: str
    event_kind: ContractEventKind
    evidence_status: EvidenceStatus
    evidence_count: int
    latest_retrieval_at: datetime
    production_boost_hypothesis: bool
    contract_year_motivation_hypothesis: bool
    incentive_pursuit_signal: bool
    reduced_usage_or_shutdown_signal: bool
    review_required: bool
    reasons: tuple[str, ...]
    fantasy_impact_status: str = "not_estimated"
    probability_status: str = "not_calibrated"


def assess_contract_event(
    event: ContractEvent,
    *,
    now: datetime,
    max_age_hours: float = 72,
) -> ContractAssessment:
    """Convert a contract event into cautious, evidence-labelled review flags."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if max_age_hours < 0:
        raise ValueError("max_age_hours cannot be negative")
    now_utc = now.astimezone(UTC)
    latest = max(item.retrieved_at.astimezone(UTC) for item in event.evidence)
    evidence_ages = [
        (now_utc - item.retrieved_at.astimezone(UTC)).total_seconds()
        for item in event.evidence
    ]
    stale = any(age < 0 or age > max_age_hours * 3600 for age in evidence_ages)
    future_event = event.occurred_at.astimezone(UTC) > now_utc
    unknown = any(item.status is EvidenceStatus.UNKNOWN for item in event.evidence)
    verified = any(item.status is EvidenceStatus.VERIFIED for item in event.evidence)
    reasons: list[str] = []
    if stale:
        reasons.append("stale or future-dated contract evidence")
    if future_event:
        reasons.append("contract event timestamp is in the future")
    if unknown:
        reasons.append("unknown evidence present")
    if not verified:
        reasons.append("no verified contract fact; treat event as a hypothesis")
    if event.kind in {ContractEventKind.EXTENSION, ContractEventKind.NEW_TEAM_CONTRACT,
                      ContractEventKind.RAISE, ContractEventKind.GUARANTEE_CHANGE}:
        reasons.append("contract change may affect security or motivation; production effect is unproven")
    if event.kind is ContractEventKind.CONTRACT_YEAR:
        reasons.append("contract-year motivation is a hypothesis, not a production guarantee")
    if event.kind in {ContractEventKind.INCENTIVE_MILESTONE, ContractEventKind.INCENTIVE_REACHED}:
        reasons.append("verify threshold, remaining distance, and player/team incentives")
    if event.kind in {ContractEventKind.USAGE_RESTRICTION, ContractEventKind.SHUTDOWN}:
        reasons.append("verify team decision and distinguish injury/rest/roster reasons from financial motives")

    valid = verified and not stale and not unknown and not future_event
    return ContractAssessment(
        event_id=event.event_id,
        player_name=event.player_name,
        team=event.team,
        event_kind=event.kind,
        evidence_status=(EvidenceStatus.UNKNOWN if stale or unknown or future_event else
                         EvidenceStatus.VERIFIED if verified else EvidenceStatus.INFERRED),
        evidence_count=len(event.evidence),
        latest_retrieval_at=latest,
        production_boost_hypothesis=valid and event.kind in {
            ContractEventKind.EXTENSION, ContractEventKind.NEW_TEAM_CONTRACT,
            ContractEventKind.RAISE, ContractEventKind.GUARANTEE_CHANGE,
        },
        contract_year_motivation_hypothesis=valid and event.kind is ContractEventKind.CONTRACT_YEAR,
        incentive_pursuit_signal=valid and event.kind in {
            ContractEventKind.INCENTIVE_MILESTONE, ContractEventKind.INCENTIVE_REACHED,
        },
        reduced_usage_or_shutdown_signal=valid and event.kind in {
            ContractEventKind.USAGE_RESTRICTION, ContractEventKind.SHUTDOWN,
        },
        review_required=True,
        reasons=tuple(reasons),
    )
