"""Conservative NFL team motivation and potential shutdown watch.

This module never equates playoff qualification or elimination with a decision
to rest players. It surfaces explicit standings markers for further review.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .models import EvidenceStatus
from .team_standings_feed import NFLTeamStanding


@dataclass(frozen=True)
class TeamMotivationAssessment:
    team: str
    wins: int
    losses: int
    ties: int
    win_pct: float | None
    playoff_seed: int | None
    clinched_playoffs: bool | None
    eliminated: bool | None
    status: str
    rest_or_role_change_watch: str
    reason: str
    evidence_status: EvidenceStatus = EvidenceStatus.INFERRED


def assess_team_motivation(
    standings: Iterable[NFLTeamStanding],
) -> tuple[TeamMotivationAssessment, ...]:
    """Create explicit-marker watch signals; never infer locked seeds or resting."""
    output: list[TeamMotivationAssessment] = []
    for item in standings:
        if item.clinched is True and item.eliminated is True:
            status = "conflicting_standings_markers"
            watch = "hold"
            reason = "source simultaneously marks team clinched and eliminated; manual review required"
        elif item.eliminated is True:
            status = "eliminated"
            watch = "monitor_for_role_changes"
            reason = (
                "team is explicitly marked eliminated; this does not prove starters "
                "will be rested or usage will decline"
            )
        elif item.clinched is True:
            status = "playoffs_clinched"
            watch = "monitor_seed_and_rest_news"
            reason = (
                "team is explicitly marked as playoff-clinched; seed is not assumed locked "
                "and no player rest decision is inferred"
            )
        else:
            status = "not_confirmed"
            watch = "no_explicit_shutdown_signal"
            reason = "no explicit clinch/elimination marker was supplied by the standings source"
        output.append(TeamMotivationAssessment(
            team=item.team, wins=item.wins, losses=item.losses, ties=item.ties,
            win_pct=item.win_pct, playoff_seed=item.playoff_seed,
            clinched_playoffs=item.clinched, eliminated=item.eliminated,
            status=status, rest_or_role_change_watch=watch, reason=reason,
        ))
    return tuple(sorted(output, key=lambda item: item.team))
