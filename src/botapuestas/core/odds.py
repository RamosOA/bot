"""Odds maths: de-vig, expected value and Kelly staking."""

import math
from collections.abc import Sequence
from typing import Literal

import penaltyblog as pb
from penaltyblog.implied import ImpliedMethod, OddsFormat

Method = Literal["shin", "power", "multiplicative"]

_METHODS = {
    "shin": ImpliedMethod.SHIN,
    "power": ImpliedMethod.POWER,
    "multiplicative": ImpliedMethod.MULTIPLICATIVE,
}


def _check_odds(odds: float) -> None:
    if math.isnan(odds) or odds <= 1.0:
        raise ValueError(f"decimal odds must be > 1.0, got {odds}")


def _check_prob(name: str, p: float) -> None:
    if math.isnan(p) or not 0.0 <= p <= 1.0:
        raise ValueError(f"{name} must be in [0, 1], got {p}")


def _check_probs(win_prob: float, push_prob: float) -> None:
    _check_prob("win_prob", win_prob)
    _check_prob("push_prob", push_prob)
    if win_prob + push_prob > 1.0 + 1e-12:
        raise ValueError(f"win_prob + push_prob must be <= 1, got {win_prob + push_prob}")


def devig(odds: Sequence[float], method: Method = "shin") -> list[float]:
    """Remove the bookmaker margin from decimal odds, returning fair probabilities.

    If the book has no margin (sum of 1/odds <= 1) the multiplicative
    normalisation is used for every method, since Shin/power are undefined.
    """
    if len(odds) == 0:
        raise ValueError("odds must not be empty")
    if method not in _METHODS:
        raise ValueError(f"unknown method {method!r}")
    values = [float(o) for o in odds]
    for o in values:
        _check_odds(o)
    inv = [1.0 / o for o in values]
    total = sum(inv)
    if total <= 1.0 + 1e-12:
        return [p / total for p in inv]
    result = pb.implied.calculate_implied(
        odds=values, method=_METHODS[method], odds_format=OddsFormat.DECIMAL
    )
    return [float(p) for p in result.probabilities]


def expected_value(win_prob: float, odds: float, push_prob: float = 0.0) -> float:
    """EV per unit staked; a push returns the stake (net 0)."""
    _check_odds(odds)
    _check_probs(win_prob, push_prob)
    return win_prob * odds + push_prob - 1.0


def kelly_fraction(win_prob: float, odds: float, push_prob: float = 0.0) -> float:
    """Full Kelly fraction of bankroll, floored at 0 (push-aware)."""
    _check_odds(odds)
    _check_probs(win_prob, push_prob)
    b = odds - 1.0
    q = max(0.0, 1.0 - win_prob - push_prob)
    denom = b * (win_prob + q)
    if denom <= 0.0:
        return 0.0
    return max(0.0, (b * win_prob - q) / denom)


def kelly_stake(
    win_prob: float,
    odds: float,
    bankroll: float,
    fraction: float = 0.25,
    cap_pct: float = 0.02,
    push_prob: float = 0.0,
) -> float:
    """Fractional-Kelly stake, capped at cap_pct of the bankroll."""
    if math.isnan(bankroll) or bankroll < 0:
        raise ValueError(f"bankroll must be >= 0, got {bankroll}")
    f = kelly_fraction(win_prob, odds, push_prob) * fraction
    return bankroll * min(f, cap_pct)
