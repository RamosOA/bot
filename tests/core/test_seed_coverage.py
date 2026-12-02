"""R10: every real football-data name (top 5, 2019-20..2025-26) resolves to a seed canonical.

The fixture holds exactly the names ingestion sees (after penaltyblog's example team mappings),
captured from football-data.co.uk by a GitHub Actions spike.
"""

import json
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from botapuestas.core.competitions import COMPETITIONS, TOP5
from botapuestas.core.matching import TeamMatcher, match_in_competition
from botapuestas.ingest.footballdata import SOURCE, upsert_fd_season

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "team_names_fd_2019_2026.json"
NAMES: dict[str, dict[str, list[str]]] = json.loads(FIXTURE.read_text(encoding="utf-8"))
CODE_BY_LEAGUE = {COMPETITIONS[c].footballdata_name: c for c in TOP5}

# One case per distinct (league, name): the per-season shape is checked separately below.
CASES = sorted(
    {(league, n) for league, seasons in NAMES.items() for ns in seasons.values() for n in ns}
)


@pytest.fixture(scope="module")
def matcher():
    return TeamMatcher.from_seed()


def _league_canonicals(matcher: TeamMatcher, league: str) -> list[str]:
    names = {n for ns in NAMES[league].values() for n in ns}
    return sorted(
        {match_in_competition(matcher, n, [], source=SOURCE).canonical for n in names} - {None}
    )


def test_fixture_covers_the_five_leagues_and_seven_seasons():
    assert set(NAMES) == set(CODE_BY_LEAGUE)
    for seasons in NAMES.values():
        assert sorted(seasons) == [f"{y}-{y + 1}" for y in range(2019, 2026)]


@pytest.mark.parametrize(("league", "name"), CASES)
def test_name_resolves_exactly_without_context(matcher, league, name):
    # First row of a first-ever ingestion: no team of the competition is known yet.
    r = match_in_competition(matcher, name, [], source=SOURCE)
    assert r.canonical is not None, (league, name, r)
    assert r.canonical in matcher.aliases
    assert r.score == 100.0


@pytest.mark.parametrize(("league", "name"), CASES)
def test_name_is_unambiguous_within_its_league(matcher, league, name):
    expected = match_in_competition(matcher, name, [], source=SOURCE).canonical
    known = _league_canonicals(matcher, league)
    assert match_in_competition(matcher, name, known, source=SOURCE).canonical == expected
    assert matcher.match(name, restrict_to=known).canonical == expected


@pytest.mark.parametrize(("league", "season"), [(lg, s) for lg in NAMES for s in NAMES[lg]])
def test_distinct_names_map_to_distinct_canonicals_per_season(matcher, league, season):
    names = NAMES[league][season]
    canonicals = [match_in_competition(matcher, n, [], source=SOURCE).canonical for n in names]
    assert len(set(canonicals)) == len(set(names)), dict(zip(names, canonicals, strict=True))


def test_source_alias_for_inter_is_only_for_footballdata(matcher):
    assert match_in_competition(matcher, "Inter", [], source=SOURCE).canonical == "Inter de Milán"
    # Without a source, a bare "Inter" stays generic (Inter de Bogotá, Internacional...).
    assert match_in_competition(matcher, "Inter", []).canonical is None


def _season_frame(names: list[str], season: str) -> pd.DataFrame:
    start = date(int(season[:4]), 8, 1)
    rows = []
    # Every team plays once at home: names[i] vs names[i+1] (cyclic), one day apart.
    for i, home in enumerate(names):
        away = names[(i + 1) % len(names)]
        day = start + timedelta(days=i)
        rows.append(
            {
                "date": pd.Timestamp(day),
                "datetime": pd.Timestamp(day) + pd.Timedelta(hours=15),
                "team_home": home,
                "team_away": away,
                "goals_home": 1,
                "goals_away": 0,
            }
        )
    return pd.DataFrame(rows)


@pytest.mark.parametrize("league", sorted(NAMES))
def test_ingestion_creates_no_raw_named_team(db_session, matcher, league):
    code = CODE_BY_LEAGUE[league]
    created: list[str] = []
    for season in sorted(NAMES[league]):
        stats = upsert_fd_season(
            db_session, _season_frame(NAMES[league][season], season), code, season
        )
        assert stats.rows_skipped_same_team == 0
        created += stats.teams_created_raw
    assert created == []
