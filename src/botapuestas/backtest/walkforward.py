"""Leakage-free walk-forward backtest.

For each test season, matches are split into blocks of ``refit_every_days`` days starting at
the season's first match day. For every block the models are refitted with ``as_of`` = block
start (UTC midnight) on matches played strictly before that day, and only on model columns
(results and xG, never odds). Model probabilities are then calibrated with calibrators fitted on
the previous test season's walk-forward output and blended with the de-vigged Pinnacle opening
market. Closing odds are only carried through for evaluation (CLV, market log-loss).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from botapuestas.backtest.params import CalibrationMethod, ModelParams
from botapuestas.core.odds import devig
from botapuestas.db.models import Match, OddsSnapshot, Team
from botapuestas.models.blend import combine_lambdas, log_pool
from botapuestas.models.calibration import Calibrator, calibrate_group
from botapuestas.models.goals import GoalsModel, UnknownTeamError
from botapuestas.models.markets import markets_from_lambdas
from botapuestas.models.xg_model import XgModel

logger = logging.getLogger(__name__)

SKIP_NO_HISTORY = "sin_historial"
# A team needs at least this many matches in the training window (date < as_of) to be priced;
# with fewer, unregularised fits give absurd lambdas (spec 7: degrade instead of inventing).
MIN_TEAM_MATCHES = 6
# Below this many matches in the fitting season a family is left uncalibrated (R12).
MIN_CALIBRATION_ROWS = 50

# market family -> ((market_key, odds-column suffix), ...)
FAMILIES: dict[str, tuple[tuple[str, str], ...]] = {
    "1x2": (("1x2:home", "1x2__home"), ("1x2:draw", "1x2__draw"), ("1x2:away", "1x2__away")),
    "ou:2.5": (("ou:2.5:over", "ou2.5__over"), ("ou:2.5:under", "ou2.5__under")),
}
MARKET_KEYS = [key for selections in FAMILIES.values() for key, _ in selections]
_FAMILY_SLICES: dict[str, slice] = {
    family: slice(MARKET_KEYS.index(selections[0][0]), MARKET_KEYS.index(selections[-1][0]) + 1)
    for family, selections in FAMILIES.items()
}
_ODDS_SUFFIXES = [suffix for selections in FAMILIES.values() for _, suffix in selections]

BOOKMAKERS = ("pinnacle", "market_avg", "market_max")
PHASES = ("pre", "closing")

MATCH_COLUMNS = [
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
_REQUIRED_COLUMNS = MATCH_COLUMNS[:8]
# The only columns the models ever see.
_MODEL_COLUMNS = ["kickoff_utc", "home", "away", "home_goals", "away_goals", "home_xg", "away_xg"]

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


def odds_column(bookmaker: str, phase: str, market: str, line: float | None, selection: str) -> str:
    """DataFrame column for one odds quote, e.g. ``market_avg__pre__ou2.5__over``."""
    market_part = market if line is None else f"{market}{float(line)}"
    return f"{bookmaker}__{phase}__{market_part}__{selection}"


def load_matches(session: Session, comp_code: str, seasons: list[str]) -> pd.DataFrame:
    """Matches of ``comp_code`` in ``seasons`` with canonical team names and one column per odds.

    Odds columns follow :func:`odds_column`; the canonical 1x2 / O-U 2.5 columns for every
    bookmaker and phase always exist (NaN where no snapshot was stored).
    """
    home_team, away_team = aliased(Team), aliased(Team)
    match_filter = (Match.competition_code == comp_code, Match.season.in_(seasons))
    rows = session.execute(
        select(
            Match.id,
            Match.competition_code,
            Match.season,
            Match.kickoff_utc,
            home_team.name,
            away_team.name,
            Match.home_goals,
            Match.away_goals,
            Match.home_xg,
            Match.away_xg,
        )
        .join(home_team, Match.home_team_id == home_team.id)
        .join(away_team, Match.away_team_id == away_team.id)
        .where(*match_filter)
        .order_by(Match.kickoff_utc, Match.id)
    ).all()
    df = pd.DataFrame([tuple(r) for r in rows], columns=MATCH_COLUMNS)
    df["kickoff_utc"] = pd.to_datetime(df["kickoff_utc"], utc=True)
    for col in ("home_goals", "away_goals", "home_xg", "away_xg"):
        df[col] = pd.to_numeric(df[col]).astype(float)

    snapshots = session.execute(
        select(
            OddsSnapshot.match_id,
            OddsSnapshot.bookmaker,
            OddsSnapshot.phase,
            OddsSnapshot.market,
            OddsSnapshot.line,
            OddsSnapshot.selection,
            OddsSnapshot.odds,
        )
        .join(Match, OddsSnapshot.match_id == Match.id)
        .where(*match_filter)
    ).all()
    quotes: dict[str, dict[int, float]] = {
        f"{book}__{phase}__{suffix}": {}
        for book in BOOKMAKERS
        for phase in PHASES
        for suffix in _ODDS_SUFFIXES
    }
    for match_id, book, phase, market, line, selection, odds in snapshots:
        quotes.setdefault(odds_column(book, phase, market, line, selection), {})[match_id] = odds
    odds_frame = pd.DataFrame(
        {col: df["match_id"].map(values).astype(float) for col, values in sorted(quotes.items())},
        index=df.index,
    )
    return pd.concat([df, odds_frame], axis=1)


@dataclass
class RawPredictions:
    """Raw (uncalibrated, unblended) walk-forward output; depends only on ``xi``/``alpha_goals``.

    ``seasons`` holds ``(season, rows, p_model, won)`` in chronological order.
    """

    seasons: list[tuple[str, pd.DataFrame, np.ndarray, np.ndarray]]


def predict_raw(
    matches: pd.DataFrame,
    test_seasons: list[str],
    params: ModelParams,
    refit_every_days: int = 7,
    warmup_seasons: int = 2,
) -> RawPredictions:
    """Fit the models walk-forward and return raw probabilities (the expensive part).

    Only ``params.xi`` and ``params.alpha_goals`` are used; ``blend_w`` and ``calibration`` are
    applied later by :func:`finalize_predictions`, so one result serves many such combinations.
    Matches without a result are ignored. Training data for a block is every played match
    (any season) dated strictly before the block start; ``warmup_seasons`` only checks that
    that many complete seasons precede the first test season.
    """
    if refit_every_days < 1:
        raise ValueError(f"refit_every_days must be >= 1, got {refit_every_days}")
    if warmup_seasons < 0:
        raise ValueError(f"warmup_seasons must be >= 0, got {warmup_seasons}")
    if not test_seasons:
        raise ValueError("test_seasons must not be empty")
    missing = [c for c in _REQUIRED_COLUMNS if c not in matches.columns]
    if missing:
        raise ValueError(f"matches is missing columns: {missing}")

    df = matches.copy()
    df["kickoff_utc"] = pd.to_datetime(df["kickoff_utc"], utc=True)
    for col in ("home_xg", "away_xg"):
        if col not in df.columns:
            df[col] = np.nan
    played_mask = df["home_goals"].notna() & df["away_goals"].notna()
    if not played_mask.all():
        logger.info("Ignoring %d matches without a result", int((~played_mask).sum()))
    played = (
        df[played_mask]
        .sort_values(["kickoff_utc", "match_id"], kind="stable")
        .reset_index(drop=True)
    )
    played["home_goals"] = played["home_goals"].astype(int)
    played["away_goals"] = played["away_goals"].astype(int)
    day = played["kickoff_utc"].dt.normalize()  # UTC midnight of each match

    ordered = _order_test_seasons(played, day, test_seasons)
    _check_warmup(played, day, ordered[0], warmup_seasons)

    model_frame = played[_MODEL_COLUMNS]
    seasons = []
    for season in ordered:
        rows = played[played["season"] == season]
        p_model = _predict_season(rows, model_frame, day, params, refit_every_days)
        seasons.append((season, rows, p_model, _won_matrix(rows)))
    return RawPredictions(seasons)


def finalize_predictions(raw: RawPredictions, params: ModelParams) -> pd.DataFrame:
    """Calibrate (fitted on the previous test season) and blend raw predictions; cheap."""
    outputs: list[pd.DataFrame] = []
    previous: tuple[str, np.ndarray, np.ndarray] | None = None  # (season, p_model, won)
    for season, rows, p_model, won in raw.seasons:
        calibrators = None
        if params.calibration != "none" and previous is not None:
            calibrators = _fit_calibrators(previous, season, params.calibration)
        outputs.append(_season_output(rows, p_model, won, calibrators, params.blend_w))
        previous = (season, p_model, won)
    return pd.concat(outputs, ignore_index=True)[OUTPUT_COLUMNS]


def run_walkforward(
    matches: pd.DataFrame,
    test_seasons: list[str],
    params: ModelParams,
    refit_every_days: int = 7,
    warmup_seasons: int = 2,
) -> pd.DataFrame:
    """Walk-forward predictions: one row per test match x selection of ``1x2`` and ``ou:2.5``."""
    raw = predict_raw(matches, test_seasons, params, refit_every_days, warmup_seasons)
    return finalize_predictions(raw, params)


def _order_test_seasons(played: pd.DataFrame, day: pd.Series, test_seasons: list[str]) -> list[str]:
    """Test seasons in chronological order; they must exist and must not overlap in time."""
    spans: dict[str, tuple[pd.Timestamp, pd.Timestamp]] = {}
    for season in dict.fromkeys(test_seasons):
        mask = played["season"] == season
        if not mask.any():
            raise ValueError(f"test season {season!r} not found in matches (with results)")
        spans[season] = (day[mask].min(), day[mask].max())
    ordered = sorted(spans, key=lambda s: spans[s][0])
    for earlier, later in zip(ordered, ordered[1:], strict=False):
        if spans[later][0] <= spans[earlier][1]:
            raise ValueError(f"test seasons {earlier!r} and {later!r} overlap in time")
    return ordered


def _check_warmup(played: pd.DataFrame, day: pd.Series, first: str, warmup_seasons: int) -> None:
    first_day = day[played["season"] == first].min()
    season_end = day.groupby(played["season"]).max()
    available = int((season_end < first_day).sum())
    if available < warmup_seasons:
        raise ValueError(
            f"warmup_seasons={warmup_seasons} but only {available} complete season(s) "
            f"precede test season {first!r}"
        )


def _predict_season(
    rows: pd.DataFrame,
    model_frame: pd.DataFrame,
    day: pd.Series,
    params: ModelParams,
    refit_every_days: int,
) -> np.ndarray:
    """Raw model probabilities (n_matches, len(MARKET_KEYS)); NaN rows = no history."""
    season_day = day[rows.index]
    start = season_day.min()
    block_of = ((season_day - start).dt.days // refit_every_days).to_numpy()
    probs = np.full((len(rows), len(MARKET_KEYS)), np.nan)
    for block in np.unique(block_of):
        block_start = start + pd.Timedelta(days=int(block) * refit_every_days)
        as_of = datetime(block_start.year, block_start.month, block_start.day, tzinfo=UTC)
        # Strictly-before filter applied here as well as inside the models (defence in depth).
        train = model_frame[(day < block_start).to_numpy()].reset_index(drop=True)
        goals, xg = _fit_models(train, as_of, params)
        n_played = pd.concat([train["home"], train["away"]]).value_counts()
        for pos in np.flatnonzero(block_of == block):
            match = rows.iloc[pos]
            home, away = match["home"], match["away"]
            if min(n_played.get(home, 0), n_played.get(away, 0)) < MIN_TEAM_MATCHES:
                continue  # stays NaN -> skip_reason "sin_historial"
            probs[pos] = _match_probs(goals, xg, home, away, params.alpha_goals)
    return probs


def _fit_models(
    train: pd.DataFrame, as_of: datetime, params: ModelParams
) -> tuple[GoalsModel | None, XgModel | None]:
    if train.empty:
        logger.warning("No training matches before %s; block skipped", as_of.date())
        return None, None
    goals = GoalsModel.fit(train, as_of, params.xi)
    xg = None
    if params.alpha_goals < 1.0:
        try:
            xg = XgModel.fit(train, as_of, params.xi)
        except ValueError:
            logger.info("No xG training data before %s; using goals model only", as_of.date())
    return goals, xg


def _match_probs(
    goals: GoalsModel | None, xg: XgModel | None, home: str, away: str, alpha: float
) -> np.ndarray:
    if goals is None:
        return np.full(len(MARKET_KEYS), np.nan)
    try:
        goals_lambdas = goals.lambdas(home, away)
    except UnknownTeamError:
        return np.full(len(MARKET_KEYS), np.nan)
    xg_lambdas = None
    if xg is not None:
        try:
            xg_lambdas = xg.lambdas(home, away)
        except UnknownTeamError:
            xg_lambdas = None
    lh, la = combine_lambdas(goals_lambdas, xg_lambdas, alpha)
    markets = markets_from_lambdas(lh, la, goals.rho)
    return np.array([markets[key].win for key in MARKET_KEYS])


def _won_matrix(rows: pd.DataFrame) -> np.ndarray:
    hg = rows["home_goals"].to_numpy()
    ag = rows["away_goals"].to_numpy()
    total = hg + ag
    return np.column_stack([hg > ag, hg == ag, hg < ag, total > 2.5, total < 2.5])


def _odds_matrix(rows: pd.DataFrame, bookmaker: str, phase: str) -> np.ndarray:
    """Odds for every selection in MARKET_KEYS order; NaN where the column is absent."""
    cols = []
    for suffix in _ODDS_SUFFIXES:
        name = f"{bookmaker}__{phase}__{suffix}"
        if name in rows.columns:
            cols.append(pd.to_numeric(rows[name], errors="coerce").to_numpy(dtype=float))
        else:
            cols.append(np.full(len(rows), np.nan))
    return np.column_stack(cols)


def _devig_family(odds: np.ndarray) -> np.ndarray:
    """Shin fair probabilities per row; NaN rows where any quote is missing or invalid."""
    out = np.full(odds.shape, np.nan)
    for i, row in enumerate(odds):
        if not (np.isfinite(row).all() and (row > 1.0).all()):
            continue
        try:
            fair = np.array(devig(row.tolist(), method="shin"))
        except ValueError:
            continue
        if np.isfinite(fair).all() and (fair > 0).all():
            out[i] = fair
    return out


def _devig_all(odds: np.ndarray) -> np.ndarray:
    return np.column_stack([_devig_family(odds[:, sl]) for sl in _FAMILY_SLICES.values()])


def _fit_calibrators(
    previous: tuple[str, np.ndarray, np.ndarray], season: str, method: CalibrationMethod
) -> dict[str, list[Calibrator]]:
    """Per-family calibrators fitted on the previous test season's (raw p_model, won)."""
    prev_season, p_model, won = previous
    calibrators: dict[str, list[Calibrator]] = {}
    for family, sl in _FAMILY_SLICES.items():
        probs, outcomes = p_model[:, sl], won[:, sl]
        valid = ~np.isnan(probs).any(axis=1)
        probs, outcomes = probs[valid], outcomes[valid]
        k = probs.shape[1]
        reason = None
        if len(probs) < MIN_CALIBRATION_ROWS:
            reason = f"only {len(probs)} rows (< {MIN_CALIBRATION_ROWS})"
        else:
            keys = MARKET_KEYS[sl]
            single = [keys[j] for j in range(k) if outcomes[:, j].min() == outcomes[:, j].max()]
            if single:
                reason = f"single-class outcome(s) {single}"
        if reason is not None:
            logger.warning(
                "Season %s, family %s: calibration fitted on %s skipped (%s); left uncalibrated",
                season,
                family,
                prev_season,
                reason,
            )
            calibrators[family] = [Calibrator("none") for _ in range(k)]
        else:
            calibrators[family] = [
                Calibrator(method).fit(probs[:, j], outcomes[:, j]) for j in range(k)
            ]
    return calibrators


