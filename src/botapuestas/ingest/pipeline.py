"""Historical ingestion: football-data results/odds + Understat xG, cached and throttled."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta

import pandas as pd
from sqlalchemy.orm import Session

from botapuestas.core.competitions import COMPETITIONS
from botapuestas.core.matching import TeamMatcher
from botapuestas.ingest.cache import cached
from botapuestas.ingest.footballdata import IngestStats, fetch_fd_season, upsert_fd_season
from botapuestas.ingest.understat import XgStats, attach_xg, fetch_us_season

logger = logging.getLogger(__name__)

MIN_DELAY_SECONDS = 2.0
CACHE_MAX_AGE = timedelta(days=1)


@dataclass
class SeasonResult:
    comp_code: str
    season: str
    fd: IngestStats
    xg: XgStats = field(default_factory=lambda: XgStats(attached=0))
    # Set when Understat could not be fetched: the season was ingested without xG.
    xg_error: str | None = None


class Throttle:
    """Sleeps ``delay`` seconds before every live download after the first one per site."""

    def __init__(
        self, sleep: Callable[[float], None] = time.sleep, delay: float = MIN_DELAY_SECONDS
    ):
        self._sleep = sleep
        self._delay = delay
        self._seen: set[str] = set()

    def wait(self, site: str) -> None:
        if site in self._seen:
            self._sleep(self._delay)
        self._seen.add(site)


def ingest_season(
    session: Session,
    comp_code: str,
    season: str,
    *,
    throttle: Throttle | None = None,
    fetch_fd: Callable[[str, str], pd.DataFrame] = fetch_fd_season,
    fetch_us: Callable[[str, str], pd.DataFrame] = fetch_us_season,
    matcher: TeamMatcher | None = None,
) -> SeasonResult:
    """Ingest one competition-season: football-data first, then Understat xG on top."""
    throttle = throttle or Throttle()

    def live(site: str, fetch: Callable[[str, str], pd.DataFrame]) -> Callable[[], pd.DataFrame]:
        def run() -> pd.DataFrame:
            throttle.wait(site)
            return fetch(comp_code, season)

        return run

    fd_df = cached(f"fd_{comp_code}_{season}", live("footballdata", fetch_fd), CACHE_MAX_AGE)
    fd_stats = upsert_fd_season(session, fd_df, comp_code, season)
    try:
        us_df = cached(f"us_{comp_code}_{season}", live("understat", fetch_us), CACHE_MAX_AGE)
    except Exception as exc:  # any scraper/HTTP/JSON failure: xG is optional
        logger.warning(
            "Understat no disponible para %s %s: %s; se continúa sin xG", comp_code, season, exc
        )
        return SeasonResult(comp_code, season, fd_stats, xg_error=f"{type(exc).__name__}: {exc}")
    xg_stats = attach_xg(session, us_df, comp_code, season, matcher or TeamMatcher.from_seed())
    return SeasonResult(comp_code, season, fd_stats, xg_stats)


def ingest_history(
    session: Session,
    comps: list[str],
    seasons: list[str],
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, SeasonResult]:
    """Ingest every ``comps`` x ``seasons`` pair; results keyed ``"<COMP> <season>"``."""
    for code in comps:
        if COMPETITIONS[code].footballdata_name is None:
            raise ValueError(f"{code}: sin fuente de datos todavía (ver Fase 0)")
    throttle = Throttle(sleep)
    matcher = TeamMatcher.from_seed()
    results: dict[str, SeasonResult] = {}
    for code in comps:
        for season in seasons:
            logger.info("Ingesting %s %s", code, season)
            results[f"{code} {season}"] = ingest_season(
                session, code, season, throttle=throttle, matcher=matcher
            )
            session.commit()
    return results
