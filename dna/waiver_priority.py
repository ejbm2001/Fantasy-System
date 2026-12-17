"""League-isolated weekly waiver ranking with validated projection gates.
This module ranks a complete caller-supplied player pool for one league at a time.
It does not fetch provider data, invent player availability, or generate points.
"""
from __future__ import annotations
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Literal

Availability = Literal["available", "taken", "unknown"]
ProjectionStatus = Literal["validated", "unvalidated"]

def _parse_time(value: str, field: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone.")
    return parsed

@dataclass(frozen=True)
class WeeklyProjection:
    projection_id: str
    player_id: str
    league_id: str
    scoring_config_id: str
    projected_points: float
    lower_bound: float
    upper_bound: float
    model_version: str
    issued_at: str
    evidence_snapshot_id: str
    confidence: float
    status: ProjectionStatus

    def validate(self, *, league_id: str, scoring_config_id: str, player_id: str, as_of: str) -> None:
        required = (self.projection_id, self.player_id, self.league_id, self.scoring_config_id, self.model_version, self.evidence_snapshot_id)
        if any(not value.strip() for value in required):
            raise ValueError("Projection identity, model and evidence snapshot are required.")
        if self.player_id != player_id or self.league_id != league_id:
            raise ValueError("Projection player or league identity mismatch.")
        if self.scoring_config_id != scoring_config_id:
            raise ValueError("Projection scoring configuration does not match the league.")
        if self.status not in ("validated", "unvalidated"):
            raise ValueError("Unsupported projection status.")
        if self.lower_bound > self.projected_points or self.projected_points > self.upper_bound:
            raise ValueError("Projection range must contain the point estimate.")
        if not 0 <= self.confidence <= 1:
            raise ValueError("Projection confidence must be between 0 and 1.")
        if _parse_time(self.issued_at, "issued_at") > _parse_time(as_of, "as_of"):
            raise ValueError("Projection cannot be issued after the report cutoff.")

@dataclass(frozen=True)
class WaiverCandidate:
    player_id: str
    player_name: str
    eligible_positions: tuple[str, ...]
    availability: Availability
    priority_score: float
    rationale: str
    role_summary: str
    risk_summary: str
    horizon: Literal["short_term", "longer_term", "both"]
    projection: WeeklyProjection | None = None

    def validate(self) -> None:
        if not self.player_id.strip() or not self.player_name.strip():
            raise ValueError("Candidate player identity is required.")
        if not self.eligible_positions or any(not p.strip() for p in self.eligible_positions):
            raise ValueError("At least one eligible position is required.")
        if self.availability not in ("available", "taken", "unknown"):
            raise ValueError("Unsupported player availability.")
        if self.horizon not in ("short_term", "longer_term", "both"):
            raise ValueError("Unsupported recommendation horizon.")
        if not self.rationale.strip() or not self.role_summary.strip() or not self.risk_summary.strip():
            raise ValueError("Rationale, role and risk explanations are required.")

@dataclass(frozen=True)
class LeagueWaiverSnapshot:
    league_id: str
    scoring_config_id: str
    as_of: str
    upcoming_week: str
    configured_positions: tuple[str, ...]
    available_pool_complete: bool
    candidates: tuple[WaiverCandidate, ...]

    def validate(self) -> None:
        if not self.league_id.strip() or not self.scoring_config_id.strip() or not self.upcoming_week.strip():
            raise ValueError("League, scoring configuration and upcoming week are required.")
        _parse_time(self.as_of, "as_of")
        if not self.configured_positions or any(not p.strip() for p in self.configured_positions):
            raise ValueError("Configured league positions are required.")
        seen = set()
        for candidate in self.candidates:
            candidate.validate()
            if candidate.player_id in seen:
                raise ValueError("Duplicate player in one league's available-player snapshot.")
            seen.add(candidate.player_id)

def build_weekly_waiver_priority_report(snapshot: LeagueWaiverSnapshot, *, top_n: int = 5) -> dict:
    """Rank only confirmed available players from one complete league pool."""
    snapshot.validate()
    if top_n < 1:
        raise ValueError("top_n must be positive.")
    positions = {}
    if not snapshot.available_pool_complete:
        global_gap = ["available_player_pool_incomplete"]
    else:
        global_gap = []
    for position in snapshot.configured_positions:
        eligible = [p for p in snapshot.candidates if position in p.eligible_positions and p.availability == "available"]
        eligible.sort(key=lambda p: (-p.priority_score, p.player_name.casefold()))
        ranked = []
        for rank, player in enumerate(eligible[:top_n], start=1):
            projection = None
            projection_gap = None
            if player.projection is not None:
                player.projection.validate(league_id=snapshot.league_id, scoring_config_id=snapshot.scoring_config_id, player_id=player.player_id, as_of=snapshot.as_of)
                if player.projection.status == "validated":
                    projection = asdict(player.projection)
                else:
                    projection_gap = "projection_not_validated"
            else:
                projection_gap = "validated_projection_unavailable"
            ranked.append({
                "rank": rank, "player_id": player.player_id, "player_name": player.player_name,
                "availability": "available", "priority_score": player.priority_score,
                "projected_points": projection["projected_points"] if projection else None,
                "projection_range": {"low": projection["lower_bound"], "high": projection["upper_bound"]} if projection else None,
                "projection_model_version": projection["model_version"] if projection else None,
                "projection_issued_at": projection["issued_at"] if projection else None,
                "projection_confidence": projection["confidence"] if projection else None,
                "projection_evidence_snapshot_id": projection["evidence_snapshot_id"] if projection else None,
                "projection_gap": projection_gap, "rationale": player.rationale,
                "role_summary": player.role_summary, "risk_summary": player.risk_summary, "horizon": player.horizon,
            })
        gaps = list(global_gap)
        if len(ranked) < top_n:
            gaps.append("fewer_than_requested_number_of_available_players")
        if any(item["projection_gap"] for item in ranked):
            gaps.append("one_or_more_validated_projections_unavailable")
        positions[position] = {
            "ranked_adds": ranked, "requested_count": top_n, "returned_count": len(ranked),
            "position_status": "ready_for_human_review" if not gaps else "incomplete_evidence", "gaps": gaps,
        }
    complete = bool(positions) and all(value["position_status"] == "ready_for_human_review" for value in positions.values())
    return {
        "league_id": snapshot.league_id, "scoring_config_id": snapshot.scoring_config_id,
        "as_of": snapshot.as_of, "upcoming_week": snapshot.upcoming_week,
        "configured_positions": list(snapshot.configured_positions),
        "available_pool_complete": snapshot.available_pool_complete, "positions": positions,
        "report_status": "ready_for_human_review" if complete else "incomplete_evidence",
        "guardrails": [
            "Each report is scoped to exactly one league and its scoring configuration.",
            "Only players marked available in this league's snapshot are ranked.",
            "A complete player pool is required to claim the top five are truly the league's top priorities.",
            "Projected points are shown only for validated projections matching player, league, scoring configuration, model version and report cutoff.",
            "Unvalidated or missing projections are displayed as unavailable, never replaced with external consensus or platform projections.",
            "Priority score ranks supplied evidence; it is not itself a fantasy-point projection or win-probability estimate.",
            "This module does not fetch live league/provider data, player news, weather or projections.",
        ],
        "limitations": [
            "The caller must obtain a complete, fresh available-player pool and verified league configuration from the connected provider.",
            "The caller must supply validated D.N.A. projections; this report builder does not create projections.",
            "Ready status is evidence completeness for human review, not a guarantee of player outcomes.",
        ],
    }
