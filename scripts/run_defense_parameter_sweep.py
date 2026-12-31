"""Nested chronological D/ST parameter selection with unseen-season evaluation.

Each season's parameter choice uses only earlier seasons. Every season is
replayed independently, so its weekly model updates still use only finalized
prior-week outcomes. This is a parameter diagnostic, not production promotion.
"""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

try:
    from scripts.run_blind_backtest import run
except ModuleNotFoundError:
    from run_blind_backtest import run

# Keep the sweep deliberately small: vary one parameter while holding the
# prior-smoothing baseline fixed. This cuts redundant full-season replays by
# two-thirds and avoids confounding two simultaneous parameter changes.
CANDIDATES = tuple(
    {"defense_weight_cap": cap, "defense_prior_smoothing": 8.0}
    for cap in (0.15, 0.30, 0.45)
)
DEFAULT = {"defense_weight_cap": 0.30, "defense_prior_smoothing": 8.0}


def _defense_mae(payload: dict, params: dict) -> float | None:
    configured = copy.deepcopy(payload)
    configured.update(params)
    return run(configured)["model_scorecards"]["dna_position_specialist"]["DEF"]["mae"]


def choose_parameters(history_scores: list[dict]) -> dict:
    """Choose the lowest mean prior-season DEF MAE; stable tie-break by grid order."""
    viable = []
    for candidate in CANDIDATES:
        values = [
            row["scores"][_key(candidate)]
            for row in history_scores
            if row["scores"].get(_key(candidate)) is not None
        ]
        if values:
            viable.append((sum(values) / len(values), CANDIDATES.index(candidate), candidate))
    return min(viable, key=lambda item: (item[0], item[1]))[2] if viable else DEFAULT.copy()


def _key(params: dict) -> str:
    return f"cap={params['defense_weight_cap']:.2f};smooth={params['defense_prior_smoothing']:.1f}"


def run_sweep(payload: dict) -> dict:
    seasons = sorted(payload["seasons"], key=lambda row: int(row["season"]))
    # Cache every season/config result. The selected and default settings are
    # frequently members of the candidate grid and must not trigger duplicate
    # expensive full-season replays.
    score_cache: dict[tuple[int, str], float | None] = {}

    def score_once(season_payload: dict, params: dict) -> float | None:
        cache_key = (int(season_payload["season"]), _key(params))
        if cache_key not in score_cache:
            score_cache[cache_key] = _defense_mae(season_payload, params)
        return score_cache[cache_key]

    if len(seasons) < 2:
        raise ValueError("at least two seasons are required for unseen-season evaluation")
    score_history = []
    season_rows = []
    for season_payload in seasons:
        season = int(season_payload["season"])
        selected = choose_parameters(score_history)
        # Evaluate selected setting and frozen default on this unseen season.
        selected_mae = score_once(season_payload, selected)
        default_mae = (
            selected_mae if selected == DEFAULT else score_once(season_payload, DEFAULT)
        )
        season_rows.append({
            "season": season,
            "selection_basis": "prior completed seasons only",
            "prior_seasons_used": [row["season"] for row in score_history],
            "selected_parameters": selected,
            "selected_def_mae": selected_mae,
            "default_parameters": DEFAULT,
            "default_def_mae": default_mae,
            "mae_delta_vs_default": (
                selected_mae - default_mae
                if selected_mae is not None and default_mae is not None else None
            ),
        })
        # Candidate tuning scores for this season become available only to later seasons.
        candidate_scores = {
            _key(candidate): score_once(season_payload, candidate)
            for candidate in CANDIDATES
        }
        score_history.append({"season": season, "scores": candidate_scores})
    deltas = [row["mae_delta_vs_default"] for row in season_rows
              if row["mae_delta_vs_default"] is not None]
    wins = sum(delta < 0 for delta in deltas)
    return {
        "status": "completed_nested_chronological_dst_parameter_sweep",
        "tested_seasons": [int(row["season"]) for row in seasons],
        "candidate_grid": list(CANDIDATES),
        "evaluation_efficiency": {
            "unique_season_parameter_replays": len(score_cache),
            "maximum_replays_without_cache": len(seasons) * (len(CANDIDATES) + 2),
            "candidate_scope": "three D/ST trend-weight caps (0.15, 0.30, 0.45) at fixed prior smoothing 8.0",
        },
        "season_results": season_rows,
        "summary": {
            "seasons_with_lower_mae_than_default": wins,
            "seasons_evaluated": len(deltas),
            "mean_unseen_season_mae_delta_vs_default": (
                sum(deltas) / len(deltas) if deltas else None
            ),
            "interpretation": (
                "Negative MAE delta favors walk-forward selected settings. "
                "No promotion is justified without a consistent improvement and "
                "a separate untouched final holdout."
            ),
        },
        "limitations": [
            "This tunes only two D/ST trend parameters; it does not add missing point-in-time injury, odds, weather, or opponent features.",
            "Season-level selection is chronological; each season's weekly projections still use only prior finalized weeks.",
            "The replay's documented historical eligibility and timestamp proxies remain limitations.",
            "Results are a challenger diagnostic, not production readiness or a 95% accuracy claim.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = run_sweep(json.loads(args.input.read_text(encoding="utf-8")))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"status": report["status"], "summary": report["summary"],
                      "season_results": report["season_results"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
