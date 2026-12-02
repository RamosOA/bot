"""Scoring metrics, CLV and segment status (spec 8.1)."""

from collections.abc import Sequence
from typing import Literal

import numpy as np
from scipy import stats

_EPS = 1e-15

SegmentStatus = Literal["en_prueba", "validado", "pausado"]


def _validate(probs, outcome_idx) -> tuple[np.ndarray, np.ndarray]:
    p = np.asarray(probs, dtype=float)
    y = np.asarray(outcome_idx)
    if p.ndim != 2:
        raise ValueError("probs must be 2-D (n, k)")
    if y.ndim != 1 or y.shape[0] != p.shape[0]:
        raise ValueError("outcome_idx must be 1-D with one entry per row of probs")
    y = y.astype(int)
    if p.shape[0] and (y.min() < 0 or y.max() >= p.shape[1]):
        raise ValueError("outcome_idx out of range")
    return p, y


def log_loss(probs, outcome_idx) -> float:
    """Mean of -log(p[outcome]) with p clipped to [1e-15, 1]."""
    p, y = _validate(probs, outcome_idx)
    chosen = np.clip(p[np.arange(len(y)), y], _EPS, 1.0)
    return float(np.mean(-np.log(chosen)))


def brier(probs, outcome_idx) -> float:
    """Multiclass Brier score: mean of sum_k (p_k - y_k)^2."""
    p, y = _validate(probs, outcome_idx)
    onehot = np.zeros_like(p)
    onehot[np.arange(len(y)), y] = 1.0
    return float(np.mean(np.sum((p - onehot) ** 2, axis=1)))


def mean_ci(values: Sequence[float], level: float = 0.9) -> tuple[float, float, float]:
    """Mean and two-sided Student-t confidence interval."""
    arr = np.asarray(values, dtype=float)
    n = arr.size
    if n == 0:
        raise ValueError("values must not be empty")
    mean = float(arr.mean())
    if n < 2:
        return mean, -float("inf"), float("inf")
    sem = float(stats.sem(arr))
    if sem == 0.0:
        return mean, mean, mean
    half = float(stats.t.ppf((1 + level) / 2, n - 1)) * sem
    return mean, mean - half, mean + half


def clv(taken_odds: float, closing_fair_prob: float) -> float:
    """Closing line value: taken_odds * closing_fair_prob - 1."""
    if taken_odds <= 1:
        raise ValueError("taken_odds must be > 1")
    if not 0 < closing_fair_prob <= 1:
        raise ValueError("closing_fair_prob must be in (0, 1]")
    return float(taken_odds * closing_fair_prob - 1)


# Spec 8.1: a top-5 segment can only be validated from a backtest with >= 2 walk-forward seasons.
MIN_OOS_SEASONS_FOR_VALIDATION = 2


def cap_backtest_status(status: SegmentStatus, oos_seasons: int) -> SegmentStatus:
    """``validado`` needs >= 2 out-of-sample seasons; otherwise ``en_prueba`` (pausado stays)."""
    if status == "validado" and oos_seasons < MIN_OOS_SEASONS_FOR_VALIDATION:
        return "en_prueba"
    return status


def segment_status(
    n_bets: int,
    clv_values: Sequence[float],
    ll_model: float,
    ll_market: float,
) -> SegmentStatus:
    """validado / pausado / en_prueba per spec 8.1."""
    if n_bets < 100:
        return "en_prueba"
    _, lo, hi = mean_ci(clv_values, level=0.9)
    if n_bets >= 150 and lo > 0 and ll_model <= ll_market + 0.005:
        return "validado"
    if hi < 0:
        return "pausado"
    return "en_prueba"
