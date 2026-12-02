"""Market probabilities computed exactly from the Dixon-Coles score matrix."""

from dataclasses import dataclass

import numpy as np
from penaltyblog.models import create_dixon_coles_grid

OU_LINES = (1.5, 2.5, 3.5)
AH_LINES = (-1.5, -0.5, 0.5, 1.5)


@dataclass(frozen=True)
class Outcome:
    """Probability of winning a selection and of a stake refund (push)."""

    win: float
    push: float = 0.0


MarketProbs = dict[str, Outcome]


def markets_from_lambdas(lh: float, la: float, rho: float) -> MarketProbs:
    """Price all supported markets from expected goals and Dixon-Coles rho.

    The score matrix comes from penaltyblog (up to 15 goals per side) and is
    already renormalised to sum to 1, so every market is an exact sum over it.
    Asian handicap lines are from the home team's perspective; only half-lines
    are supported, so there are no pushes except draw-no-bet.
    """
    if lh <= 0 or la <= 0:
        raise ValueError("Expected goals (lambdas) must be strictly positive.")
    grid = np.asarray(create_dixon_coles_grid(lh, la, rho).grid, dtype=float)
    n_home, n_away = grid.shape
    home_goals, away_goals = np.indices((n_home, n_away))
    diff = home_goals - away_goals
    total = home_goals + away_goals

    def p(mask: np.ndarray) -> float:
        return float(grid[mask].sum())

    home, draw, away = p(diff > 0), p(diff == 0), p(diff < 0)
    out: MarketProbs = {
        "1x2:home": Outcome(home),
        "1x2:draw": Outcome(draw),
        "1x2:away": Outcome(away),
        "dc:1x": Outcome(home + draw),
        "dc:12": Outcome(home + away),
        "dc:x2": Outcome(draw + away),
        "dnb:home": Outcome(home, draw),
        "dnb:away": Outcome(away, draw),
    }
    for line in OU_LINES:
        over = p(total > line)
        out[f"ou:{line:.1f}:over"] = Outcome(over)
        out[f"ou:{line:.1f}:under"] = Outcome(p(total < line))
    btts = p((home_goals > 0) & (away_goals > 0))
    out["btts:yes"] = Outcome(btts)
    out["btts:no"] = Outcome(p((home_goals == 0) | (away_goals == 0)))
    for line in AH_LINES:
        out[f"ah:{line:+.1f}:home"] = Outcome(p(diff > -line))
        out[f"ah:{line:+.1f}:away"] = Outcome(p(diff < -line))
    return out
