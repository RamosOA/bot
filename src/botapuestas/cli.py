"""Interfaz de línea de comandos: ingesta, ajuste de parámetros y backtest."""

from __future__ import annotations

import math
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from botapuestas.backtest import tune as tune_module
from botapuestas.backtest.metrics import cap_backtest_status
from botapuestas.backtest.params import ModelParams
from botapuestas.backtest.report import render_report
from botapuestas.backtest.simulate import simulate_value_bets
from botapuestas.backtest.walkforward import load_matches, run_walkforward
from botapuestas.core.competitions import COMPETITIONS, TOP5
from botapuestas.db.models import Match, ModelRun
from botapuestas.db.session import get_session
from botapuestas.ingest import pipeline

app = typer.Typer(
    help="BotApuestas: análisis personal de apuestas de fútbol.", no_args_is_help=True
)

NO_SOURCE_MSG = "sin fuente de datos todavía (ver Fase 0)"
DEFAULT_REPORTS_DIR = Path("reports")


@contextmanager
def _session() -> Iterator[Session]:
    session = get_session()
    try:
        yield session
        session.commit()
    finally:
        session.close()


def _fail(message: str) -> typer.Exit:
    typer.echo(f"Error: {message}", err=True)
    return typer.Exit(code=1)


def _season_start(text: str) -> int:
    start, sep, end = text.strip().partition("-")
    if not (sep and start.isdigit() and end.isdigit() and int(end) == int(start) + 1):
        raise ValueError(f"temporada inválida: {text!r} (formato AAAA-AAAA, p. ej. 2024-2025)")
    return int(start)


def parse_seasons(spec: str) -> list[str]:
    """``"2019-2020:2025-2026"`` (inclusive range) and/or comma lists -> ``["2019-2020", ...]``."""
    seasons: list[str] = []
    for part in (p.strip() for p in spec.split(",") if p.strip()):
        bounds = part.split(":")
        if len(bounds) > 2:
            raise ValueError(f"rango de temporadas inválido: {part!r}")
        years = [_season_start(b) for b in bounds]
        for year in range(years[0], years[-1] + 1):
            seasons.append(f"{year}-{year + 1}")
    if not seasons:
        raise ValueError("no se indicó ninguna temporada")
    return list(dict.fromkeys(seasons))


def parse_competitions(spec: str) -> list[str]:
    """``TOP5`` or comma-separated codes; every code must have a data source."""
    codes: list[str] = []
    for part in (p.strip().upper() for p in spec.split(",") if p.strip()):
        codes.extend(TOP5 if part == "TOP5" else [part])
    if not codes:
        raise ValueError("no se indicó ninguna competición")
    for code in codes:
        if code not in COMPETITIONS:
            raise ValueError(f"competición desconocida: {code}")
        if COMPETITIONS[code].footballdata_name is None:
            raise ValueError(f"{code}: {NO_SOURCE_MSG}")
    return list(dict.fromkeys(codes))


