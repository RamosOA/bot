from datetime import timedelta
from pathlib import Path

import pandas as pd
from sqlalchemy import func, select

from botapuestas.config import get_settings
from botapuestas.db.models import Match, OddsSnapshot, Team, TeamAlias
from botapuestas.ingest.cache import cached
from botapuestas.ingest.footballdata import FD_ODDS_COLUMNS, upsert_fd_season

SAMPLE = Path(__file__).resolve().parent.parent / "fixtures" / "fd_epl_2324_sample.parquet"


def _df() -> pd.DataFrame:
    return pd.read_parquet(SAMPLE)


def test_upsert_counts_and_nan_skips(db_session):
    stats = upsert_fd_season(db_session, _df(), "EPL", "2023-2024")
    assert stats.matches_upserted == 30
    assert stats.odds_skipped_nan == 2
    assert stats.odds_upserted > 0


def test_upsert_is_idempotent(db_session):
    first = upsert_fd_season(db_session, _df(), "EPL", "2023-2024")
    n_odds = db_session.scalar(select(func.count()).select_from(OddsSnapshot))
    second = upsert_fd_season(db_session, _df(), "EPL", "2023-2024")
    assert db_session.scalar(select(func.count()).select_from(Match)) == 30
    assert db_session.scalar(select(func.count()).select_from(OddsSnapshot)) == n_odds
    assert second == first


def test_first_match_has_pinnacle_closing_home_odds(db_session):
    df = _df()
    upsert_fd_season(db_session, df, "EPL", "2023-2024")
    first = df.iloc[0]
    match = db_session.scalars(select(Match).order_by(Match.kickoff_utc)).first()
    assert match.match_date == match.kickoff_utc.date()
    snap = db_session.scalar(
        select(OddsSnapshot).where(
            OddsSnapshot.match_id == match.id,
            OddsSnapshot.bookmaker == "pinnacle",
            OddsSnapshot.phase == "closing",
            OddsSnapshot.market == "1x2",
            OddsSnapshot.selection == "home",
        )
    )
    assert snap is not None
    assert snap.odds == float(first["psch"])
    assert snap.line is None
    assert snap.captured_at == match.kickoff_utc


def test_kickoff_is_uk_local_converted_to_utc(db_session):
    df = _df()
    upsert_fd_season(db_session, df, "EPL", "2023-2024")
    match = db_session.scalars(select(Match).order_by(Match.kickoff_utc)).first()
    local = pd.Timestamp(df.iloc[0]["datetime"])  # BST in August: UTC = local - 1h
    assert match.kickoff_utc.replace(tzinfo=None) == (local - pd.Timedelta(hours=1)).to_pydatetime()


def test_missing_time_defaults_to_1500_local(db_session):
    df = _df().head(1).copy()
    df["datetime"] = pd.NaT
    upsert_fd_season(db_session, df, "EPL", "2023-2024")
    match = db_session.scalars(select(Match)).one()
    assert match.kickoff_utc.hour == 14  # 15:00 BST


def test_odds_columns_cover_expected_keys():
    assert ("pinnacle", "closing", "1x2", "home") in FD_ODDS_COLUMNS
    assert ("pinnacle", "closing", "ou", "over") in FD_ODDS_COLUMNS
    assert {k[0] for k in FD_ODDS_COLUMNS} == {"pinnacle", "market_avg", "market_max"}


def test_cached_calls_fetch_once(tmp_path, monkeypatch):
    monkeypatch.setenv("CACHE_DIR", str(tmp_path))
    get_settings.cache_clear()
    calls = []

    def fetch():
        calls.append(1)
        return pd.DataFrame({"a": [1, 2]})

    try:
        a = cached("k", fetch, timedelta(hours=1))
        b = cached("k", fetch, timedelta(hours=1))
    finally:
        get_settings.cache_clear()
    assert len(calls) == 1
    assert a.equals(b)


def test_missing_mapped_column_is_reported(db_session, caplog):
    df = _df().drop(columns=["pc>2.5"])
    with caplog.at_level("WARNING", logger="botapuestas.ingest.footballdata"):
        stats = upsert_fd_season(db_session, df, "EPL", "2023-2024")
    assert stats.columns_missing == ["pc>2.5"]
    assert "pc>2.5" in caplog.text
    assert stats.matches_upserted == 30


