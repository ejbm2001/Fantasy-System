"""Central D.N.A. decision orchestrator.

The orchestrator is the single fail-closed entry point for consequential matchup
analysis. It verifies exact league scope and freshness before invoking scenario
analysis. Supplemental intelligence is retained as provenance only; it cannot
silently alter projections or probabilities.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    LeagueProfileRow,
    LeagueRosterPlayerRow,
    YahooTeamRosterPlayerRow,
    YahooTeamRosterSnapshotRow,
)
from app.services.matchup_scenarios import MatchupScenarioInput, analyze_matchup_scenarios
from app.services.probability_forecasts import record_probability_forecast
from app.services.league_truth_gate import (
    DecisionKind,
    DecisionRequest,
    LeagueTruthSnapshot,
    TruthGateStatus,
    evaluate_league_truth,
)
from app.services.scenario_engine import ScenarioDecisionInput, analyze_scenarios
from app.services.waiver_availability import WaiverPoolSnapshot
from app.services.waiver_ranking import WaiverRankingCandidate, rank_waiver_candidates
from app.services.open_pool_lineup_optimizer import (
    OpenPoolLineupRequest,
    optimize_open_pool_lineup,
)
from app.services.joint_scenario_generator import (
    JointScenarioGenerationRequest,
    generate_joint_matchup_scenarios,
)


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


def _database_utc(value: datetime, field: str) -> datetime:
    """SQLite may drop timezone metadata from UTC-normalized database timestamps."""
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def orchestrate_matchup_decision(
    snapshot: LeagueTruthSnapshot,
    request: DecisionRequest,
    scenario: ScenarioDecisionInput | Mapping[str, Any],
    *,
    authenticated_owner_id: str,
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
    if not authenticated_owner_id.strip() or authenticated_owner_id != request.scope.owner_id:
        raise PermissionError("decision scope does not match the authenticated owner")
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




def orchestrate_waiver_ranking(
    session: Session,
    candidates: Sequence[WaiverRankingCandidate | Mapping[str, Any]],
    *,
    pool: WaiverPoolSnapshot,
    authenticated_owner_id: str,
    top_n: int = 5,
    positions: Sequence[str] = ("QB", "RB", "WR", "TE", "K", "DEF"),
    now: datetime | None = None,
) -> dict[str, Any]:
    """Run evidence-gated waiver ranking inside the authenticated D.N.A. boundary.

    The authenticated tenant is supplied by the API dependency, never by a request
    field. Every candidate and the provider pool must belong to that tenant before
    the ranking service is allowed to inspect or score the candidate set.
    """
    if not authenticated_owner_id or not authenticated_owner_id.strip():
        raise PermissionError("authenticated owner identity is required")
    parsed = [
        item if isinstance(item, WaiverRankingCandidate)
        else WaiverRankingCandidate.model_validate(item)
        for item in candidates
    ]
    if not parsed:
        raise ValueError("candidate list cannot be empty")
    if any(item.decision.owner_id != authenticated_owner_id for item in parsed):
        raise PermissionError("waiver candidate scope does not match the authenticated owner")
    if pool.owner_id != authenticated_owner_id:
        raise PermissionError("waiver pool does not match the authenticated owner")
    result = rank_waiver_candidates(
        session,
        parsed,
        pool=pool,
        top_n=top_n,
        positions=positions,
        now=now,
    )
    result["orchestrator_version"] = ORCHESTRATOR_VERSION
    result["decision_authority"] = "human_review_required"
    result["execution"] = "not_performed"
    return result



def orchestrate_matchup_win_forecast(
    session: Session,
    snapshot: LeagueTruthSnapshot,
    request: DecisionRequest,
    matchup: MatchupScenarioInput | Mapping[str, Any],
    *,
    authenticated_owner_id: str,
    opponent_team_id: str,
    week: int,
    season_type: str,
    forecast_key: str,
    event_definition_version: str,
    event_description: str,
    scenario_provenance: Mapping[str, Mapping[str, Any]],
    now: datetime | None = None,
) -> dict[str, Any]:
    """Validate both provider rosters, score complete joint scenarios, and lock a forecast.

    Owner/team/league scope, roster membership, lineup eligibility, scoring hash,
    lock time and event cutoff are resolved from persisted/provider-verified data.
    The supplied joint outcomes must carry source/model provenance. The result is
    explicitly uncalibrated and is persisted before kickoff as an immutable event
    forecast. This function never writes to a fantasy roster.
    """
    checked_at = _aware_utc(now or datetime.now(UTC), "now")
    if not authenticated_owner_id.strip() or authenticated_owner_id != request.scope.owner_id:
        raise PermissionError("matchup scope does not match the authenticated owner")
    if request.kind is not DecisionKind.MATCHUP:
        raise ValueError("matchup win forecasts require a MATCHUP truth-gate request")
    if _aware_utc(request.evaluated_at, "request evaluated_at") != checked_at:
        raise ValueError("request evaluated_at must match orchestrator now")
    if not 1 <= week <= 22 or season_type.strip().upper() not in {"REG", "POST"}:
        raise ValueError("week or season_type is outside the supported range")
    if not all(value.strip() for value in (
        opponent_team_id, forecast_key, event_definition_version, event_description
    )):
        raise ValueError("opponent, forecast key and event definition are required")
    if (
        not snapshot.opponent_team_id
        or opponent_team_id != snapshot.opponent_team_id
        or opponent_team_id == request.scope.team_id
    ):
        raise ValueError("opponent team does not match the provider-verified matchup snapshot")

    gate = evaluate_league_truth(snapshot, request)
    if gate.status is not TruthGateStatus.ALLOW_FOR_REVIEW:
        return {
            "orchestrator_version": ORCHESTRATOR_VERSION,
            "status": "blocked",
            "decision_type": "matchup_win",
            "league_id": request.scope.league_id,
            "checked_at": checked_at.isoformat(),
            "truth_gate": {
                "status": gate.status.value,
                "reason_codes": list(gate.reason_codes),
                "snapshot_id": gate.snapshot_id,
            },
            "forecast": None,
            "execution": "not_performed",
        }

    raw = matchup.model_dump(mode="python") if isinstance(matchup, MatchupScenarioInput) else dict(matchup)
    profile = session.scalar(
        select(LeagueProfileRow).where(
            LeagueProfileRow.owner_id == request.scope.owner_id,
            LeagueProfileRow.provider == request.scope.provider.strip().lower(),
            LeagueProfileRow.provider_league_id == request.scope.league_id,
            LeagueProfileRow.provider_team_id == request.scope.team_id,
            LeagueProfileRow.season == request.scope.season,
        )
    )
    if profile is None or profile.verification_state != "verified":
        raise ValueError("provider-verified league profile for this exact team is required")
    profile_dna = profile.configuration.get("_dna", {}) if isinstance(profile.configuration, dict) else {}
    yahoo_league_key = str(profile_dna.get("league_key", "")).strip()
    if (
        profile_dna.get("verification_source") != "authenticated_yahoo_oauth_import"
        or profile_dna.get("provider_user_id") != profile.provider_user_id
        or profile_dna.get("team_key") != f"{yahoo_league_key}.t.{request.scope.team_id}"
        or not yahoo_league_key
    ):
        raise PermissionError("league profile lacks exact authenticated Yahoo OAuth provenance")
    profile_retrieved_at = profile.retrieved_at
    if profile_retrieved_at.tzinfo is None or profile_retrieved_at.utcoffset() is None:
        profile_retrieved_at = profile_retrieved_at.replace(tzinfo=UTC)
    else:
        profile_retrieved_at = profile_retrieved_at.astimezone(UTC)
    profile_age = checked_at - profile_retrieved_at
    if profile_age < timedelta(0) or profile_age > timedelta(hours=24):
        raise ValueError("persisted league profile is stale or future-dated")
    if profile.configuration_hash.lower() != str(raw.get("league_configuration_hash", "")).lower():
        raise ValueError("matchup scoring configuration hash does not match the persisted league profile")

    # Reconcile the supplied truth snapshot against append-only authenticated Yahoo
    # team snapshots. Caller-provided opponent IDs/eligibility alone are never trusted.
    team_snapshot_rows = session.scalars(
        select(YahooTeamRosterSnapshotRow).where(
            YahooTeamRosterSnapshotRow.owner_id == authenticated_owner_id,
            YahooTeamRosterSnapshotRow.provider == "yahoo",
            YahooTeamRosterSnapshotRow.provider_user_id == profile.provider_user_id,
            YahooTeamRosterSnapshotRow.provider_league_id == request.scope.league_id,
            YahooTeamRosterSnapshotRow.season == request.scope.season,
            YahooTeamRosterSnapshotRow.week == week,
            YahooTeamRosterSnapshotRow.provider_team_id.in_([request.scope.team_id, opponent_team_id]),
        )
    ).all()
    latest_snapshots = {}
    for row in team_snapshot_rows:
        row_time = _database_utc(row.retrieved_at, "Yahoo team roster snapshot")
        prior = latest_snapshots.get(row.provider_team_id)
        if prior is None or row_time > _database_utc(prior.retrieved_at, "prior Yahoo team roster snapshot"):
            latest_snapshots[row.provider_team_id] = row
    if set(latest_snapshots) != {request.scope.team_id, opponent_team_id}:
        raise ValueError("authenticated Yahoo snapshots for both matchup teams are required")
    for team_id, row in latest_snapshots.items():
        row_time = _database_utc(row.retrieved_at, f"Yahoo roster snapshot {team_id}")
        age = checked_at - row_time
        if (
            row.completeness_state != "authenticated_verified"
            or row.provider_user_id != profile.provider_user_id
            or row.source_provider != "yahoo"
            or not row.source_record_id.startswith("yahoo:authenticated:")
            or row.provider_team_key != f"{yahoo_league_key}.t.{team_id}"
            or row.player_count < 1
            or age < timedelta(0)
            or age > timedelta(minutes=15)
        ):
            raise ValueError(f"authenticated Yahoo roster snapshot for team {team_id} is unverified or stale")
        if row_time != _aware_utc(snapshot.retrieved_at, "league truth snapshot retrieved_at"):
            raise ValueError("league truth and persisted Yahoo team snapshots must share one retrieval timestamp")

    team_snapshot_ids = [row.id for row in latest_snapshots.values()]
    team_player_rows = session.scalars(
        select(YahooTeamRosterPlayerRow).where(
            YahooTeamRosterPlayerRow.snapshot_id.in_(team_snapshot_ids)
        )
    ).all()
    team_players_by_snapshot = {}
    for row in team_player_rows:
        team_players_by_snapshot.setdefault(row.snapshot_id, {})[row.canonical_player_id] = row
    for team_id, team_snapshot in latest_snapshots.items():
        members = team_players_by_snapshot.get(team_snapshot.id, {})
        if len(members) != team_snapshot.player_count:
            raise ValueError(f"authenticated Yahoo roster player coverage is incomplete for team {team_id}")
        if any(
            member.eligibility_state != "verified" or not member.eligible_positions
            for member in members.values()
        ):
            raise ValueError(f"authenticated Yahoo roster eligibility is incomplete for team {team_id}")
    own_members = team_players_by_snapshot[latest_snapshots[request.scope.team_id].id]
    opponent_members = team_players_by_snapshot[latest_snapshots[opponent_team_id].id]
    if set(own_members) != set(snapshot.roster_player_ids):
        raise ValueError("League Truth own-roster IDs do not match authenticated Yahoo roster snapshot")
    if set(opponent_members) != set(snapshot.opponent_roster_player_ids):
        raise ValueError("League Truth opponent-roster IDs do not match authenticated Yahoo roster snapshot")
    persisted_opponent_eligibility = {
        player_id: tuple(sorted({str(value).strip().upper() for value in row.eligible_positions}))
        for player_id, row in opponent_members.items()
    }
    supplied_opponent_eligibility = {
        player_id: tuple(sorted({str(value).strip().upper() for value in values}))
        for player_id, values in snapshot.opponent_eligible_positions.items()
    }
    if persisted_opponent_eligibility != supplied_opponent_eligibility:
        raise ValueError("League Truth opponent eligibility does not match authenticated Yahoo roster snapshot")
    declared_scoring = profile.configuration.get("scoring_format")
    if declared_scoring is None:
        scoring_config = profile.configuration.get("scoring")
        if isinstance(scoring_config, str):
            declared_scoring = scoring_config
        elif isinstance(scoring_config, dict):
            declared_scoring = scoring_config.get("format") or scoring_config.get("name")
    if not declared_scoring or str(raw.get("scoring_format", "")).strip().lower() != str(declared_scoring).strip().lower():
        raise ValueError("matchup scoring format does not match the persisted league configuration")
    if raw.get("league_id") != request.scope.league_id:
        raise ValueError("matchup league ID does not match the requested league")
    if raw.get("issued_at") is None:
        raise ValueError("matchup forecast issue timestamp is required")
    if _aware_utc(raw["issued_at"], "matchup issued_at") != checked_at:
        raise ValueError("matchup forecast must be issued at the orchestrator timestamp")
    if (
        snapshot.lineup_lock_at is None
        or _aware_utc(raw["lock_at"], "matchup lock_at") != _aware_utc(snapshot.lineup_lock_at, "provider lineup lock")
    ):
        raise ValueError("matchup lineup lock must match the provider-verified schedule")
    if (
        snapshot.matchup_event_cutoff_at is None
        or _aware_utc(raw["event_cutoff_at"], "matchup event cutoff")
        != _aware_utc(snapshot.matchup_event_cutoff_at, "provider matchup event cutoff")
    ):
        raise ValueError("matchup event cutoff must match the provider-verified schedule")

    configured_slots = profile.configuration.get("roster") if isinstance(profile.configuration, dict) else None
    if not isinstance(configured_slots, dict):
        raise ValueError("persisted league profile lacks a verified roster-slot configuration")
    if any(isinstance(count, bool) or not isinstance(count, int) or count < 0 for count in configured_slots.values()):
        raise ValueError("persisted league roster slot counts are invalid")
    normalized_configured_slots = {
        str(slot).strip().upper(): count
        for slot, count in configured_slots.items()
        if count > 0
    }
    supplied_slots = {
        str(slot).strip().upper(): count
        for slot, count in raw.get("slot_counts", {}).items()
    }
    if not normalized_configured_slots or supplied_slots != normalized_configured_slots:
        raise ValueError("matchup lineup slots do not match the persisted league configuration")

    user_lineup = raw.get("user_lineup", {})
    opponent_lineup = raw.get("opponent_lineup", {})
    user_assignments = [
        (str(slot).strip().upper(), assignment)
        for slot, assignments in user_lineup.items()
        for assignment in assignments
    ]
    opponent_assignments = [
        (str(slot).strip().upper(), assignment)
        for slot, assignments in opponent_lineup.items()
        for assignment in assignments
    ]
    user_ids = {str(item.get("player_id", "")).strip() for _, item in user_assignments}
    opponent_ids = {str(item.get("player_id", "")).strip() for _, item in opponent_assignments}
    lineup_ids = user_ids | opponent_ids
    if (
        not user_ids or not opponent_ids or "" in lineup_ids
        or user_ids.intersection(opponent_ids)
        or lineup_ids != set(request.relevant_player_ids)
    ):
        raise ValueError("both complete lineups must match the exact decision player scope")
    if not user_ids.issubset(snapshot.roster_player_ids):
        raise ValueError("user lineup contains a player outside the provider-verified roster")
    if not opponent_ids.issubset(snapshot.opponent_roster_player_ids):
        raise ValueError("opponent lineup contains a player outside the provider-verified opponent roster")

    roster_rows = session.scalars(
        select(LeagueRosterPlayerRow).where(
            LeagueRosterPlayerRow.owner_id == request.scope.owner_id,
            LeagueRosterPlayerRow.provider == request.scope.provider.strip().lower(),
            LeagueRosterPlayerRow.provider_league_id == request.scope.league_id,
            LeagueRosterPlayerRow.season == request.scope.season,
            LeagueRosterPlayerRow.canonical_player_id.in_(user_ids),
        )
    ).all()
    roster_by_id = {row.canonical_player_id: row for row in roster_rows}
    if set(roster_by_id) != user_ids:
        raise ValueError("persisted verified roster eligibility is incomplete for the user lineup")

    for slot, assignment in user_assignments:
        player_id = str(assignment["player_id"]).strip()
        row = roster_by_id[player_id]
        retrieved_at = row.retrieved_at
        if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
            retrieved_at = retrieved_at.replace(tzinfo=UTC)
        else:
            retrieved_at = retrieved_at.astimezone(UTC)
        team_roster_member = own_members[player_id]
        if (
            set(row.eligible_positions) != set(team_roster_member.eligible_positions)
            or row.position.upper() != team_roster_member.position.upper()
        ):
            raise ValueError(f"user roster eligibility stores conflict for {player_id}")
        if (
            row.verification_state != "verified"
            or row.provider_user_id != profile.provider_user_id
            or row.source_provider.strip().lower() != request.scope.provider.strip().lower()
            or not row.source_record_id.strip()
            or checked_at - retrieved_at > timedelta(minutes=15)
            or checked_at < retrieved_at
        ):
            raise ValueError(f"user lineup eligibility for {player_id} is unverified or stale")
        actual_slots = sorted({str(value).strip().upper() for value in row.eligible_positions if str(value).strip()})
        if slot not in actual_slots:
            raise ValueError(f"user player {player_id} is not provider-eligible for slot {slot}")
        assignment["eligible_slots"] = actual_slots
        assignment["eligibility_verified"] = True

    for slot, assignment in opponent_assignments:
        player_id = str(assignment["player_id"]).strip()
        actual_slots = sorted({
            str(value).strip().upper()
            for value in snapshot.opponent_eligible_positions.get(player_id, ())
            if str(value).strip()
        })
        if slot not in actual_slots:
            raise ValueError(f"opponent player {player_id} is not provider-eligible for slot {slot}")
        assignment["eligible_slots"] = actual_slots
        assignment["eligibility_verified"] = True

    # The persisted League Truth gate, not caller booleans, authorizes this evaluation.
    raw["league_truth_verified"] = True
    validated = MatchupScenarioInput.model_validate(raw)
    scenario_labels = {item.label for item in validated.scenarios}
    if set(scenario_provenance) != scenario_labels:
        raise ValueError("every joint scenario must have exactly one provenance record")
    provenance_rows = []
    scenario_model_versions = set()
    for label in sorted(scenario_labels):
        evidence = scenario_provenance[label]
        source = str(evidence.get("source", "")).strip()
        record_id = str(evidence.get("source_record_id", "")).strip()
        model_version = str(evidence.get("model_version", "")).strip()
        raw_retrieved_at = evidence.get("retrieved_at")
        if isinstance(raw_retrieved_at, str):
            try:
                raw_retrieved_at = datetime.fromisoformat(raw_retrieved_at.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ValueError(f"scenario {label} retrieved_at must be a timezone-aware timestamp") from exc
        if not isinstance(raw_retrieved_at, datetime):
            raise ValueError(f"scenario {label} retrieved_at is required")
        retrieved_at = _aware_utc(raw_retrieved_at, f"scenario provenance {label} retrieved_at")
        confidence = evidence.get("confidence")
        if not source or not record_id or not model_version:
            raise ValueError(f"scenario {label} is missing source or model provenance")
        scenario_model_versions.add(model_version)
        if retrieved_at > checked_at or checked_at - retrieved_at > timedelta(hours=6):
            raise ValueError(f"scenario {label} provenance is stale or future-dated")
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            raise ValueError(f"scenario {label} confidence must be between 0 and 1")
        provenance_rows.append({
            "scenario_label": label,
            "source": source,
            "source_record_id": record_id,
            "model_version": model_version,
            "retrieved_at": retrieved_at.isoformat(),
            "confidence": float(confidence),
        })

    if len(scenario_model_versions) != 1:
        raise ValueError("all joint scenarios must come from the same distribution model version")
    analysis = analyze_matchup_scenarios(validated, now=checked_at)
    subject_identity = (
        f"{request.scope.league_id}:{request.scope.team_id}:{opponent_team_id}:"
        f"{request.scope.season}:w{week}"
    )
    subject_id = "matchup:" + hashlib.sha256(subject_identity.encode("utf-8")).hexdigest()
    forecast = record_probability_forecast(
        session,
        owner_id=request.scope.owner_id,
        forecast_key=forecast_key,
        event_type="matchup_win",
        event_definition_version=event_definition_version,
        event_description=event_description,
        subject_type="league_matchup",
        subject_id=subject_id,
        probability=analysis["user_win_probability"],
        model_version=analysis["model_version"],
        evidence_snapshot={
            "truth_snapshot_id": gate.snapshot_id,
            "scope": {
                "owner_id": request.scope.owner_id,
                "provider": request.scope.provider,
                "league_id": request.scope.league_id,
                "season": request.scope.season,
                "team_id": request.scope.team_id,
                "opponent_team_id": opponent_team_id,
                "week": week,
                "season_type": season_type.strip().upper(),
            },
            "matchup_input": validated.model_dump(mode="json"),
            "scenario_provenance": provenance_rows,
            "analysis": analysis,
        },
        issued_at=checked_at,
        lock_at=validated.lock_at,
        event_cutoff_at=validated.event_cutoff_at,
        league_id=request.scope.league_id,
        season=request.scope.season,
        week=week,
        season_type=season_type.strip().upper(),
    )
    return {
        "orchestrator_version": ORCHESTRATOR_VERSION,
        "status": "ready_for_review",
        "decision_type": "matchup_win",
        "league_id": request.scope.league_id,
        "team_id": request.scope.team_id,
        "opponent_team_id": opponent_team_id,
        "checked_at": checked_at.isoformat(),
        "truth_gate": {
            "status": gate.status.value,
            "reason_codes": list(gate.reason_codes),
            "snapshot_id": gate.snapshot_id,
        },
        "analysis": {
            **analysis,
            "calibration_status": "uncalibrated",
            "decision_authority": "human_review_required",
        },
        "forecast": {
            "id": forecast.id,
            "digest": forecast.forecast_digest,
            "status": "persisted_immutable_pregame_forecast",
        },
        "execution": "not_performed",
    }


def orchestrate_generated_matchup_win_forecast(
    session: Session,
    snapshot: LeagueTruthSnapshot,
    request: DecisionRequest,
    generation_request: JointScenarioGenerationRequest | Mapping[str, Any],
    *,
    authenticated_owner_id: str,
    opponent_team_id: str,
    week: int,
    season_type: str,
    forecast_key: str,
    event_definition_version: str,
    event_description: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Generate complete joint lineups, then apply League Truth and forecast-ledger gates."""
    generated = generate_joint_matchup_scenarios(generation_request, now=now)
    result = orchestrate_matchup_win_forecast(
        session,
        snapshot,
        request,
        generated["matchup"],
        authenticated_owner_id=authenticated_owner_id,
        opponent_team_id=opponent_team_id,
        week=week,
        season_type=season_type,
        forecast_key=forecast_key,
        event_definition_version=event_definition_version,
        event_description=event_description,
        scenario_provenance=generated["scenario_provenance"],
        now=now,
    )
    result["scenario_generation"] = generated["generation"]
    return result



def orchestrate_open_pool_lineup(
    request: OpenPoolLineupRequest | Mapping[str, Any],
    *,
    authenticated_owner_id: str,
) -> dict[str, Any]:
    """Run open-pool-first lineup analysis inside the authenticated D.N.A. boundary.

    The provider adapter supplies the complete roster, complete free-agent pool,
    verified league slots, and fresh player evidence. The authenticated owner is
    supplied separately by the API dependency and must match the request scope.
    """
    if not authenticated_owner_id or not authenticated_owner_id.strip():
        raise PermissionError("authenticated owner identity is required")
    parsed = (
        request
        if isinstance(request, OpenPoolLineupRequest)
        else OpenPoolLineupRequest(**dict(request))
    )
    if parsed.owner_id != authenticated_owner_id:
        raise PermissionError("lineup request scope does not match the authenticated owner")
    result = optimize_open_pool_lineup(parsed)
    result["orchestrator_version"] = ORCHESTRATOR_VERSION
    result["decision_authority"] = "human_review_required"
    result["execution"] = "not_performed"
    return result
