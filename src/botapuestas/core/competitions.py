"""Registro de competiciones soportadas (código estático, no una tabla)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Competition:
    code: str
    name_es: str
    country: str
    footballdata_name: str | None
    understat_name: str | None


def _top(code: str, name_es: str, country: str, source_name: str) -> Competition:
    return Competition(code, name_es, country, source_name, source_name)


COMPETITIONS: dict[str, Competition] = {
    c.code: c
    for c in [
        _top("EPL", "Premier League", "Inglaterra", "ENG Premier League"),
        _top("LALIGA", "La Liga", "España", "ESP La Liga"),
        _top("SERIEA", "Serie A", "Italia", "ITA Serie A"),
        _top("BUNDESLIGA", "Bundesliga", "Alemania", "DEU Bundesliga 1"),
        _top("LIGUE1", "Ligue 1", "Francia", "FRA Ligue 1"),
        Competition("UCL", "Champions League", "Europa", None, None),
        Competition("COLPRIMERA", "Liga BetPlay", "Colombia", None, None),
        Competition("LIBERTADORES", "Copa Libertadores", "Sudamérica", None, None),
    ]
}

TOP5 = ["EPL", "LALIGA", "SERIEA", "BUNDESLIGA", "LIGUE1"]