def _season_output(
    rows: pd.DataFrame,
    p_model: np.ndarray,
    won: np.ndarray,
    calibrators: dict[str, list[Calibrator]] | None,
    blend_w: float,
) -> pd.DataFrame:
    pin_pre = _odds_matrix(rows, "pinnacle", "pre")
    pin_close = _odds_matrix(rows, "pinnacle", "closing")
    odds_taken = _odds_matrix(rows, "market_avg", "pre")
    p_open = _devig_all(pin_pre)  # model/blend input: opening market only
    p_close = _devig_all(pin_close)  # evaluation only

    has_model = ~np.isnan(p_model).any(axis=1)
    p_final = p_model.copy()
    for family, sl in _FAMILY_SLICES.items():
        if calibrators is not None and has_model.any():
            p_final[has_model, sl] = calibrate_group(p_model[has_model, sl], calibrators[family])
        has_market = has_model & ~np.isnan(p_open[:, sl]).any(axis=1)
        for i in np.flatnonzero(has_market):
            p_final[i, sl] = log_pool(p_final[i, sl], p_open[i, sl], blend_w)

    n_keys = len(MARKET_KEYS)
    meta = ["match_id", "competition_code", "season", "kickoff_utc"]
    out = rows.loc[rows.index.repeat(n_keys), meta].reset_index(drop=True)
    out["market_key"] = MARKET_KEYS * len(rows)
    out["p_model"] = p_model.ravel()
    out["p_market_open"] = p_open.ravel()
    out["p_final"] = p_final.ravel()
    out["won"] = won.ravel().astype(bool)
    out["push"] = False
    out["odds_taken"] = odds_taken.ravel()
    out["odds_close_pin"] = pin_close.ravel()
    out["p_close_fair"] = p_close.ravel()
    out["skip_reason"] = pd.Series(
        np.repeat(np.where(has_model, None, SKIP_NO_HISTORY), n_keys), dtype=object
    )
    return out
