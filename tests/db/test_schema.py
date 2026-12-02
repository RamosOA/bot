from datetime import UTC, date, datetime

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from botapuestas.core.competitions import COMPETITIONS, TOP5
from botapuestas.db.models import Match, OddsSnapshot, Team

KICKOFF = datetime(2025, 8, 16, 14, 0, tzinfo=UTC)


def _teams(session):
    home, away = Team(name="Arsenal"), Team(name="Chelsea")
    session.add_all([home, away])
    session.flush()
    return home, away


def _match(home, away):
    return Match(
        competition_code="EPL",
        season="2025-26",
        kickoff_utc=KICKOFF,
        match_date=date(2025, 8, 16),
        home_team_id=home.id,
        away_team_id=away.id,
        status="scheduled",
    )


def _odds(match_id, **kw):
    base = dict(
        match_id=match_id,
        bookmaker="pinnacle",
        phase="pre",
        market="1x2",
        selection="home",
        line=None,
        odds=2.0,
        captured_at=KICKOFF,
    )
    base.update(kw)
    return OddsSnapshot(**base)


def test_competitions_registry():
    assert TOP5 == ["EPL", "LALIGA", "SERIEA", "BUNDESLIGA", "LIGUE1"]
    assert COMPETITIONS["EPL"].understat_name == "ENG Premier League"
    assert COMPETITIONS["UCL"].footballdata_name is None
    assert set(TOP5) | {"UCL", "COLPRIMERA", "LIBERTADORES"} == set(COMPETITIONS)


def test_upgrade_creates_tables(db_session):
    names = set(inspect(db_session.get_bind()).get_table_names())
    assert {"team", "team_alias", "match", "odds_snapshot", "model_run"} <= names


def test_match_unique(db_session):
    home, away = _teams(db_session)
    db_session.add(_match(home, away))
    db_session.flush()
    db_session.add(_match(home, away))
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_odds_unique_allows_distinct_lines(db_session):
    home, away = _teams(db_session)
    match = _match(home, away)
    db_session.add(match)
    db_session.flush()
    db_session.add_all(
        [
            _odds(match.id, market="ah", selection="home", line=-0.5),
            _odds(match.id, market="ah", selection="home", line=0.5),
        ]
    )
    db_session.flush()


def test_odds_unique_null_line_collides(db_session):
    home, away = _teams(db_session)
    match = _match(home, away)
    db_session.add(match)
    db_session.flush()
    db_session.add(_odds(match.id))
    db_session.flush()
    db_session.add(_odds(match.id, odds=2.1))
    with pytest.raises(IntegrityError):
        db_session.flush()
