from datetime import UTC, timedelta

import pandas as pd
import pytest

from botapuestas.models.goals import GoalsModel, UnknownTeamError

XI = 0.0018


def test_strong_team_expected_to_score_more(synthetic_league):
    df = synthetic_league()
    as_of = df["kickoff_utc"].max() + timedelta(days=1)
    model = GoalsModel.fit(df, as_of.to_pydatetime(), XI)
    assert model.lambdas("Fuerte", "Debil")[0] > model.lambdas("Debil", "Fuerte")[0]
    assert isinstance(model.rho, float)
    assert "Fuerte" in model.teams
    assert model.n_train == len(df)


def test_as_of_uses_strictly_earlier_dates(synthetic_league):
    df = synthetic_league()
    as_of = df.loc[df["round"] == 10, "kickoff_utc"].iloc[0].to_pydatetime()
    expected = int((df["kickoff_utc"].dt.date < as_of.date()).sum())
    assert 0 < expected < len(df)
    assert GoalsModel.fit(df, as_of, XI).n_train == expected


def test_same_day_match_is_not_used(synthetic_league):
    df = synthetic_league()
    as_of = df.loc[df["round"] == 10, "kickoff_utc"].iloc[0].to_pydatetime()
    before = GoalsModel.fit(df, as_of, XI)
    extra = df.iloc[[0]].copy()
    extra["kickoff_utc"] = as_of.astimezone(UTC).replace(hour=23, minute=0)
    extra["home_goals"], extra["away_goals"] = 9, 0
    after = GoalsModel.fit(pd.concat([df, extra], ignore_index=True), as_of, XI)
    assert after.n_train == before.n_train
    assert after.lambdas("Fuerte", "Debil") == pytest.approx(before.lambdas("Fuerte", "Debil"))


def test_unknown_team_raises(synthetic_league):
    df = synthetic_league()
    model = GoalsModel.fit(df, df["kickoff_utc"].max().to_pydatetime() + timedelta(days=1), XI)
    with pytest.raises(UnknownTeamError):
        model.lambdas("Fuerte", "Inexistente")
    with pytest.raises(UnknownTeamError):
        model.lambdas("Inexistente", "Debil")


def test_fit_without_training_data_raises(synthetic_league):
    df = synthetic_league()
    with pytest.raises(ValueError):
        GoalsModel.fit(df, df["kickoff_utc"].min().to_pydatetime(), XI)
