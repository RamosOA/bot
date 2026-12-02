from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from botapuestas.backtest import walkforward
from botapuestas.backtest.params import ModelParams
from botapuestas.backtest.walkforward import load_matches, run_walkforward
from botapuestas.core.odds import devig
from botapuestas.db.models import Match, OddsSnapshot, Team
from botapuestas.models.goals import GoalsModel
from botapuestas.models.markets import markets_from_lambdas

N_TEAMS = 6  # 10 weekly rounds per season -> a test season spans 70 days
ROUNDS = 2 * (N_TEAMS - 1)
PARAMS = ModelParams(xi=0.0018, alpha_goals=0.6, blend_w=0.5, calibration="none")
KEYS_1X2 = ["1x2:home", "1x2:draw", "1x2:away"]
KEYS_OU = ["ou:2.5:over", "ou:2.5:under"]
OUTPUT_COLUMNS = [
    "match_id",
    "competition_code",
    "season",
    "kickoff_utc",
    "market_key",
    "p_model",
    "p_market_open",
    "p_final",
    "won",
    "push",
    "odds_taken",
    "odds_close_pin",
    "p_close_fair",
    "skip_reason",
]
# (bookmaker, phase, margin) for the synthetic books.
BOOKS = [("pinnacle", "pre", 0.03), ("pinnacle", "closing", 0.025), ("market_avg", "pre", 0.07)]
SELECTIONS = [
    ("1x2:home", "1x2__home"),
    ("1x2:draw", "1x2__draw"),
    ("1x2:away", "1x2__away"),
    ("ou:2.5:over", "ou2.5__over"),
    ("ou:2.5:under", "ou2.5__under"),
]


def season_label(k: int) -> str:
    return f"{2023 + k}-{2024 + k}"


