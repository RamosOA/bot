"""football-data.co.uk ingestion (results + odds) via penaltyblog.

Conventions:
- football-data times are UK local (Europe/London); converted to UTC. Missing time -> 15:00.
- ``match_date`` is always the UTC date of ``kickoff_utc``.
- Historical snapshots use ``captured_at = kickoff_utc``; the pre/closing distinction lives in
  ``phase``.
- Team names: resolved through the seed ``TeamMatcher``; every raw football-data spelling is
  recorded as ``TeamAlias(source="footballdata")`` so later lookups are exact.
"""

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from botapuestas.core.competitions import COMPETITIONS
from botapuestas.core.matching import TeamMatcher, match_in_competition
from botapuestas.db.models import Match, OddsSnapshot, Team, TeamAlias

log = logging.getLogger(__name__)

SOURCE = "footballdata"
UK = ZoneInfo("Europe/London")
DEFAULT_KICKOFF = time(15, 0)

# (bookmaker, phase, market, selection) -> DataFrame column (penaltyblog snake_case names).
# O/U entries are always line 2.5.
FD_ODDS_COLUMNS: dict[tuple[str, str, str, str], str] = {
    ("pinnacle", "pre", "1x2", "home"): "psh",
    ("pinnacle", "pre", "1x2", "draw"): "psd",
    ("pinnacle", "pre", "1x2", "away"): "psa",
    ("pinnacle", "closing", "1x2", "home"): "psch",
    ("pinnacle", "closing", "1x2", "draw"): "pscd",
    ("pinnacle", "closing", "1x2", "away"): "psca",
    ("pinnacle", "pre", "ou", "over"): "p>2.5",
    ("pinnacle", "pre", "ou", "under"): "p<2.5",
    ("pinnacle", "closing", "ou", "over"): "pc>2.5",
    ("pinnacle", "closing", "ou", "under"): "pc<2.5",
    ("market_avg", "pre", "1x2", "home"): "avg_h",
    ("market_avg", "pre", "1x2", "draw"): "avg_d",
    ("market_avg", "pre", "1x2", "away"): "avg_a",
    ("market_avg", "closing", "1x2", "home"): "avg_ch",
    ("market_avg", "closing", "1x2", "draw"): "avg_cd",
    ("market_avg", "closing", "1x2", "away"): "avg_ca",
    ("market_avg", "pre", "ou", "over"): "avg>2.5",
    ("market_avg", "pre", "ou", "under"): "avg<2.5",
    ("market_avg", "closing", "ou", "over"): "avg_c>2.5",
    ("market_avg", "closing", "ou", "under"): "avg_c<2.5",
    ("market_max", "pre", "1x2", "home"): "max_h",
    ("market_max", "pre", "1x2", "draw"): "max_d",
    ("market_max", "pre", "1x2", "away"): "max_a",
}
OU_LINE = 2.5


@dataclass
class IngestStats:
    matches_upserted: int
    odds_upserted: int
    odds_skipped_nan: int
    columns_missing: list[str] = field(default_factory=list)
    rows_skipped_same_team: int = 0
    odds_skipped_invalid: int = 0
    # Raw names stored as Team without a seed canonical (extend team_aliases.json, R10).
    teams_created_raw: list[str] = field(default_factory=list)


def fetch_fd_season(comp_code: str, season: str) -> pd.DataFrame:
    """Download one season (live network call). ``season`` like ``"2023-2024"``."""
    import penaltyblog as pb

    comp = COMPETITIONS[comp_code]
    fd = pb.scrapers.FootballData(
        comp.footballdata_name,
        season,
        team_mappings=pb.scrapers.get_example_team_name_mappings(),
    )
    return fd.get_fixtures().reset_index()


def _kickoff_utc(row: pd.Series) -> datetime:
    dt = row.get("datetime")
    if dt is not None and not pd.isna(dt):
        local = pd.Timestamp(dt).to_pydatetime()
    else:
        local = datetime.combine(pd.Timestamp(row["date"]).date(), DEFAULT_KICKOFF)
    return local.replace(tzinfo=UK).astimezone(UTC)


