from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import select, update
from typer.testing import CliRunner

from botapuestas import cli
from botapuestas.backtest import tune as tune_module
from botapuestas.backtest.tune import TuneGrid
from botapuestas.backtest.walkforward import load_matches
from botapuestas.db.models import Match, ModelRun, OddsSnapshot, Team
from botapuestas.ingest import pipeline
from botapuestas.ingest.footballdata import IngestStats
from botapuestas.models.markets import markets_from_lambdas

runner = CliRunner()
FIXTURES = Path(__file__).resolve().parent / "fixtures"
N_TEAMS = 6
ROUNDS = 2 * (N_TEAMS - 1)
ALL_SEASONS = ["2020-2021", "2021-2022", "2022-2023", "2023-2024", "2024-2025"]
SEASONS = ALL_SEASONS[:4]
SMALL_GRID = TuneGrid(
    xi=(0.001,), alpha_goals=(1.0, 0.6), blend_w=(0.5, 1.0), calibration=("none", "platt")
)
BOOKS = [("pinnacle", "pre", 0.03), ("pinnacle", "closing", 0.025), ("market_avg", "pre", 0.07)]
SELECTIONS = [
    ("1x2", None, "home", "1x2:home"),
    ("1x2", None, "draw", "1x2:draw"),
    ("1x2", None, "away", "1x2:away"),
    ("ou", 2.5, "over", "ou:2.5:over"),
    ("ou", 2.5, "under", "ou:2.5:under"),
]


@pytest.fixture
def use_db(db_session, monkeypatch):
    @contextmanager
    def fake_session():
        yield db_session
        db_session.commit()

    monkeypatch.setattr(cli, "_session", fake_session)
    return db_session