def _jsonable(value):
    """Recursively replace NaN/inf by None so the value is valid JSONB."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_jsonable(v) for v in value]
    return value


@app.command("ingest-history")
def ingest_history(
    competitions: Annotated[str, typer.Option(help="TOP5 o códigos separados por coma")],
    seasons: Annotated[str, typer.Option(help="Rango 2019-2020:2025-2026 o lista por comas")],
) -> None:
    """Descarga resultados, cuotas (football-data) y xG (Understat) y los guarda en la BD."""
    try:
        comps, season_list = parse_competitions(competitions), parse_seasons(seasons)
    except ValueError as exc:
        raise _fail(str(exc)) from exc
    with _session() as session:
        results = pipeline.ingest_history(session, comps, season_list)
    for key, res in results.items():
        total = res.fd.matches_upserted
        pct = 100 * len(res.xg.unmatched) / total if total else 0.0
        typer.echo(
            f"{key}: {total} partidos, {res.fd.odds_upserted} cuotas, "
            f"{res.xg.attached} con xG, {len(res.xg.unmatched)} sin emparejar ({pct:.1f} %)"
        )
        for msg in res.xg.unmatched:
            typer.echo(f"  no emparejado: {msg}")
        for name in res.fd.teams_created_raw:
            typer.echo(f"  equipo creado sin nombre canónico: {name!r}")
    no_xg = [key for key, res in results.items() if res.xg_error]
    if no_xg:
        # Not an error: models fall back to goals only where xG is missing.
        typer.echo(f"Temporadas sin xG (Understat no disponible): {', '.join(no_xg)}")
    raw_teams = sorted({n for res in results.values() for n in res.fd.teams_created_raw})
    if raw_teams:
        raise _fail(
            f"{len(raw_teams)} equipo(s) guardado(s) con su nombre crudo de football-data "
            f"({', '.join(raw_teams)}): añade sus alias a "
            "src/botapuestas/data/team_aliases.json (R10) y fusiona en la BD los equipos "
            "y alias ya creados con ese nombre"
        )


def _all_seasons(session: Session, comp: str) -> list[str]:
    return list(
        session.scalars(select(Match.season).where(Match.competition_code == comp).distinct())
    )


@app.command("tune")
def tune(
    competition: Annotated[str, typer.Option(help="Código de competición, p. ej. EPL")],
    val_season: Annotated[str, typer.Option(help="Temporada de validación, p. ej. 2024-2025")],
) -> None:
    """Busca en la rejilla los parámetros con menor log-loss 1x2 en la temporada de validación."""
    try:
        comps = parse_competitions(competition)
        if len(comps) != 1:
            raise ValueError("indica una sola competición")
        _season_start(val_season)
    except ValueError as exc:
        raise _fail(str(exc)) from exc
    comp = comps[0]
    with _session() as session:
        seasons = _all_seasons(session, comp)
        if val_season not in seasons:
            raise _fail(f"no hay partidos de {comp} {val_season} en la BD (ejecuta ingest-history)")
        matches = load_matches(session, comp, seasons)
        try:
            result = tune_module.tune(matches, val_season, tune_module.DEFAULT_GRID)
        except ValueError as exc:
            raise _fail(str(exc)) from exc
        session.execute(
            update(ModelRun)
            .where(ModelRun.kind == "tune", ModelRun.competition_code == comp)
            .values(selected=False)
        )
        session.add(
            ModelRun(
                kind="tune",
                competition_code=comp,
                params=asdict(result.best_params),
                metrics=_jsonable({**result.best_metrics, "val_season": val_season}),
                selected=True,
            )
        )
    p = result.best_params
    typer.echo(
        f"{comp}: mejores parámetros xi={p.xi}, alpha_goals={p.alpha_goals}, "
        f"blend_w={p.blend_w}, calibración={p.calibration} "
        f"(log-loss 1x2 {result.best_metrics['ll_1x2']:.4f}, "
        f"{result.n_fits} ajustes del modelo)"
    )


@app.command("backtest")
def backtest(
    competitions: Annotated[str, typer.Option(help="TOP5 o códigos separados por coma")],
    seasons: Annotated[str, typer.Option(help="Temporadas a evaluar, p. ej. 2025-2026")],
    reports_dir: Annotated[Path, typer.Option(help="Carpeta de informes")] = DEFAULT_REPORTS_DIR,
) -> None:
    """Backtest walk-forward con los parámetros seleccionados; escribe el informe en Markdown."""
    try:
        comps, season_list = parse_competitions(competitions), parse_seasons(seasons)
    except ValueError as exc:
        raise _fail(str(exc)) from exc
    now = datetime.now(UTC)
    sections: list[str] = []
    with _session() as session:
        for comp in comps:
            tuned = session.scalars(
                select(ModelRun)
                .where(
                    ModelRun.kind == "tune",
                    ModelRun.competition_code == comp,
                    ModelRun.selected.is_(True),
                )
                .order_by(ModelRun.id.desc())
            ).first()
            if tuned is None:
                raise _fail(f"{comp}: no hay parámetros seleccionados; ejecuta primero tune")
            params = ModelParams(**tuned.params)
            val_season = (tuned.metrics or {}).get("val_season")
            if not val_season:
                raise _fail(
                    f"{comp}: el ajuste seleccionado no registra su temporada de validación; "
                    "ejecuta de nuevo tune"
                )
            val_start = _season_start(val_season)
            in_sample = [s for s in sorted(season_list) if _season_start(s) <= val_start]
            if in_sample:
                raise _fail(
                    f"{comp}: la temporada {in_sample[0]} se usó o es anterior a la de ajuste "
                    f"(val {val_season}): elige temporadas posteriores a {val_season}"
                )
            matches = load_matches(session, comp, _all_seasons(session, comp))
            try:
                wf_seasons = sorted(season_list)
                calibration_applied = params.calibration != "none"
                if calibration_applied:
                    # Calibrators for the first requested season are fitted on the prior season.
                    prior = tune_module.previous_season(wf_seasons[0])
                    wf_seasons = [prior, *wf_seasons]
                preds = run_walkforward(matches, wf_seasons, params)
                preds = preds[preds["season"].isin(season_list)]
            except ValueError as exc:
                hint = " (la calibración necesita la temporada previa y su calentamiento)"
                raise _fail(f"{comp}: {exc}{hint if calibration_applied else ''}") from exc
            summary = simulate_value_bets(preds, require_market=params.blend_w < 1.0).summary
            oos_seasons = int(preds["season"].nunique())
            summary["status"] = [cap_backtest_status(s, oos_seasons) for s in summary["status"]]
            session.add(
                ModelRun(
                    kind="backtest",
                    competition_code=comp,
                    params=asdict(params),
                    metrics=_jsonable(
                        {
                            "seasons": season_list,
                            "calibration_applied": calibration_applied,
                            "val_season": val_season,
                            "oos_seasons": oos_seasons,
                            "summary": summary.to_dict("records"),
                        }
                    ),
                    selected=False,
                )
            )
            sections.append(
                render_report(
                    summary,
                    params,
                    now,
                    calibration_applied=calibration_applied,
                    oos_seasons=oos_seasons,
                )
            )
    reports_dir.mkdir(parents=True, exist_ok=True)
    path = reports_dir / f"backtest-{now:%Y%m%d}.md"
    path.write_text("\n\n---\n\n".join(sections), encoding="utf-8")
    typer.echo(f"Informe escrito en {path}")


if __name__ == "__main__":
    app()
