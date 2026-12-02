import logging
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import select

from botapuestas.core.matching import TeamMatcher
from botapuestas.db.models import Match, Team, TeamAlias
from botapuestas.ingest.footballdata import upsert_fd_season
from botapuestas.ingest.understat import XgStats, attach_xg

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
UNMAPPED_ROW = 7


def _fd() -> pd.DataFrame:
    return pd.read_parquet(FIXTURES / "fd_epl_2324_sample.parquet")


def _us() -> pd.DataFrame:
    return pd.read_parquet(FIXTURES / "us_epl_2324_sample.parquet")


@pytest.fixture
def seeded(db_session):
    upsert_fd_season(db_session, _fd(), "EPL", "2023-2024")
    return db_session


def _xg_of(session, us_row) -> tuple[float | None, float | None]:
    kickoff = pd.Timestamp(us_row["datetime"]).date()
    home_id = session.scalar(
        select(TeamAlias.team_id).where(
            TeamAlias.source == "understat", TeamAlias.alias == us_row["team_home"]
        )
    )
    away_id = session.scalar(
        select(TeamAlias.team_id).where(
            TeamAlias.source == "understat", TeamAlias.alias == us_row["team_away"]
        )
    )
    matches = session.scalars(
        select(Match).where(Match.home_team_id == home_id, Match.away_team_id == away_id)
    ).all()
    m = min(matches, key=lambda m: abs((m.match_date - kickoff).days))
    return m.home_xg, m.away_xg


def test_attach_counts_and_unmatched(seeded, caplog):
    with caplog.at_level(logging.WARNING):
        stats = attach_xg(seeded, _us(), "EPL", "2023-2024", TeamMatcher.from_seed())
    assert isinstance(stats, XgStats)
    assert stats.attached == 29
    assert len(stats.unmatched) == 1
    raw = _us().iloc[UNMAPPED_ROW]["team_home"]
    assert raw in stats.unmatched[0]
    assert raw in caplog.text


def test_known_match_has_sample_xg(seeded):
    us = _us()
    attach_xg(seeded, us, "EPL", "2023-2024", TeamMatcher.from_seed())
    row = us.iloc[0]
    home_xg, away_xg = _xg_of(seeded, row)
    assert home_xg == pytest.approx(row["xg_home"], abs=1e-6)
    assert away_xg == pytest.approx(row["xg_away"], abs=1e-6)


def test_one_day_off_match_is_attached(seeded):
    us = _us()
    attach_xg(seeded, us, "EPL", "2023-2024", TeamMatcher.from_seed())
    row = us.iloc[4]  # Understat date shifted +1 day vs football-data
    home_xg, _ = _xg_of(seeded, row)
    assert home_xg == pytest.approx(row["xg_home"], abs=1e-6)


def test_each_xg_attached_to_distinct_match_and_alias_recorded(seeded):
    attach_xg(seeded, _us(), "EPL", "2023-2024", TeamMatcher.from_seed())
    with_xg = seeded.scalars(select(Match).where(Match.home_xg.is_not(None))).all()
    assert len(with_xg) == 29
    alias = seeded.scalar(
        select(Team.name)
        .join(TeamAlias, TeamAlias.team_id == Team.id)
        .where(TeamAlias.source == "understat", TeamAlias.alias == "Manchester United")
    )
    assert alias == "Manchester United"


def test_attach_is_idempotent(seeded):
    first = attach_xg(seeded, _us(), "EPL", "2023-2024", TeamMatcher.from_seed())
    second = attach_xg(seeded, _us(), "EPL", "2023-2024", TeamMatcher.from_seed())
    assert second == first


def test_null_xg_rows_are_skipped_not_written(seeded):
    us = _us()
    us["xg_home"] = us["xg_home"].astype(object)
    us.loc[0, "xg_home"] = None
    us.loc[1, "xg_away"] = float("nan")
    stats = attach_xg(seeded, us, "EPL", "2023-2024", TeamMatcher.from_seed())
    assert stats.skipped_no_xg == 2
    assert stats.attached == 27
    assert len(stats.unmatched) == 1
    assert seeded.scalars(select(Match).where(Match.home_xg.is_not(None))).all().__len__() == 27
    assert seeded.scalars(select(Match).where(Match.away_xg.is_not(None))).all().__len__() == 27


def test_understat_name_of_other_seed_club_not_fuzzy_merged(db_session):
    # Season teams are PSG and Lyon; an Understat "Paris FC" row must not resolve to PSG.
    fd = pd.DataFrame(
        [
            {
                "datetime": pd.Timestamp("2025-08-16 20:00"),
                "date": pd.Timestamp("2025-08-16"),
                "team_home": "Paris SG",
                "team_away": "Lyon",
                "goals_home": 1,
                "goals_away": 0,
            }
        ]
    )
    upsert_fd_season(db_session, fd, "LIGUE1", "2025-2026")
    us = pd.DataFrame(
        [
            {
                "datetime": pd.Timestamp("2025-08-16 19:00"),
                "team_home": "Paris FC",
                "team_away": "Lyon",
                "xg_home": 1.2,
                "xg_away": 0.4,
            }
        ]
    )
    stats = attach_xg(db_session, us, "LIGUE1", "2025-2026", TeamMatcher.from_seed())
    assert stats.attached == 0
    assert len(stats.unmatched) == 1
    alias = db_session.scalar(
        select(TeamAlias.team_id).where(
            TeamAlias.source == "understat", TeamAlias.alias == "Paris FC"
        )
    )
    assert alias is None