def test_no_missing_columns_by_default(db_session):
    assert upsert_fd_season(db_session, _df(), "EPL", "2023-2024").columns_missing == []


def _rows(rows: list[tuple[str, str, str, int, int]], **extra) -> pd.DataFrame:
    """Minimal football-data frame: (date, home, away, home_goals, away_goals)."""
    df = pd.DataFrame(
        [
            {
                "datetime": pd.Timestamp(f"{d} 20:00"),
                "date": pd.Timestamp(d),
                "team_home": h,
                "team_away": a,
                "goals_home": hg,
                "goals_away": ag,
            }
            for d, h, a, hg, ag in rows
        ]
    )
    for col, values in extra.items():
        df[col] = values
    return df


def _team_name(session, team_id: int) -> str:
    return session.scalar(select(Team.name).where(Team.id == team_id))


def test_promoted_team_not_fuzzy_merged_into_known_club(db_session):
    # PSG is already known in LIGUE1; "Paris FC" arrives the next season as a promoted team.
    upsert_fd_season(
        db_session, _rows([("2024-08-16", "Paris SG", "Lyon", 2, 0)]), "LIGUE1", "2024-2025"
    )
    stats = upsert_fd_season(
        db_session,
        _rows(
            [
                ("2025-08-16", "Paris FC", "Lyon", 1, 1),
                ("2025-08-23", "Paris SG", "Paris FC", 3, 1),
            ]
        ),
        "LIGUE1",
        "2025-2026",
    )
    assert stats.matches_upserted == 2
    paris_fc = db_session.scalar(
        select(TeamAlias.team_id).where(
            TeamAlias.source == "footballdata", TeamAlias.alias == "Paris FC"
        )
    )
    assert _team_name(db_session, paris_fc) == "Paris FC"
    derby = db_session.scalars(select(Match).where(Match.season == "2025-2026")).all()
    assert all(m.home_team_id != m.away_team_id for m in derby)
    names = {
        (_team_name(db_session, m.home_team_id), _team_name(db_session, m.away_team_id))
        for m in derby
    }
    assert ("Paris Saint-Germain", "Paris FC") in names


def test_row_with_same_home_and_away_team_is_skipped(db_session, caplog):
    df = _rows([("2025-08-16", "Paris SG", "PSG", 1, 1), ("2025-08-17", "Lyon", "Paris SG", 0, 1)])
    with caplog.at_level("ERROR", logger="botapuestas.ingest.footballdata"):
        stats = upsert_fd_season(db_session, df, "LIGUE1", "2025-2026")
    assert stats.rows_skipped_same_team == 1
    assert stats.matches_upserted == 1
    assert db_session.scalar(select(func.count()).select_from(Match)) == 1
    assert "Paris SG" in caplog.text


def test_non_numeric_or_invalid_odds_cells_are_skipped(db_session):
    df = _rows(
        [("2025-08-16", "Lyon", "Nantes", 1, 0), ("2025-08-17", "Nantes", "Lyon", 0, 2)],
        psh=[" ", 2.1],
        psd=["n/a", 1.0],
        psa=[3.4, 3.2],
    )
    stats = upsert_fd_season(db_session, df, "LIGUE1", "2025-2026")
    assert stats.matches_upserted == 2
    assert stats.odds_upserted == 3
    assert stats.odds_skipped_invalid == 3
    stored = db_session.scalars(select(OddsSnapshot.odds)).all()
    assert sorted(stored) == [2.1, 3.2, 3.4]


def test_teams_stored_without_seed_canonical_are_reported(db_session):
    df = _rows(
        [
            ("2025-08-16", "Pro Vercelli", "Lazio", 1, 0),
            ("2025-08-23", "Lazio", "Pro Vercelli", 0, 0),
        ]
    )
    stats = upsert_fd_season(db_session, df, "SERIEA", "2025-2026")
    assert stats.teams_created_raw == ["Pro Vercelli"]
    assert db_session.scalar(select(func.count()).where(Team.name == "Pro Vercelli")) == 1


def test_raw_teams_are_reported_again_on_rerun(db_session):
    df = _rows([("2025-08-16", "Pro Vercelli", "Lazio", 1, 0)])
    first = upsert_fd_season(db_session, df, "SERIEA", "2025-2026")
    second = upsert_fd_season(db_session, df, "SERIEA", "2025-2026")
    assert first.teams_created_raw == second.teams_created_raw == ["Pro Vercelli"]
