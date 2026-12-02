"""Fixtures compartidos de pytest."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from botapuestas.config import get_settings
from botapuestas.db.session import ensure_disposable_test_database

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def db_engine():
    settings = get_settings()
    url = settings.test_database_url
    try:
        ensure_disposable_test_database(url, settings.database_url)
    except ValueError as exc:
        pytest.exit(str(exc), returncode=2)
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["sqlalchemy_url"] = url
    command.upgrade(cfg, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(db_engine):
    conn = db_engine.connect()
    trans = conn.begin()
    session = Session(bind=conn, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        trans.rollback()
        conn.close()


LEAGUE_START = datetime(2023, 8, 12, 15, 0, tzinfo=UTC)


def make_synthetic_league(seed: int = 7, n_teams: int = 10, seasons: int = 2) -> pd.DataFrame:
    """Double round-robin league with known strengths, one round per week.

    Team "Fuerte" has high attack / low concession, "Debil" the opposite. Goals are
    Poisson(true lambda); xG is Gamma with mean = true lambda. True parameters are in
    ``df.attrs["true"]`` (attack, defence, home_adv) and the round number in ``round``.
    """
    rng = np.random.default_rng(seed)
    teams = ["Fuerte", "Debil"] + [f"Eq{i:02d}" for i in range(3, n_teams + 1)]
    attack = {t: float(rng.normal(0.0, 0.15)) for t in teams}
    defence = {t: float(rng.normal(0.0, 0.15)) for t in teams}  # higher = concedes more
    attack["Fuerte"], defence["Fuerte"] = 0.5, -0.3
    attack["Debil"], defence["Debil"] = -0.5, 0.3
    home_adv, base = 0.25, 0.25

    # Circle method: n-1 rounds of pairings, then the mirrored second half.
    order = list(teams)
    first_half = []
    for _ in range(n_teams - 1):
        first_half.append([(order[i], order[n_teams - 1 - i]) for i in range(n_teams // 2)])
        order = [order[0], order[-1], *order[1:-1]]
    second_half = [[(a, h) for h, a in rnd] for rnd in first_half]
    rounds = first_half + second_half

    rows = []
    week = 0
    for _ in range(seasons):
        for rnd in rounds:
            kickoff = LEAGUE_START + timedelta(weeks=week)
            for h, a in rnd:
                lh = float(np.exp(base + home_adv + attack[h] - defence[a]))
                la = float(np.exp(base + attack[a] - defence[h]))
                rows.append(
                    {
                        "kickoff_utc": kickoff,
                        "round": week + 1,
                        "home": h,
                        "away": a,
                        "home_goals": int(rng.poisson(lh)),
                        "away_goals": int(rng.poisson(la)),
                        "home_xg": float(rng.gamma(5.0, lh / 5.0)),
                        "away_xg": float(rng.gamma(5.0, la / 5.0)),
                        "true_lh": lh,
                        "true_la": la,
                    }
                )
            week += 1
    df = pd.DataFrame(rows)
    df["kickoff_utc"] = pd.to_datetime(df["kickoff_utc"], utc=True)
    df.attrs["true"] = {"attack": attack, "defence": defence, "home_adv": home_adv, "base": base}
    return df


@pytest.fixture(scope="session")
def synthetic_league():
    """Factory: ``synthetic_league(seed=7, n_teams=10, seasons=2) -> DataFrame``."""
    return make_synthetic_league
