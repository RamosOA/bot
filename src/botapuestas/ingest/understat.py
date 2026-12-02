"""Understat xG ingestion via penaltyblog, attached to matches already loaded from football-data.

Understat datetimes are UTC (naive); football-data kickoffs are converted to UTC too, but the two
sources can disagree by up to a day, so matches are paired on ``(date ± 1 day, home, away)``.
"""

import logging
from dataclasses import dataclass, field
from datetime import timedelta

import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from botapuestas.core.competitions import COMPETITIONS
from botapuestas.core.matching import TeamMatcher, match_in_competition
from botapuestas.core.names import normalize_name
from botapuestas.db.models import Match, Team, TeamAlias

log = logging.getLogger(__name__)

SOURCE = "understat"


@dataclass
class XgStats:
    attached: int
    unmatched: list[str] = field(default_factory=list)
    skipped_no_xg: int = 0


def fetch_us_season(comp_code: str, season: str) -> pd.DataFrame:
    """Download one season (live network call). ``season`` like ``"2023-2024"``."""
    import penaltyblog as pb

    comp = COMPETITIONS[comp_code]
    us = pb.scrapers.Understat(comp.understat_name, season)
    return us.get_fixtures().reset_index()


def attach_xg(
    session: Session, df: pd.DataFrame, comp_code: str, season: str, matcher: TeamMatcher
) -> XgStats:
    """Set ``home_xg``/``away_xg`` on existing matches; never creates matches or teams."""
    teams = {
        name: tid
        for tid, name in session.execute(
            select(Team.id, Team.name)
            .join(Match, (Match.home_team_id == Team.id) | (Match.away_team_id == Team.id))
            .where(Match.competition_code == comp_code, Match.season == season)
            .distinct()
        )
    }
    cache: dict[str, int | None] = {}

    def resolve(raw: str) -> int | None:
        if raw in cache:
            return cache[raw]
        team_id = session.scalar(
            select(TeamAlias.team_id).where(TeamAlias.source == SOURCE, TeamAlias.alias == raw)
        )
        if team_id is None:
            result = match_in_competition(matcher, raw, teams, source=SOURCE)
            team_id = teams.get(result.canonical) if result.canonical else None
            if team_id is None:
                # Teams outside the seed were stored under their raw football-data name.
                same = [t for t in teams if normalize_name(t) == normalize_name(raw)]
                team_id = teams[same[0]] if len(same) == 1 else None
            if team_id is not None:
                session.execute(
                    insert(TeamAlias)
                    .values(team_id=team_id, source=SOURCE, alias=raw)
                    .on_conflict_do_nothing(constraint="uq_team_alias_source_alias")
                )
        cache[raw] = team_id
        return team_id

    matches = session.scalars(
        select(Match).where(Match.competition_code == comp_code, Match.season == season)
    ).all()
    by_pair: dict[tuple[int, int], list[Match]] = {}
    for m in matches:
        by_pair.setdefault((m.home_team_id, m.away_team_id), []).append(m)

    attached = 0
    unmatched: list[str] = []
    skipped = 0
    used: set[int] = set()
    for _, row in df.iterrows():
        if pd.isna(row["xg_home"]) or pd.isna(row["xg_away"]):
            skipped += 1
            continue
        home_raw, away_raw = row["team_home"], row["team_away"]
        home_id, away_id = resolve(home_raw), resolve(away_raw)
        label = f"{home_raw} vs {away_raw} ({pd.Timestamp(row['datetime']).date()})"
        if home_id is None or away_id is None:
            bad = home_raw if home_id is None else away_raw
            msg = f"understat team {bad!r} unresolved: {label}"
            log.warning(msg)
            unmatched.append(msg)
            continue
        day = pd.Timestamp(row["datetime"]).date()
        candidates = [
            m
            for m in by_pair.get((home_id, away_id), [])
            if m.id not in used and abs(m.match_date - day) <= timedelta(days=1)
        ]
        if not candidates:
            msg = f"understat match without football-data counterpart: {label}"
            log.warning(msg)
            unmatched.append(msg)
            continue
        target = min(candidates, key=lambda m: abs(m.match_date - day))
        target.home_xg = float(row["xg_home"])
        target.away_xg = float(row["xg_away"])
        used.add(target.id)
        attached += 1
    session.flush()
    return XgStats(attached, unmatched, skipped)
