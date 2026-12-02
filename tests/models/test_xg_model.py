from datetime import timedelta

import numpy as np
import pytest
from scipy.optimize import check_grad

from botapuestas.models.goals import UnknownTeamError
from botapuestas.models.xg_model import XgModel, _neg_log_lik_and_grad

XI = 0.0018


def _as_of(df):
    return (df["kickoff_utc"].max() + timedelta(days=1)).to_pydatetime()


def test_recovers_home_advantage_and_strengths(synthetic_league):
    df = synthetic_league(seasons=4)
    model = XgModel.fit(df, _as_of(df), 0.0)
    assert abs(model.home_adv - df.attrs["true"]["home_adv"]) < 0.05
    assert model.attack["Fuerte"] > model.attack["Debil"]
    assert model.defence["Fuerte"] < model.defence["Debil"]
    assert sum(model.attack.values()) == pytest.approx(0.0, abs=1e-9)
    assert sum(model.defence.values()) == pytest.approx(0.0, abs=1e-9)
    assert model.lambdas("Fuerte", "Debil")[0] > model.lambdas("Debil", "Fuerte")[0]


def test_matches_without_xg_are_ignored(synthetic_league):
    df = synthetic_league()
    df.loc[df.index[:30], "home_xg"] = None
    df.loc[df.index[30:40], "away_xg"] = None
    model = XgModel.fit(df, _as_of(df), XI)
    assert model.n_train == len(df) - 40


def test_as_of_uses_strictly_earlier_dates(synthetic_league):
    df = synthetic_league()
    as_of = df.loc[df["round"] == 10, "kickoff_utc"].iloc[0].to_pydatetime()
    expected = int((df["kickoff_utc"].dt.date < as_of.date()).sum())
    assert XgModel.fit(df, as_of, XI).n_train == expected


def test_no_training_rows_raises(synthetic_league):
    df = synthetic_league()
    with pytest.raises(ValueError):
        XgModel.fit(df, df["kickoff_utc"].min().to_pydatetime(), XI)


def test_unknown_team_raises(synthetic_league):
    df = synthetic_league()
    model = XgModel.fit(df, _as_of(df), XI)
    with pytest.raises(UnknownTeamError):
        model.lambdas("Nadie", "Debil")


def test_analytic_gradient_matches_finite_differences():
    rng = np.random.default_rng(0)
    n, m = 5, 60
    hi, ai = rng.integers(0, n, m), rng.integers(0, n, m)
    yh, ya = rng.gamma(3.0, 0.5, m), rng.gamma(3.0, 0.5, m)
    w = rng.uniform(0.2, 1.0, m)
    theta = rng.normal(0.0, 0.2, 2 + 2 * (n - 1))

    def f(t):
        return _neg_log_lik_and_grad(t, n, hi, ai, yh, ya, w)[0]

    def g(t):
        return _neg_log_lik_and_grad(t, n, hi, ai, yh, ya, w)[1]

    assert check_grad(f, g, theta) < 1e-4