class _TeamResolver:
    def __init__(self, session: Session, comp_code: str):
        self.session = session
        self.comp_code = comp_code
        self.matcher = TeamMatcher.from_seed()
        self._by_raw: dict[str, int] = {}
        self.created_raw: list[str] = []

    def _get_or_create_team(self, name: str) -> int:
        team_id = self.session.scalar(select(Team.id).where(Team.name == name))
        if team_id is None:
            team_id = self.session.scalar(insert(Team).values(name=name).returning(Team.id))
        return team_id

    def _competition_team_names(self) -> list[str]:
        rows = self.session.scalars(
            select(Team.name)
            .join(Match, (Match.home_team_id == Team.id) | (Match.away_team_id == Team.id))
            .where(Match.competition_code == self.comp_code)
            .distinct()
        )
        return list(rows)

    def resolve(self, raw: str) -> int:
        if raw in self._by_raw:
            return self._by_raw[raw]
        alias_team = self.session.scalar(
            select(TeamAlias.team_id).where(TeamAlias.source == SOURCE, TeamAlias.alias == raw)
        )
        if alias_team is not None:
            self._by_raw[raw] = alias_team
            # Still reported on re-runs until the split identity is fixed (keeps stats idempotent).
            name = self.session.scalar(select(Team.name).where(Team.id == alias_team))
            if name not in self.matcher.aliases:
                self.created_raw.append(raw)
            return alias_team
        # Teams already seen in this competition only break fuzzy ties (exact seed wins).
        result = match_in_competition(
            self.matcher, raw, self._competition_team_names(), source=SOURCE
        )
        if result.canonical is None:
            log.warning(
                "football-data team %r unresolved (ambiguous=%s); creating Team by raw name",
                raw,
                result.ambiguous,
            )
            name = raw
            self.created_raw.append(raw)
        else:
            name = result.canonical
        team_id = self._get_or_create_team(name)
        self.session.execute(
            insert(TeamAlias)
            .values(team_id=team_id, source=SOURCE, alias=raw)
            .on_conflict_do_nothing(constraint="uq_team_alias_source_alias")
        )
        self._by_raw[raw] = team_id
        return team_id


def upsert_fd_season(
    session: Session, df: pd.DataFrame, comp_code: str, season: str
) -> IngestStats:
    """Idempotently upsert matches and odds snapshots from a football-data DataFrame."""
    resolver = _TeamResolver(session, comp_code)
    columns_missing = sorted({c for c in FD_ODDS_COLUMNS.values() if c not in df.columns})
    if columns_missing:
        log.warning(
            "football-data %s %s: mapped odds columns missing from DataFrame: %s",
            comp_code,
            season,
            columns_missing,
        )
    matches = odds = skipped = same_team = invalid = 0
    for _, row in df.iterrows():
        kickoff = _kickoff_utc(row)
        home_id = resolver.resolve(row["team_home"])
        away_id = resolver.resolve(row["team_away"])
        if home_id == away_id:
            log.error(
                "football-data %s %s: %r vs %r resolve to the same team (id=%s); row skipped",
                comp_code,
                season,
                row["team_home"],
                row["team_away"],
                home_id,
            )
            same_team += 1
            continue
        hg, ag = row.get("goals_home"), row.get("goals_away")
        home_goals = None if hg is None or pd.isna(hg) else int(hg)
        away_goals = None if ag is None or pd.isna(ag) else int(ag)
        finished = home_goals is not None and away_goals is not None
        stmt = insert(Match).values(
            competition_code=comp_code,
            season=season,
            kickoff_utc=kickoff,
            match_date=kickoff.astimezone(UTC).date(),
            home_team_id=home_id,
            away_team_id=away_id,
            home_goals=home_goals,
            away_goals=away_goals,
            status="finished" if finished else "scheduled",
        )
        match_id = session.scalar(
            stmt.on_conflict_do_update(
                constraint="uq_match_identity",
                set_={
                    k: stmt.excluded[k]
                    for k in ("kickoff_utc", "home_goals", "away_goals", "status")
                },
            ).returning(Match.id)
        )
        matches += 1

        for (bookmaker, phase, market, selection), col in FD_ODDS_COLUMNS.items():
            if col not in row.index:
                continue
            value = row[col]
            if value is None or pd.isna(value):
                skipped += 1
                continue
            price = pd.to_numeric(value, errors="coerce")
            if pd.isna(price) or price <= 1.0:
                log.warning(
                    "football-data %s %s: invalid odds %r in column %s; skipped",
                    comp_code,
                    season,
                    value,
                    col,
                )
                invalid += 1
                continue
            o = insert(OddsSnapshot).values(
                match_id=match_id,
                bookmaker=bookmaker,
                phase=phase,
                market=market,
                selection=selection,
                line=OU_LINE if market == "ou" else None,
                odds=float(price),
                captured_at=kickoff,
            )
            session.execute(
                o.on_conflict_do_update(
                    constraint="uq_odds_snapshot",
                    set_={"odds": o.excluded.odds, "captured_at": o.excluded.captured_at},
                )
            )
            odds += 1
    session.flush()
    return IngestStats(
        matches,
        odds,
        skipped,
        columns_missing,
        rows_skipped_same_team=same_team,
        odds_skipped_invalid=invalid,
        teams_created_raw=resolver.created_raw,
    )
