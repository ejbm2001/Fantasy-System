"""Central D.N.A. decision orchestrator.

The orchestrator is the single fail-closed entry point for consequential matchup
analysis. It verifies exact league scope and freshness before invoking scenario
analysis. Supplemental intelligence is retained as provenance only; it cannot
silently alter projections or probabilities.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from collections.abc import Mapping, Sequence
from typing import Any

from app.services.league_truth_gate import (
    DecisionKind,
    DecisionRequest,
    LeagueTruthSnapshot,
    TruthGateStatus,
    evaluate_league_truth,
)
from app.services.scenario_engine import ScenarioDecisionInput, analyze_scenarios


ORCHESTRATOR_VERSION = "dna-central-orchestrator-v1"


@dataclass(frozen=True)
class IntelligenceSignal:
    """A supplemental signal with explicit provenance and no implicit numeric weight."""

    module: str
    status: str
    summary: str
    source: str
    source_record_id: str
    retrieved_at: datetime

    def __post_init__(self) -> None:
        if not all(value.strip() for value in (
            self.module, self.status, self.summary, self.source, self.source_record_id
        )):
            raise ValueError("intelligence signal identity and provenance are required")
        if self.retrieved_at.tzinfo is None or self.retrieved_at.utcoffset() is None:
            raise ValueError("intelligence signal timestamp must be timezone-aware")


def _aware_utc(value: datetime, field: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")
    return value.astimezone(UTC)


def orchestrate_matchup_decision(
    snapshot: LeagueTruthSnapshot,
    request: DecisionRequest,
    scenario: ScenarioDecisionInput | Mapping[str, Any],
    *,
    now: datetime | None = None,
    intelligence_signals: Sequence[IntelligenceSignal] = (),
    required_lineup_player_ids: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """Gate, validate, analyze, and explain one league-scoped start/sit decision.

    A passing league gate authorizes analysis for review only. It never authorizes
    roster writes. Player head-to-head scenario odds remain uncalibrated. Team win
    probability is withheld unless complete own/opponent roster coverage is attested
    by the provider-verified league snapshot and the supplied lineup coverage set.
    """
    checked_at = _aware_utc(now or datetime.now(UTC), "now")
    if request.kind is not DecisionKind.START_SIT:
        raise ValueError("orchestrate_matchup_decision only accepts start/sit requests")
    if request.scope.league_id != snapshot.scope.league_id:
        # The canonical gate reports the full mismatch; do not short-circuit it.
        pass

    request_time = _aware_utc(request.evaluated_at, "request evaluated_at")
    if request_time != checked_at:
        raise ValueError("request evaluated_at must match orchestrator now")

    gate = evaluate_league_truth(snapshot, request)
    if gate.status is not TruthGateStatus.ALLOW_FOR_REVIEW:
        return {
            "orchestrator_version": ORCHESTRATOR_VERSION,
            "status": "blocked",
            "decision_type": request.kind.value,
            "league_id": request.scope.league_id,
            "checked_at": checked_at.isoformat(),
            "truth_gate": {
                "status": gate.status.value,
                "reason_codes": list(gate.reason_codes),
                "snapshot_id": gate.snapshot_id,
            },
            "analysis": None,
            "intelligence_signals": [],
            "execution": "not_performed",
        }

    raw = scenario.model_dump(mode="python") if isinstance(scenario, ScenarioDecisionInput) else dict(scenario)
    candidate_ids = {
        str(raw.get("recommended_player_id", "")),
        str(raw.get("alternative_player_id", "")),
    }
    if "" in candidate_ids or len(candidate_ids) != 2:
        raise ValueError("scenario must identify two distinct canonical player IDs")
    if not candidate_ids.issubset(request.relevant_player_ids):
        raise ValueError("both scenario players must be included in the league-truth request")
    if raw.get("league_id") != request.scope.league_id:
        raise ValueError("scenario league_id does not match the requested league")
    scenario_truth_at = _aware_utc(raw["league_truth_retrieved_at"], "scenario league truth")
    snapshot_at = _aware_utc(snapshot.retrieved_at, "snapshot retrieved_at")
    if scenario_truth_at != snapshot_at:
        raise ValueError("scenario and league-truth snapshot timestamps must match")

    # The orchestrator, not caller-supplied booleans, is authoritative for these gates.
    raw["league_truth_verified"] = True
    raw["evidence_gate_passed"] = True
    validated = ScenarioDecisionInput.model_validate(raw)
    analysis = analyze_scenarios(validated, now=checked_at)

    # A pairwise comparison is not a team matchup probability. Require a complete
    # lineup-coverage assertion before exposing the separate team-level estimate.
    team_coverage_complete = bool(
        analysis.get("team_win_probability") is not None
        and snapshot.all_teams_complete
        and snapshot.opponent_roster_complete
        and required_lineup_player_ids
        and required_lineup_player_ids == snapshot.roster_player_ids
    )
    if not team_coverage_complete:
        analysis["team_win_probability"] = None
        analysis["team_tie_probability"] = None
        analysis["expected_team_point_differential"] = None
        analysis["team_probability_status"] = "withheld_incomplete_lineup_or_opponent_coverage"
    else:
        analysis["team_probability_status"] = "scenario_estimate_uncalibrated"

    signals = []
    for signal in intelligence_signals:
        signal_time = _aware_utc(signal.retrieved_at, "intelligence signal retrieved_at")
        if signal_time > checked_at:
            raise ValueError("future-dated intelligence signal cannot enter a decision")
        signals.append({
            "module": signal.module,
            "status": signal.status,
            "summary": signal.summary,
            "source": signal.source,
            "source_record_id": signal.source_record_id,
            "retrieved_at": signal_time.isoformat(),
            "effect_on_projection": "none",
            "effect_on_probability": "none",
        })

    analysis["intelligence_signals"] = signals
    analysis["decision_authority"] = "human_review_required"
    analysis["calibration_status"] = "uncalibrated_scenario_estimate"
    analysis["team_probability_status"] = analysis.get(
        "team_probability_status", "not_available"
    )
    return {
        "orchestrator_version": ORCHESTRATOR_VERSION,
        "status": "ready_for_review",
        "decision_type": request.kind.value,
        "league_id": request.scope.league_id,
        "team_id": request.scope.team_id,
        "checked_at": checked_at.isoformat(),
        "truth_gate": {
            "status": gate.status.value,
            "reason_codes": list(gate.reason_codes),
            "snapshot_id": gate.snapshot_id,
        },
        "analysis": analysis,
        "intelligence_signals": signals,
        "execution": "not_performed",
    }
