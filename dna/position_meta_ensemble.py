

def build_position_champion_ledger(
    model_ledgers: Mapping[str, Sequence[Mapping]],
    actual_results: Sequence[ActualResult],
    week_entries: Sequence[Mapping],
    *,
    min_point_samples: int = 20,
    min_rank_weeks: int = 4,
    top_k: int = 12,
) -> tuple[list[dict], dict[str, dict[str, str]]]:
    """Select point and ranking champions independently using prior finalized weeks only."""
    if min_point_samples < 1 or min_rank_weeks < 1 or top_k < 1:
        raise ValueError("sample gates and top_k must be positive")
    actuals = {
        (row.player_id, row.week): row
        for row in actual_results
        if row.final
    }
    indexed = {
        model: {
            (int(row["week"]), str(row["player_id"])): row
            for row in model_ledgers.get(model, ())
        }
        for model in BASE_MODELS
    }
    output: list[dict] = []
    choices: dict[str, dict[str, str]] = {}
    for entry in sorted(week_entries, key=lambda row: int(row["week"])):
        week = int(entry["week"])
        cutoff = _timestamp(str(entry["issued_at"]))
        selected_by_position: dict[str, tuple[str, str]] = {}
        for position in POSITIONS:
            point_mae: dict[str, list[float]] = {model: [] for model in BASE_MODELS}
            rank_hits: dict[str, int] = {model: 0 for model in BASE_MODELS}
            rank_selected: dict[str, int] = {model: 0 for model in BASE_MODELS}
            rank_weeks: dict[str, int] = {model: 0 for model in BASE_MODELS}
            for model in BASE_MODELS:
                by_prior_week: dict[int, list[tuple[int, float, str]]] = {}
                for (forecast_week, player_id), forecast in indexed[model].items():
                    if forecast_week >= week or forecast["position"] != position:
                        continue
                    actual = actuals.get((player_id, forecast_week))
                    if (
                        actual is None or actual.position != position
                        or _timestamp(actual.finalized_at) > cutoff
                    ):
                        continue
                    point_mae[model].append(
                        abs(float(forecast["projected_points"]) - actual.actual_points)
                    )
                    by_prior_week.setdefault(forecast_week, []).append((
                        int(forecast["rank"]), actual.actual_points, player_id
                    ))
                for slate in by_prior_week.values():
                    take = min(top_k, len(slate))
                    if take == 0:
                        continue
                    predicted = {
                        row[2] for row in sorted(slate, key=lambda row: row[0])[:take]
                    }
                    actual_top = {
                        row[2] for row in sorted(
                            slate, key=lambda row: (-row[1], row[0])
                        )[:take]
                    }
                    rank_hits[model] += len(predicted & actual_top)
                    rank_selected[model] += take
                    rank_weeks[model] += 1

            if max((len(values) for values in point_mae.values()), default=0) >= min_point_samples:
                point_model = min(
                    BASE_MODELS,
                    key=lambda model: (
                        mean(point_mae[model]) if point_mae[model] else float("inf"),
                        model,
                    ),
                )
            else:
                point_model = "dna_position_specialist"
            if max(rank_weeks.values(), default=0) >= min_rank_weeks:
                rank_model = max(
                    BASE_MODELS,
                    key=lambda model: (
                        rank_hits[model] / rank_selected[model]
                        if rank_selected[model] else -1.0,
                        -(mean(point_mae[model]) if point_mae[model] else float("inf")),
                        model,
                    ),
                )
            else:
                rank_model = "dna_adaptive"
            selected_by_position[position] = (point_model, rank_model)
            choices[f"{week}:{position}"] = {
                "point_model": point_model,
                "ranking_model": rank_model,
            }

        player_ids = sorted({
            player_id
            for model in BASE_MODELS
            for forecast_week, player_id in indexed[model]
            if forecast_week == week
        })
        for position in POSITIONS:
            point_model, rank_model = selected_by_position[position]
            cohort = []
            for player_id in player_ids:
                point_row = indexed[point_model].get((week, player_id))
                rank_row = indexed[rank_model].get((week, player_id))
                if (
                    point_row is None or rank_row is None
                    or point_row["position"] != position
                    or rank_row["position"] != position
                ):
                    continue
                cohort.append((int(rank_row["rank"]), player_id, point_row))
            cohort.sort(key=lambda row: (row[0], row[1]))
            for rank, (_, player_id, point_row) in enumerate(cohort, start=1):
                output.append({
                    **dict(point_row),
                    "rank": rank,
                    "model_version": "dna-position-champion-v1",
                    "prediction_key": f"{week}:{position}:{player_id}:dna-position-champion-v1",
                    "locked": True,
                    "point_model": point_model,
                    "ranking_model": rank_model,
                })
    return output, choices
