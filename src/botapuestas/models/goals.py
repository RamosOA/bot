"""Dixon-Coles goals model with time decay (wraps penaltyblog)."""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from datetime import datetime

import pandas as pd
import penaltyblog as pb


class UnknownTeamError(KeyError):
    """Raised when a team was not seen in the training data."""


@dataclass
class GoalsModel:
    """Fitted Dixon-Coles model: expected goals per side plus the rho correction."""

    _model: pb.models.DixonColesGoalModel
    teams: set[str]
    rho: float
    n_train: int

    @classmethod
    def fit(cls, matches: pd.DataFrame, as_of: datetime, xi: float) -> GoalsModel:
        """Fit using only matches played on a date strictly before ``as_of``'s date."""
        dates = matches["kickoff_utc"].dt.tz_convert("UTC").dt.date
        train = matches[dates < as_of.date()]
        if train.empty:
            raise ValueError(f"No training matches before {as_of.date()}")
        train_dates = list(dates[train.index])
        weights = pb.models.dixon_coles_weights(train_dates, xi, base_date=as_of.date())
        model = pb.models.DixonColesGoalModel(
            train["home_goals"].to_numpy(),
            train["away_goals"].to_numpy(),
            train["home"].to_numpy(),
            train["away"].to_numpy(),
            weights=weights,
        )
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", module=r"scipy\.optimize")
            model.fit(use_gradient=True)
        teams = set(train["home"]) | set(train["away"])
        return cls(model, teams, float(model.params["rho"]), len(train))

    def lambdas(self, home: str, away: str) -> tuple[float, float]:
        """Expected goals (home, away) for the fixture."""
        for team in (home, away):
            if team not in self.teams:
                raise UnknownTeamError(team)
        with warnings.catch_warnings():
            # penaltyblog sets ndarray.shape directly (NumPy 2.5 deprecation); not our code.
            warnings.filterwarnings(
                "ignore", message="Setting the shape on a NumPy array", category=DeprecationWarning
            )
            grid = self._model.predict(home, away)
        return float(grid.home_goal_expectation), float(grid.away_goal_expectation)
