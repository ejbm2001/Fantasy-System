"""Fail-closed validation for fantasy league matchup coverage."""

from collections.abc import Iterable, Mapping
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

@dataclass(frozen=True)
class MatchupCoverage:
    expected_team_ids: tuple[str, ...]
    observed_team_ids: tuple[str, ...]
    missing_team_ids: tuple[str, ...]
    duplicate_team_ids: tuple[str, ...]
    malformed_matchup_indexes: tuple[int, ...]

    @property
    def complete(self) -> bool:
        return not (self.missing_team_ids or self.duplicate_team_ids or self.malformed_matchup_indexes)

def validate_matchup_coverage(
    expected_team_ids: Iterable[str],
    matchups: Iterable[Mapping[str, Any]],
) -> MatchupCoverage:
    """Require every expected team to appear exactly once in valid H2H pairs.

    A missing matchup is unknown, never a bye. Only explicit home/away team IDs
    count as coverage. The function deliberately does not infer pairings.
    """
    expected = tuple(dict.fromkeys(str(team_id) for team_id in expected_team_ids))
    seen: list[str] = []
    malformed: list[int] = []

    for index, matchup in enumerate(matchups):
        if not isinstance(matchup, Mapping):
            malformed.append(index)
            continue
        home, away = matchup.get("home"), matchup.get("away")
        if not isinstance(home, Mapping) or not isinstance(away, Mapping):
            malformed.append(index)
            continue
        home_id, away_id = home.get("teamId"), away.get("teamId")
        if home_id is None or away_id is None or str(home_id) == str(away_id):
            malformed.append(index)
            continue
        seen.extend((str(home_id), str(away_id)))

    counts: dict[str, int] = {}
    for team_id in seen:
        counts[team_id] = counts.get(team_id, 0) + 1

    missing = tuple(team_id for team_id in expected if counts.get(team_id, 0) == 0)
    duplicates = tuple(sorted(team_id for team_id, count in counts.items() if count > 1))
    unexpected = tuple(sorted(team_id for team_id in counts if team_id not in expected))
    # Unexpected provider team IDs are represented as malformed coverage.
    if unexpected:
        malformed.append(-1)

    return MatchupCoverage(
        expected_team_ids=expected,
        observed_team_ids=tuple(seen),
        missing_team_ids=missing,
        duplicate_team_ids=duplicates,
        malformed_matchup_indexes=tuple(malformed),
    )
