"""Time-weighted quasi-Poisson model fitted on expected goals (xG)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd
import penaltyblog as pb
from scipy.optimize import minimize

from botapuestas.models.goals import UnknownTeamError


def _expand(free: np.ndarray) -> np.ndarray:
    """Full sum-to-zero vector from its first n-1 free entries."""
    return np.append(free, -free.sum())


def _neg_log_lik_and_grad(
    theta: np.ndarray,
    n_teams: int,
    home_idx: np.ndarray,
    away_idx: np.ndarray,
    home_y: np.ndarray,
    away_y: np.ndarray,
    weights: np.ndarray,
) -> tuple[float, np.ndarray]:
    """Negative weighted quasi-Poisson objective ``-sum w (y log(l) - l)`` and its gradient.

    ``theta = [mu, home_adv, att_free (n-1), def_free (n-1)]``; the last team's attack and
    defence are minus the sum of the others, so both vectors sum to zero.
    """
    k = n_teams - 1
    mu, home_adv = theta[0], theta[1]
    att = _expand(theta[2 : 2 + k])
    dfn = _expand(theta[2 + k :])
    eta_h = mu + home_adv + att[home_idx] - dfn[away_idx]
    eta_a = mu + att[away_idx] - dfn[home_idx]
    lam_h, lam_a = np.exp(eta_h), np.exp(eta_a)
    value = -np.sum(weights * (home_y * eta_h - lam_h + away_y * eta_a - lam_a))
    # d(-ll)/d eta = -w (y - lambda)
    r_h = -weights * (home_y - lam_h)
    r_a = -weights * (away_y - lam_a)
    g_att = np.bincount(home_idx, r_h, n_teams) + np.bincount(away_idx, r_a, n_teams)
    g_def = -np.bincount(away_idx, r_h, n_teams) - np.bincount(home_idx, r_a, n_teams)
    grad = np.concatenate(
        [
            [r_h.sum() + r_a.sum(), r_h.sum()],
            g_att[:k] - g_att[k],  # chain rule through the sum-to-zero expansion
            g_def[:k] - g_def[k],
        ]
    )
    return float(value), grad


@dataclass
class XgModel:
    """Fitted xG model.

    log lambda_home = mu + home_adv + att_h - def_a; log lambda_away = mu + att_a - def_h.
    Identifiability: sum(att) = 0 and sum(def) = 0 (enforced by reparametrization), so mu is
    the league-average log goal rate. ``defence`` is higher = concedes more.
    """

    mu: float
    home_adv: float
    attack: dict[str, float]
    defence: dict[str, float]
    n_train: int

    @property
    def teams(self) -> set[str]:
        return set(self.attack)

    @classmethod
    def fit(cls, matches: pd.DataFrame, as_of: datetime, xi: float) -> XgModel:
        """Fit on matches with xG for both sides, strictly before ``as_of``'s date."""
        dates = matches["kickoff_utc"].dt.tz_convert("UTC").dt.date
        has_xg = matches["home_xg"].notna() & matches["away_xg"].notna()
        train = matches[(dates < as_of.date()) & has_xg]
        if train.empty:
            raise ValueError(f"No training matches with xG before {as_of.date()}")
        train_dates = list(dates[train.index])
        weights = np.asarray(
            pb.models.dixon_coles_weights(train_dates, xi, base_date=as_of.date()), dtype=float
        )
        names = sorted(set(train["home"]) | set(train["away"]))
        index = {t: i for i, t in enumerate(names)}
        n = len(names)
        home_idx = train["home"].map(index).to_numpy()
        away_idx = train["away"].map(index).to_numpy()
        home_y = train["home_xg"].to_numpy(dtype=float)
        away_y = train["away_xg"].to_numpy(dtype=float)

        x0 = np.zeros(2 + 2 * (n - 1))
        x0[0] = np.log(max(np.average(np.concatenate([home_y, away_y])), 1e-3))
        res = minimize(
            _neg_log_lik_and_grad,
            x0,
            args=(n, home_idx, away_idx, home_y, away_y, weights),
            jac=True,
            method="L-BFGS-B",
        )
        k = n - 1
        att = _expand(res.x[2 : 2 + k])
        dfn = _expand(res.x[2 + k :])
        return cls(
            mu=float(res.x[0]),
            home_adv=float(res.x[1]),
            attack={t: float(att[i]) for t, i in index.items()},
            defence={t: float(dfn[i]) for t, i in index.items()},
            n_train=len(train),
        )

    def lambdas(self, home: str, away: str) -> tuple[float, float]:
        """Expected goals (home, away) for the fixture."""
        for team in (home, away):
            if team not in self.attack:
                raise UnknownTeamError(team)
        lam_h = np.exp(self.mu + self.home_adv + self.attack[home] - self.defence[away])
        lam_a = np.exp(self.mu + self.attack[away] - self.defence[home])
        return float(lam_h), float(lam_a)