def seed_league(session, synthetic_league, comp="EPL", n_teams=N_TEAMS, n_seasons=4):
    """Synthetic seasons with Pinnacle/market odds derived from the true lambdas."""
    df = synthetic_league(seed=7, n_teams=n_teams, seasons=n_seasons)
    teams = {}
    for name in sorted(set(df["home"]) | set(df["away"])):
        team = Team(name=f"{comp}-{name}")
        session.add(team)
        teams[name] = team
    session.flush()
    rng = np.random.default_rng(11)
    for row in df.itertuples():
        kickoff = row.kickoff_utc.to_pydatetime()
        match = Match(
            competition_code=comp,
            season=ALL_SEASONS[(row.round - 1) // (2 * (n_teams - 1))],
            kickoff_utc=kickoff,
            match_date=kickoff.date(),
            home_team_id=teams[row.home].id,
            away_team_id=teams[row.away].id,
            home_goals=row.home_goals,
            away_goals=row.away_goals,
            home_xg=row.home_xg,
            away_xg=row.away_xg,
            status="finished",
        )
        session.add(match)
        session.flush()
        fair = markets_from_lambdas(row.true_lh, row.true_la, 0.0)
        for book, phase, margin in BOOKS:
            for market, line, selection, key in SELECTIONS:
                p = min(max(fair[key].win * rng.uniform(0.95, 1.05), 0.02), 0.95)
                session.add(
                    OddsSnapshot(
                        match_id=match.id,
                        bookmaker=book,
                        phase=phase,
                        market=market,
                        selection=selection,
                        line=line,
                        odds=round(1 / (p * (1 + margin)), 3),
                        captured_at=kickoff - timedelta(hours=1),
                    )
                )
    session.flush()


def test_parse_seasons_range_list_and_mixed():
    assert cli.parse_seasons("2019-2020:2021-2022") == ["2019-2020", "2020-2021", "2021-2022"]
    assert cli.parse_seasons("2023-2024,2025-2026") == ["2023-2024", "2025-2026"]
    assert cli.parse_seasons("2023-2024:2024-2025,2024-2025") == ["2023-2024", "2024-2025"]
    for bad in ("2023", "2023-2025", "a-b", "2020-2021:2021-2022:2022-2023", ""):
        with pytest.raises(ValueError):
            cli.parse_seasons(bad)


def test_parse_competitions():
    assert cli.parse_competitions("TOP5") == ["EPL", "LALIGA", "SERIEA", "BUNDESLIGA", "LIGUE1"]
    assert cli.parse_competitions("epl,LALIGA") == ["EPL", "LALIGA"]
    with pytest.raises(ValueError, match="sin fuente de datos todavía"):
        cli.parse_competitions("UCL")
    with pytest.raises(ValueError, match="desconocida"):
        cli.parse_competitions("XXX")


def test_ingest_history_top5_calls_ingestion_ten_times(use_db, monkeypatch):
    calls = []

    def fake_ingest_season(session, comp, season, **kwargs):
        calls.append((comp, season))
        return pipeline.SeasonResult(comp, season, IngestStats(380, 3000, 5))

    monkeypatch.setattr(pipeline, "ingest_season", fake_ingest_season)
    result = runner.invoke(
        cli.app, ["ingest-history", "--competitions", "TOP5", "--seasons", "2023-2024:2024-2025"]
    )
    assert result.exit_code == 0, result.output
    assert len(calls) == 10
    assert ("LIGUE1", "2024-2025") in calls
    assert "EPL 2023-2024" in result.output


def test_ingest_history_without_source_fails(use_db, monkeypatch):
    monkeypatch.setattr(pipeline, "ingest_season", lambda *a, **k: pytest.fail("no debe ingerir"))
    result = runner.invoke(
        cli.app, ["ingest-history", "--competitions", "UCL", "--seasons", "2023-2024"]
    )
    assert result.exit_code != 0
    assert "sin fuente de datos todavía (ver Fase 0)" in result.output


def test_ingest_season_caches_and_throttles(db_session, monkeypatch, tmp_path):
    monkeypatch.setattr(
        "botapuestas.ingest.cache.get_settings", lambda: SimpleNamespace(cache_dir=tmp_path)
    )
    fd_df = pd.read_parquet(FIXTURES / "fd_epl_2324_sample.parquet")
    us_df = pd.read_parquet(FIXTURES / "us_epl_2324_sample.parquet")
    fetched = []

    def fetch_fd(comp, season):
        fetched.append(("fd", season))
        return fd_df

    def fetch_us(comp, season):
        fetched.append(("us", season))
        return us_df

    sleeps = []
    throttle = pipeline.Throttle(sleeps.append)
    for season in ("2023-2024", "2024-2025", "2023-2024"):  # last one is served from cache
        res = pipeline.ingest_season(
            db_session, "EPL", season, throttle=throttle, fetch_fd=fetch_fd, fetch_us=fetch_us
        )
        assert res.fd.matches_upserted == 30
    assert fetched == [
        ("fd", "2023-2024"),
        ("us", "2023-2024"),
        ("fd", "2024-2025"),
        ("us", "2024-2025"),
    ]
    assert sleeps == [2.0, 2.0]  # one per site, only before the second live download


def test_tune_caches_raw_predictions(db_session, synthetic_league, monkeypatch):
    seed_league(db_session, synthetic_league)
    matches = load_matches(db_session, "EPL", SEASONS)
    n_fits = []
    original = tune_module.predict_raw

    def counting(*args, **kwargs):
        n_fits.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(tune_module, "predict_raw", counting)
    result = tune_module.tune(matches, SEASONS[-1], SMALL_GRID)
    assert len(n_fits) == result.n_fits == 2  # xi x alpha only
    assert len(result.results) == 2 * 2 * 2
    assert result.best_metrics["ll_1x2"] == min(ll for _, ll in result.results if ll == ll)


def test_tune_then_backtest_end_to_end(use_db, synthetic_league, monkeypatch, tmp_path):
    seed_league(use_db, synthetic_league, n_seasons=5)
    monkeypatch.setattr(tune_module, "DEFAULT_GRID", SMALL_GRID)
    reports = tmp_path / "reports"
    backtest_args = [
        "backtest",
        "--competitions",
        "EPL",
        "--seasons",
        ALL_SEASONS[-1],
        "--reports-dir",
        str(reports),
    ]

    fail = runner.invoke(cli.app, backtest_args)  # no tune yet -> clear error
    assert fail.exit_code != 0
    assert "ejecuta primero tune" in fail.output

    for _ in range(2):  # the second run must unselect the first
        res = runner.invoke(cli.app, ["tune", "--competition", "EPL", "--val-season", SEASONS[-1]])
        assert res.exit_code == 0, res.output
    in_sample = runner.invoke(cli.app, [*backtest_args[:4], SEASONS[-1], *backtest_args[5:]])
    assert in_sample.exit_code != 0
    assert "se usó o es anterior a la de ajuste" in in_sample.output
    runs = use_db.scalars(
        select(ModelRun).where(ModelRun.kind == "tune").order_by(ModelRun.id)
    ).all()
    assert [r.selected for r in runs] == [False, True]
    assert runs[-1].competition_code == "EPL"
    assert set(runs[-1].params) == {"xi", "alpha_goals", "blend_w", "calibration"}
    assert runs[-1].metrics["ll_1x2"] > 0

    res = runner.invoke(cli.app, backtest_args)
    assert res.exit_code == 0, res.output
    run = use_db.scalars(select(ModelRun).where(ModelRun.kind == "backtest")).one()
    assert run.params == runs[-1].params
    assert {r["market_family"] for r in run.metrics["summary"]} == {"1x2", "ou:2.5"}
    files = list(reports.glob("backtest-*.md"))
    assert len(files) == 1
    assert "Informe de backtest" in files[0].read_text(encoding="utf-8")


def _overconfident(raw, power=2.5):
    """Sharpen every family's raw probabilities (p**power, renormalised) in all seasons."""
    from botapuestas.backtest.walkforward import RawPredictions

    def sharpen(p):
        out = p.copy()
        for sl in (slice(0, 3), slice(3, 5)):
            q = p[:, sl] ** power
            out[:, sl] = q / q.sum(axis=1, keepdims=True)
        return out

    return RawPredictions([(s, rows, sharpen(p), won) for s, rows, p, won in raw.seasons])


def test_tune_calibration_can_beat_none_and_scores_only_val(
    db_session, synthetic_league, monkeypatch
):
    seed_league(db_session, synthetic_league, n_teams=10)  # 90 matches/season (>= 50 to calibrate)
    matches = load_matches(db_session, "EPL", SEASONS)
    original = tune_module.predict_raw
    monkeypatch.setattr(
        tune_module, "predict_raw", lambda *a, **k: _overconfident(original(*a, **k))
    )
    scored = []
    original_sim = tune_module.simulate_value_bets

    def spy(preds, *a, **k):
        scored.append(set(preds["season"]))
        return original_sim(preds, *a, **k)

    monkeypatch.setattr(tune_module, "simulate_value_bets", spy)
    grid = TuneGrid(
        xi=(0.001,), alpha_goals=(1.0,), blend_w=(1.0,), calibration=("none", "platt", "isotonic")
    )
    result = tune_module.tune(matches, SEASONS[-1], grid)
    ll = {p.calibration: v for p, v in result.results}
    assert min(ll["platt"], ll["isotonic"]) < ll["none"]
    assert result.best_params.calibration != "none"
    assert scored and all(s == {SEASONS[-1]} for s in scored)


def test_tune_without_enough_warmup_fails_in_spanish(db_session, synthetic_league):
    seed_league(db_session, synthetic_league)
    matches = load_matches(db_session, "EPL", SEASONS[1:])  # only 1 season before val-1
    with pytest.raises(ValueError, match="no se puede ajustar"):
        tune_module.tune(matches, SEASONS[-1], SMALL_GRID)


def _insert_tuned(session, calibration, val_season=SEASONS[0]):
    session.add(
        ModelRun(
            kind="tune",
            competition_code="EPL",
            params={"xi": 0.001, "alpha_goals": 1.0, "blend_w": 0.5, "calibration": calibration},
            metrics={"ll_1x2": 1.0, "val_season": val_season},
            selected=True,
        )
    )
    session.flush()


@pytest.mark.parametrize("calibration, applied", [("platt", True), ("none", False)])
def test_backtest_applies_tuned_calibration_and_reports_only_requested_season(
    use_db, synthetic_league, monkeypatch, tmp_path, calibration, applied
):
    from botapuestas.backtest import walkforward

    seed_league(use_db, synthetic_league)
    _insert_tuned(use_db, calibration)
    calibrated = []
    original_cal = walkforward.calibrate_group
    monkeypatch.setattr(
        walkforward,
        "calibrate_group",
        lambda *a, **k: (calibrated.append(1), original_cal(*a, **k))[1],
    )
    scored = []
    original_sim = cli.simulate_value_bets

    def spy(preds, *a, **k):
        scored.append(set(preds["season"]))
        return original_sim(preds, *a, **k)

    monkeypatch.setattr(cli, "simulate_value_bets", spy)
    res = runner.invoke(
        cli.app,
        [
            "backtest",
            "--competitions",
            "EPL",
            "--seasons",
            SEASONS[-1],
            "--reports-dir",
            str(tmp_path),
        ],
    )
    assert res.exit_code == 0, res.output
    assert scored == [{SEASONS[-1]}]
    assert bool(calibrated) is applied
    run = use_db.scalars(select(ModelRun).where(ModelRun.kind == "backtest")).one()
    assert run.metrics["calibration_applied"] is applied
    report = next(tmp_path.glob("backtest-*.md")).read_text(encoding="utf-8")
    assert f"calibración aplicada: {'sí' if applied else 'no'}" in report


def test_backtest_calibration_without_prior_season_fails_in_spanish(
    use_db, synthetic_league, tmp_path
):
    seed_league(use_db, synthetic_league)
    _insert_tuned(use_db, "platt")
    res = runner.invoke(
        cli.app,
        [
            "backtest",
            "--competitions",
            "EPL",
            "--seasons",
            SEASONS[1],  # val-1 has no 2 warmup
            "--reports-dir",
            str(tmp_path),
        ],
    )
    assert res.exit_code != 0
    assert "calibración" in res.output


def test_ingest_history_reports_raw_teams_and_fails_after_finishing(use_db, monkeypatch):
    calls = []

    def fake_ingest_season(session, comp, season, **kwargs):
        calls.append((comp, season))
        raw = ["Inter"] if comp == "SERIEA" else []
        return pipeline.SeasonResult(comp, season, IngestStats(380, 3000, 5, teams_created_raw=raw))

    monkeypatch.setattr(pipeline, "ingest_season", fake_ingest_season)
    result = runner.invoke(
        cli.app, ["ingest-history", "--competitions", "SERIEA,LIGUE1", "--seasons", "2023-2024"]
    )
    assert calls == [("SERIEA", "2023-2024"), ("LIGUE1", "2023-2024")]
    assert result.exit_code != 0
    assert "LIGUE1 2023-2024" in result.output
    assert "Inter" in result.output
    assert "team_aliases.json" in result.output


def _backtest(tmp_path, seasons):
    return runner.invoke(
        cli.app,
        ["backtest", "--competitions", "EPL", "--seasons", seasons, "--reports-dir", str(tmp_path)],
    )


@pytest.mark.parametrize("season", [SEASONS[1], SEASONS[2]])
def test_backtest_rejects_seasons_not_after_val_season(use_db, synthetic_league, tmp_path, season):
    seed_league(use_db, synthetic_league)
    _insert_tuned(use_db, "none", val_season=SEASONS[2])
    res = _backtest(tmp_path, f"{season},{SEASONS[3]}")
    assert res.exit_code != 0
    assert f"la temporada {season} se usó o es anterior a la de ajuste" in res.output
    assert f"posteriores a {SEASONS[2]}" in res.output
    assert not list(tmp_path.glob("backtest-*.md"))


def test_backtest_without_val_season_in_tune_run_fails(use_db, synthetic_league, tmp_path):
    seed_league(use_db, synthetic_league)
    _insert_tuned(use_db, "none", val_season=None)
    res = _backtest(tmp_path, SEASONS[3])
    assert res.exit_code != 0
    assert "tune" in res.output


@pytest.mark.parametrize(
    "seasons, forced, expected, n_oos",
    [
        (SEASONS[3], "validado", "en_prueba", 1),
        (f"{SEASONS[2]},{SEASONS[3]}", "validado", "validado", 2),
        (SEASONS[3], "pausado", "pausado", 1),
    ],
)
def test_backtest_status_needs_two_out_of_sample_seasons(
    use_db, synthetic_league, monkeypatch, tmp_path, seasons, forced, expected, n_oos
):
    seed_league(use_db, synthetic_league)
    _insert_tuned(use_db, "none", val_season=SEASONS[1])
    original_sim = cli.simulate_value_bets

    def forced_status(preds, *a, **k):
        result = original_sim(preds, *a, **k)
        result.summary["status"] = forced
        return result

    monkeypatch.setattr(cli, "simulate_value_bets", forced_status)
    res = _backtest(tmp_path, seasons)
    assert res.exit_code == 0, res.output
    run = use_db.scalars(select(ModelRun).where(ModelRun.kind == "backtest")).one()
    assert {r["status"] for r in run.metrics["summary"]} == {expected}
    assert run.metrics["oos_seasons"] == n_oos
    report = next(tmp_path.glob("backtest-*.md")).read_text(encoding="utf-8")
    assert f"temporadas fuera de muestra: {n_oos}" in report
    assert f"| {expected} |" in report


def test_ingest_history_lists_seasons_without_xg_and_exits_zero(use_db, monkeypatch):
    def fake_ingest_season(session, comp, season, **kwargs):
        error = "Expecting value: line 1 column 1 (char 0)" if season == "2023-2024" else None
        return pipeline.SeasonResult(comp, season, IngestStats(380, 3000, 5), xg_error=error)

    monkeypatch.setattr(pipeline, "ingest_season", fake_ingest_season)
    result = runner.invoke(
        cli.app,
        ["ingest-history", "--competitions", "EPL,LIGUE1", "--seasons", "2023-2024:2024-2025"],
    )
    assert result.exit_code == 0, result.output
    assert "Temporadas sin xG (Understat no disponible): EPL 2023-2024, LIGUE1 2023-2024" in (
        result.output
    )
    assert "EPL 2024-2025" in result.output


def test_tune_and_backtest_work_goals_only_when_no_xg(
    use_db, synthetic_league, monkeypatch, tmp_path
):
    # Understat broken (real run): every match has NULL xG; alpha_goals < 1 must fall back.
    seed_league(use_db, synthetic_league, n_seasons=5)
    use_db.execute(update(Match).values(home_xg=None, away_xg=None))
    monkeypatch.setattr(tune_module, "DEFAULT_GRID", SMALL_GRID)

    matches = load_matches(use_db, "EPL", ALL_SEASONS)
    assert matches["home_xg"].isna().all()
    result = tune_module.tune(matches, SEASONS[-1], SMALL_GRID)
    by_params = {(p.alpha_goals, p.blend_w, p.calibration): ll for p, ll in result.results}
    for (alpha, blend_w, calibration), ll in by_params.items():
        if alpha < 1.0:  # identical to goals-only: XgModel never fitted
            assert ll == pytest.approx(by_params[(1.0, blend_w, calibration)])
    assert result.best_metrics["ll_1x2"] > 0

    res = runner.invoke(cli.app, ["tune", "--competition", "EPL", "--val-season", SEASONS[-1]])
    assert res.exit_code == 0, res.output
    res = runner.invoke(
        cli.app,
        [
            "backtest",
            "--competitions",
            "EPL",
            "--seasons",
            ALL_SEASONS[-1],
            "--reports-dir",
            str(tmp_path),
        ],
    )
    assert res.exit_code == 0, res.output


@pytest.mark.parametrize("blend_w, expected", [(0.0, True), (0.5, True), (1.0, False)])
def test_backtest_passes_require_market_by_blend_w(
    use_db, synthetic_league, monkeypatch, tmp_path, blend_w, expected
):
    seed_league(use_db, synthetic_league)
    use_db.add(
        ModelRun(
            kind="tune",
            competition_code="EPL",
            params={"xi": 0.001, "alpha_goals": 1.0, "blend_w": blend_w, "calibration": "none"},
            metrics={"ll_1x2": 1.0, "val_season": SEASONS[0]},
            selected=True,
        )
    )
    use_db.flush()
    seen = []
    original_sim = cli.simulate_value_bets

    def spy(preds, *a, **k):
        seen.append(k.get("require_market"))
        return original_sim(preds, *a, **k)

    monkeypatch.setattr(cli, "simulate_value_bets", spy)
    res = runner.invoke(
        cli.app,
        [
            "backtest",
            "--competitions",
            "EPL",
            "--seasons",
            SEASONS[-1],
            "--reports-dir",
            str(tmp_path),
        ],
    )
    assert res.exit_code == 0, res.output
    assert seen == [expected]
