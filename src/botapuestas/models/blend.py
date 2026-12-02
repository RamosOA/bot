"""Combination of goals and xG expected goals, and blending of model with market probabilities."""

from __future__ import annotations

import math
from collections.abc import Sequence


def combine_lambdas(
    goals: tuple[float, float],
    xg: tuple[float, float] | None,
    alpha: float,
) -> tuple[float, float]:
    """Weighted geometric mean ``goals^alpha * xg^(1-alpha)`` of the two (home, away) lambdas.

    ``alpha`` is the weight of the goals model. If ``xg`` is None, ``goals`` is returned.
    """
    if not 0.0 <= alpha <= 1.0:
        raise ValueError(f"alpha must be in [0, 1], got {alpha}")
    if any(lam <= 0 for lam in goals) or (xg is not None and any(lam <= 0 for lam in xg)):
        raise ValueError("all lambdas must be strictly positive")
    if xg is None:
        return goals
    home = math.exp(alpha * math.log(goals[0]) + (1.0 - alpha) * math.log(xg[0]))
    away = math.exp(alpha * math.log(goals[1]) + (1.0 - alpha) * math.log(xg[1]))
    return home, away


def log_pool(model: Sequence[float], market: Sequence[float], w: float) -> list[float]:
    """Blend model and market probabilities: ``p ∝ model^w * market^(1-w)``, normalized.

    ``w`` is the weight of the model. Computed in log space for numerical stability.
    """
    if len(model) != len(market):
        raise ValueError("model and market must have the same length")
    if not 0.0 <= w <= 1.0:
        raise ValueError(f"w must be in [0, 1], got {w}")
    if any(p <= 0 for p in (*model, *market)):
        raise ValueError("all probabilities must be strictly positive")
    log_scores = [
        w * math.log(m) + (1.0 - w) * math.log(k) for m, k in zip(model, market, strict=True)
    ]
    top = max(log_scores)
    weights = [math.exp(s - top) for s in log_scores]
    total = sum(weights)
    return [v / total for v in weights]
