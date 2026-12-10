"""League-configured playoff horizon priorities; no player forecasts are made here."""

from enum import StrEnum


class PlayoffWeekRole(StrEnum):
    PREPARATION = "preparation"
    BYE = "bye"
    MUST_WIN = "must_win"
    CONDITIONAL = "conditional_on_advancing"
    CHAMPIONSHIP = "championship_if_advanced"


_PRIORITY_ORDER = {
    PlayoffWeekRole.MUST_WIN: 1,
    PlayoffWeekRole.CONDITIONAL: 2,
    PlayoffWeekRole.CHAMPIONSHIP: 2,
    PlayoffWeekRole.PREPARATION: 3,
    PlayoffWeekRole.BYE: 4,
}


def build_playoff_week_plan(
    playoff_weeks: list[int],
    *,
    bye_weeks: list[int] | None = None,
    preparation_week: int | None = None,
) -> list[dict[str, int | str]]:
    """Return decision horizons for a team's configured fantasy playoff path.

    The first non-bye playoff week is the must-win round. Later rounds are conditional
    on advancing; the final scheduled week is the championship only if reached.
    A bye week has no lineup decision value for that team. The default preparation
    week is the week immediately before the first scheduled playoff week.
    """
    if not playoff_weeks:
        raise ValueError("at least one playoff week is required")
    if any(type(week) is not int or not 1 <= week <= 22 for week in playoff_weeks):
        raise ValueError("playoff weeks must be integers between 1 and 22")
    if len(set(playoff_weeks)) != len(playoff_weeks):
        raise ValueError("playoff weeks must be unique")

    weeks = sorted(playoff_weeks)
    byes = set(bye_weeks or [])
    if any(type(week) is not int or not 1 <= week <= 22 for week in byes):
        raise ValueError("bye weeks must be integers between 1 and 22")
    if not byes.issubset(weeks):
        raise ValueError("every bye week must be part of the playoff schedule")

    active_weeks = [week for week in weeks if week not in byes]
    if not active_weeks:
        raise ValueError("a playoff path must contain at least one active game week")

    prep_week = preparation_week
    if prep_week is None:
        prep_week = weeks[0] - 1
    if prep_week is not None and prep_week in weeks:
        raise ValueError("preparation week cannot overlap a playoff week")
    if prep_week is not None and (type(prep_week) is not int or not 1 <= prep_week <= 22):
        raise ValueError("preparation week must be an integer between 1 and 22")

    plan: list[dict[str, int | str]] = []
    if prep_week is not None:
        plan.append(
            {
                "week": prep_week,
                "role": PlayoffWeekRole.PREPARATION.value,
                "priority_order": _PRIORITY_ORDER[PlayoffWeekRole.PREPARATION],
            }
        )

    for week in weeks:
        if week in byes:
            role = PlayoffWeekRole.BYE
        elif week == active_weeks[0]:
            role = PlayoffWeekRole.MUST_WIN
        elif week == weeks[-1]:
            role = PlayoffWeekRole.CHAMPIONSHIP
        else:
            role = PlayoffWeekRole.CONDITIONAL
        plan.append(
            {
                "week": week,
                "role": role.value,
                "priority_order": _PRIORITY_ORDER[role],
            }
        )
    return sorted(plan, key=lambda item: item["week"])