def make_frame(make_league, seasons: int = 3, seed: int = 7) -> pd.DataFrame:
    """Synthetic league with ``season``/``match_id`` labels and noisy synthetic odds columns."""
    df = make_league(seed=seed, n_teams=N_TEAMS, seasons=seasons)
    df["season"] = ((df["round"] - 1) // ROUNDS).map(season_label)
    df["match_id"] = np.arange(1, len(df) + 1)
    df["competition_code"] = "SYN"
    rng = np.random.default_rng(seed + 100)
    cols: dict[str, list[float]] = {}
    for lh, la in zip(df["true_lh"], df["true_la"], strict=True):
        fair = markets_from_lambdas(lh, la, 0.0)
        for book, phase, margin in BOOKS:
            for key, suffix in SELECTIONS:
                p = fair[key].win * float(rng.uniform(0.95, 1.05))
                cols.setdefault(f"{book}__{phase}__{suffix}", []).append(1.0 / (p * (1 + margin)))
    for name, values in cols.items():
        df[name] = values
    return df


def season_dates(df: pd.DataFrame, season: str) -> pd.Series:
    return df.loc[df["season"] == season, "kickoff_utc"].dt.date


@pytest.fixture(scope="module")
def frame(synthetic_league):
    return make_frame(synthetic_league)


@pytest.fixture(scope="module")
def result(frame):
    return run_walkforward(frame, [season_label(2)], PARAMS, refit_every_days=7, warmup_seasons=2)


def test_model_params_validation():
    with pytest.raises(ValueError):
        ModelParams(xi=0.001, alpha_goals=1.5, blend_w=0.5, calibration="none")
    with pytest.raises(ValueError):
        ModelParams(xi=0.001, alpha_goals=0.5, blend_w=-0.1, calibration="none")
    with pytest.raises(ValueError):
        ModelParams(xi=0.001, alpha_goals=0.5, blend_w=0.5, calibration="beta")  # type: ignore[arg-type]


def test_output_shape_and_columns(result, frame):
    assert list(result.columns) == OUTPUT_COLUMNS
    test_ids = set(frame.loc[frame["season"] == season_label(2), "match_id"])
    assert set(result["match_id"]) == test_ids
    counts = result.groupby("match_id")["market_key"].apply(sorted)
    assert all(keys == sorted(KEYS_1X2 + KEYS_OU) for keys in counts)
    assert len(result) == 5 * len(test_ids)
    assert result["skip_reason"].isna().all()
    assert result["won"].dtype == bool and result["push"].dtype == bool
    assert not result["push"].any()


def test_no_fit_uses_matches_on_or_after_block_start(frame, monkeypatch):
    original = GoalsModel.fit
    calls: list[tuple[datetime, pd.DataFrame, int]] = []

    def spy(cls, matches, as_of, xi):
        model = original(matches, as_of, xi)
        calls.append((as_of, matches.copy(), model.n_train))
        return model

    monkeypatch.setattr(GoalsModel, "fit", classmethod(spy))
    out = run_walkforward(frame, [season_label(2)], PARAMS, refit_every_days=7, warmup_seasons=2)

    dates = frame["kickoff_utc"].dt.date
    first = season_dates(frame, season_label(2)).min()
    assert len(calls) == 10  # 70 days of test / 7-day blocks
    assert [c[0].date() for c in calls] == [first + timedelta(days=7 * k) for k in range(10)]
    for as_of, passed, n_train in calls:
        assert as_of.tzinfo is not None and as_of.utcoffset() == timedelta(0)
        assert (as_of.hour, as_of.minute, as_of.second) == (0, 0, 0)
        assert passed["kickoff_utc"].dt.date.max() < as_of.date()
        assert n_train == int((dates < as_of.date()).sum())
        assert not any("__" in c for c in passed.columns)  # no odds columns reach the model
        assert list(passed.index) == list(range(len(passed)))
    # every predicted match lies inside the block whose as_of preceded it
    block_starts = [c[0].date() for c in calls]
    for kickoff in out["kickoff_utc"].dt.date.unique():
        start = max(s for s in block_starts if s <= kickoff)
        assert kickoff - start < timedelta(days=7)


def test_future_results_do_not_change_past_predictions(frame, result):
    """Altering the results/xG/closing odds of the final week leaves every prediction unchanged."""
    last_day = season_dates(frame, season_label(2)).max()
    tampered = frame.copy()
    future = tampered["kickoff_utc"].dt.date >= last_day
    tampered.loc[future, "home_goals"] = 9
    tampered.loc[future, "home_xg"] = 7.5
    closing = [c for c in tampered.columns if c.startswith("pinnacle__closing__")]
    tampered[closing] = tampered[closing] * 1.5
    again = run_walkforward(tampered, [season_label(2)], PARAMS, refit_every_days=7)
    pd.testing.assert_series_equal(again["p_model"], result["p_model"])
    pd.testing.assert_series_equal(again["p_final"], result["p_final"])
    pd.testing.assert_series_equal(again["p_market_open"], result["p_market_open"])


def test_closing_odds_are_not_model_inputs(frame, result):
    tampered = frame.copy()
    closing = [c for c in tampered.columns if c.startswith("pinnacle__closing__")]
    tampered[closing] = tampered[closing].iloc[::-1].to_numpy()  # shuffle closing lines
    again = run_walkforward(tampered, [season_label(2)], PARAMS, refit_every_days=7)
    pd.testing.assert_series_equal(again["p_final"], result["p_final"])
    assert not np.allclose(again["p_close_fair"], result["p_close_fair"])


def test_promoted_team_without_history_is_skipped(synthetic_league):
    df = make_frame(synthetic_league)
    in_test = df["season"] == season_label(2)
    for side in ("home", "away"):
        df.loc[in_test & (df[side] == "Eq06"), side] = "Ascendido"
    out = run_walkforward(df, [season_label(2)], PARAMS, refit_every_days=7, warmup_seasons=2)

    promoted = df.loc[(df["home"] == "Ascendido") | (df["away"] == "Ascendido")]
    first_day = promoted["kickoff_utc"].min()
    first_ids = set(promoted.loc[promoted["kickoff_utc"] == first_day, "match_id"])
    rows = out[out["match_id"].isin(first_ids)]
    assert len(rows) == 5 * len(first_ids)
    assert (rows["skip_reason"] == "sin_historial").all()
    assert rows["p_model"].isna().all() and rows["p_final"].isna().all()
    others = out[~out["match_id"].isin(set(promoted["match_id"]))]
    assert others["skip_reason"].isna().all()
    assert others["p_final"].notna().all()


@pytest.mark.parametrize("prior, skipped", [(1, True), (5, True), (6, False)])
def test_team_needs_min_matches_in_training_window(synthetic_league, prior, skipped):
    df = make_frame(synthetic_league)
    in_test = df["season"] == season_label(2)
    for side in ("home", "away"):
        df.loc[in_test & (df[side] == "Eq06"), side] = "Ascendido"
    out = run_walkforward(df, [season_label(2)], PARAMS, refit_every_days=7, warmup_seasons=2)

    promoted = df.loc[(df["home"] == "Ascendido") | (df["away"] == "Ascendido")]
    promoted = promoted.sort_values("kickoff_utc")
    # One match per weekly block: the k-th match is priced with k prior matches in training.
    match_id = promoted["match_id"].iloc[prior]
    rows = out[out["match_id"] == match_id]
    assert len(rows) == 5
    if skipped:
        assert (rows["skip_reason"] == "sin_historial").all()
        assert rows["p_model"].isna().all() and rows["p_final"].isna().all()
    else:
        assert rows["skip_reason"].isna().all()
        assert rows["p_model"].notna().all()
    assert walkforward.MIN_TEAM_MATCHES == 6


def test_1x2_final_probabilities_sum_to_one(result):
    sums = result[result["market_key"].isin(KEYS_1X2)].groupby("match_id")["p_final"].sum()
    assert np.allclose(sums, 1.0)
    ou = result[result["market_key"].isin(KEYS_OU)].groupby("match_id")["p_final"].sum()
    assert np.allclose(ou, 1.0)


def test_won_odds_and_market_columns(result, frame):
    row = result[result["market_key"] == "1x2:home"].iloc[0]
    match = frame.set_index("match_id").loc[row["match_id"]]
    assert row["won"] == (match["home_goals"] > match["away_goals"])
    assert row["odds_taken"] == pytest.approx(match["market_avg__pre__1x2__home"])
    assert row["odds_close_pin"] == pytest.approx(match["pinnacle__closing__1x2__home"])
    sels = ["home", "draw", "away"]
    pre = devig([match[f"pinnacle__pre__1x2__{s}"] for s in sels], method="shin")
    close = devig([match[f"pinnacle__closing__1x2__{s}"] for s in sels], method="shin")
    assert row["p_market_open"] == pytest.approx(pre[0])
    assert row["p_close_fair"] == pytest.approx(close[0])
    over = result[(result["match_id"] == row["match_id"]) & (result["market_key"] == "ou:2.5:over")]
    assert bool(over["won"].iloc[0]) == (match["home_goals"] + match["away_goals"] > 2.5)


def test_blend_w_zero_returns_market(frame):
    params = ModelParams(xi=0.0018, alpha_goals=0.6, blend_w=0.0, calibration="none")
    out = run_walkforward(frame, [season_label(2)], params, refit_every_days=7)
    assert np.allclose(out["p_final"], out["p_market_open"])


def test_blend_w_one_without_calibration_returns_model(frame):
    params = ModelParams(xi=0.0018, alpha_goals=1.0, blend_w=1.0, calibration="none")
    out = run_walkforward(frame, [season_label(2)], params, refit_every_days=7)
    assert np.allclose(out["p_final"], out["p_model"])


def test_missing_market_odds_falls_back_to_model(synthetic_league):
    df = make_frame(synthetic_league)
    target = int(df.loc[df["season"] == season_label(2), "match_id"].iloc[0])
    df.loc[df["match_id"] == target, "pinnacle__pre__1x2__draw"] = np.nan
    df.loc[df["match_id"] == target, "pinnacle__closing__1x2__home"] = 1.0  # invalid
    df.loc[df["match_id"] == target, "market_avg__pre__1x2__away"] = np.nan
    out = run_walkforward(df, [season_label(2)], PARAMS, refit_every_days=7)
    rows = out[out["match_id"] == target].set_index("market_key")
    assert rows.loc[KEYS_1X2, "p_market_open"].isna().all()
    assert rows.loc[KEYS_1X2, "p_close_fair"].isna().all()
    assert np.allclose(rows.loc[KEYS_1X2, "p_final"], rows.loc[KEYS_1X2, "p_model"])
    assert rows.loc[KEYS_1X2, "skip_reason"].isna().all()
    assert np.isnan(rows.loc["1x2:away", "odds_taken"])
    assert rows.loc[KEYS_OU, "p_market_open"].notna().all()  # other family unaffected


def test_odds_columns_absent_entirely(frame):
    bare = frame[[c for c in frame.columns if "__" not in c]]
    out = run_walkforward(bare, [season_label(2)], PARAMS, refit_every_days=7)
    assert out["p_market_open"].isna().all() and out["odds_taken"].isna().all()
    assert np.allclose(out["p_final"], out["p_model"])


def test_goals_only_when_no_xg(frame):
    no_xg = frame.assign(home_xg=np.nan, away_xg=np.nan)
    out = run_walkforward(no_xg, [season_label(2)], PARAMS, refit_every_days=7)
    goals_only = ModelParams(xi=0.0018, alpha_goals=1.0, blend_w=0.5, calibration="none")
    ref = run_walkforward(frame, [season_label(2)], goals_only, refit_every_days=7)
    assert np.allclose(out["p_model"], ref["p_model"])


def test_warmup_seasons_must_exist(frame):
    with pytest.raises(ValueError, match="warmup"):
        run_walkforward(frame, [season_label(1)], PARAMS, warmup_seasons=2)
    with pytest.raises(ValueError, match="not found"):
        run_walkforward(frame, ["1999-2000"], PARAMS)


def test_first_test_season_uncalibrated_second_calibrated(synthetic_league, monkeypatch):
    monkeypatch.setattr(walkforward, "MIN_CALIBRATION_ROWS", 10)
    df = make_frame(synthetic_league, seasons=4)
    params = ModelParams(xi=0.0018, alpha_goals=1.0, blend_w=1.0, calibration="platt")
    out = run_walkforward(df, [season_label(2), season_label(3)], params, refit_every_days=7)
    first = out[out["season"] == season_label(2)]
    second = out[out["season"] == season_label(3)]
    assert np.allclose(first["p_final"], first["p_model"])
    assert not np.allclose(second["p_final"], second["p_model"], atol=1e-3)
    sums = second[second["market_key"].isin(KEYS_1X2)].groupby("match_id")["p_final"].sum()
    assert np.allclose(sums, 1.0)


def test_single_class_family_falls_back_to_no_calibration(synthetic_league, monkeypatch, caplog):
    """R12: a family with a never-occurring outcome in the fitting season is left uncalibrated."""
    monkeypatch.setattr(walkforward, "MIN_CALIBRATION_ROWS", 10)
    df = make_frame(synthetic_league, seasons=4)
    prev = df["season"] == season_label(2)
    draws = prev & (df["home_goals"] == df["away_goals"])
    df.loc[draws, "home_goals"] += 1  # no draws in the calibration season
    params = ModelParams(xi=0.0018, alpha_goals=1.0, blend_w=1.0, calibration="platt")
    with caplog.at_level("WARNING", logger="botapuestas.backtest.walkforward"):
        out = run_walkforward(df, [season_label(2), season_label(3)], params, refit_every_days=7)
    second = out[out["season"] == season_label(3)]
    x12 = second[second["market_key"].isin(KEYS_1X2)]
    ou = second[second["market_key"].isin(KEYS_OU)]
    assert np.allclose(x12["p_final"], x12["p_model"], atol=1e-9)
    assert not np.allclose(ou["p_final"], ou["p_model"], atol=1e-3)
    assert "1x2" in caplog.text and season_label(3) in caplog.text


def test_too_few_rows_falls_back_to_no_calibration(synthetic_league, caplog):
    df = make_frame(synthetic_league, seasons=4)  # 30 matches per season < MIN_CALIBRATION_ROWS
    params = ModelParams(xi=0.0018, alpha_goals=1.0, blend_w=1.0, calibration="isotonic")
    with caplog.at_level("WARNING", logger="botapuestas.backtest.walkforward"):
        out = run_walkforward(df, [season_label(2), season_label(3)], params, refit_every_days=7)
    assert np.allclose(out["p_final"], out["p_model"], atol=1e-9)
    assert "ou:2.5" in caplog.text


def _team(session, name: str) -> Team:
    team = Team(name=name)
    session.add(team)
    session.flush()
    return team


def _match(session, home: Team, away: Team, season: str, kickoff: datetime, **kw) -> Match:
    match = Match(
        competition_code=kw.pop("comp", "EPL"),
        season=season,
        kickoff_utc=kickoff,
        match_date=kickoff.date(),
        home_team_id=home.id,
        away_team_id=away.id,
        **kw,
    )
    session.add(match)
    session.flush()
    return match


def _snap(session, match: Match, bookmaker, phase, market, selection, odds, line=None) -> None:
    session.add(
        OddsSnapshot(
            match_id=match.id,
            bookmaker=bookmaker,
            phase=phase,
            market=market,
            selection=selection,
            line=line,
            odds=odds,
            captured_at=match.kickoff_utc,
        )
    )


def test_load_matches_from_db(db_session):
    ars, che, liv = (_team(db_session, n) for n in ("Arsenal", "Chelsea", "Liverpool"))
    k1 = datetime(2023, 8, 12, 14, 0, tzinfo=UTC)
    k2 = datetime(2023, 8, 19, 16, 30, tzinfo=UTC)
    m1 = _match(db_session, ars, che, "2023-2024", k1, home_goals=2, away_goals=1, home_xg=1.7)
    m2 = _match(db_session, liv, ars, "2023-2024", k2, home_goals=0, away_goals=0)
    _match(db_session, che, liv, "2022-2023", datetime(2022, 9, 1, tzinfo=UTC))  # other season
    _match(db_session, che, ars, "2023-2024", k1, comp="LALIGA")  # other competition
    _snap(db_session, m1, "pinnacle", "closing", "1x2", "home", 1.9)
    _snap(db_session, m1, "pinnacle", "pre", "1x2", "draw", 3.6)
    _snap(db_session, m1, "market_avg", "pre", "ou", "over", 1.85, line=2.5)
    _snap(db_session, m2, "pinnacle", "closing", "ou", "under", 2.05, line=2.5)
    db_session.flush()

    df = load_matches(db_session, "EPL", ["2023-2024"])

    assert list(df.columns[:10]) == [
        "match_id",
        "competition_code",
        "season",
        "kickoff_utc",
        "home",
        "away",
        "home_goals",
        "away_goals",
        "home_xg",
        "away_xg",
    ]
    assert list(df["match_id"]) == [m1.id, m2.id]
    assert list(df["home"]) == ["Arsenal", "Liverpool"]
    assert list(df["away"]) == ["Chelsea", "Arsenal"]
    assert str(df["kickoff_utc"].dt.tz) == "UTC"
    assert df["kickoff_utc"].iloc[1] == pd.Timestamp(k2)
    assert df["home_goals"].tolist() == [2, 0]
    assert df["home_xg"].iloc[0] == pytest.approx(1.7) and np.isnan(df["home_xg"].iloc[1])
    assert df["pinnacle__closing__1x2__home"].iloc[0] == pytest.approx(1.9)
    assert np.isnan(df["pinnacle__closing__1x2__home"].iloc[1])
    assert df["pinnacle__pre__1x2__draw"].iloc[0] == pytest.approx(3.6)
    assert df["market_avg__pre__ou2.5__over"].iloc[0] == pytest.approx(1.85)
    assert df["pinnacle__closing__ou2.5__under"].iloc[1] == pytest.approx(2.05)
    # canonical columns exist even with no snapshot at all
    assert df["market_avg__pre__1x2__home"].isna().all()
    assert (df["competition_code"] == "EPL").all() and (df["season"] == "2023-2024").all()


def test_load_matches_feeds_walkforward_dates_are_utc(db_session):
    """Kickoffs come back tz-aware so the UTC date drives the block split."""
    a, b = _team(db_session, "A"), _team(db_session, "B")
    _match(db_session, a, b, "2023-2024", datetime(2023, 8, 12, 23, 30, tzinfo=UTC))
    df = load_matches(db_session, "EPL", ["2023-2024"])
    assert df["kickoff_utc"].dt.date.iloc[0] == date(2023, 8, 12)
