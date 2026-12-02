"""Hyper-parameter grid search on a validation season.

The expensive walk-forward fit depends only on ``(xi, alpha_goals)``; its raw predictions are
cached and every ``(blend_w, calibration)`` combination is evaluated from that cache.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

import pandas as pd

from botapuestas.backtest.params import ModelParams
from botapuestas.backtest.simulate import simulate_value_bets
from botapuestas.backtest.walkforward import finalize_predictions, predict_raw


@dataclass(frozen=True)
class TuneGrid:
    xi: tuple[float, ...] = (0.0005, 0.001, 0.0018, 0.003)
    alpha_goals: tuple[float, ...] = (1.0, 0.6, 0.3)
    blend_w: tuple[float, ...] = (0.0, 0.25, 0.5, 0.75, 1.0)
    calibration: tuple[str, ...] = ("none", "platt", "isotonic")


DEFAULT_GRID = TuneGrid()


@dataclass
class TuneResult:
    best_params: ModelParams
    best_metrics: dict[str, float | None]
    results: list[tuple[ModelParams, float]] = field(default_factory=list)
    n_fits: int = 0


def _clean(value: float) -> float | None:
    return None if value is None or math.isnan(value) else float(value)


def _family_value(summary: pd.DataFrame, family: str, column: str) -> float:
    row = summary[summary["market_family"] == family]
    return float(row[column].iloc[0]) if len(row) else float("nan")


def previous_season(season: str) -> str:
    """``"2024-2025"`` -> ``"2023-2024"``."""
    start, sep, end = season.partition("-")
    if not (sep and start.isdigit() and end.isdigit()):
        raise ValueError(f"temporada inválida: {season!r}")
    return f"{int(start) - 1}-{int(end) - 1}"


def tune(
    matches: pd.DataFrame,
    val_season: str,
    grid: TuneGrid = DEFAULT_GRID,
    refit_every_days: int = 7,
) -> TuneResult:
    """Pick the params with the lowest 1x2 log-loss of ``p_final`` on ``val_season``.

    The walk-forward runs over ``[val-1, val]`` so calibrators are fitted on val-1 and applied to
    val; only val rows are scored. Needs 2 complete seasons before val-1 (warmup).
    """
    prev_season = previous_season(val_season)
    best: tuple[float, ModelParams, dict[str, float | None]] | None = None
    results: list[tuple[ModelParams, float]] = []
    fits = 0
    for xi, alpha in itertools.product(grid.xi, grid.alpha_goals):
        try:
            raw = predict_raw(
                matches,
                [prev_season, val_season],
                ModelParams(xi, alpha, 1.0, "none"),
                refit_every_days,
            )
        except ValueError as exc:
            raise ValueError(f"no se puede ajustar {val_season}: {exc}") from exc
        fits += 1
        for blend_w, calibration in itertools.product(grid.blend_w, grid.calibration):
            params = ModelParams(xi, alpha, blend_w, calibration)  # type: ignore[arg-type]
            preds = finalize_predictions(raw, params)
            summary = simulate_value_bets(preds[preds["season"] == val_season]).summary
            ll = _family_value(summary, "1x2", "ll_model")
            results.append((params, ll))
            if math.isnan(ll):
                continue
            if best is None or ll < best[0]:
                metrics = {
                    "ll_1x2": _clean(ll),
                    "ll_market_1x2": _clean(_family_value(summary, "1x2", "ll_market")),
                    "ll_ou25": _clean(_family_value(summary, "ou:2.5", "ll_model")),
                }
                best = (ll, params, metrics)
    if best is None:
        raise ValueError(f"sin partidos evaluables en la temporada de validación {val_season}")
    return TuneResult(best[1], best[2], results, fits)
