"""Spike: vuelca los nombres de equipos reales de football-data (vía penaltyblog,
con los mismos team_mappings que usa la ingesta) para completar team_aliases.json (R10).

Salida: una línea JSON por liga y temporada en stdout y el fichero team_names.json.
"""

import json
import time

import penaltyblog as pb

LEAGUES = ["ENG Premier League", "ESP La Liga", "ITA Serie A", "DEU Bundesliga 1", "FRA Ligue 1"]
SEASONS = [f"{y}-{y + 1}" for y in range(2019, 2026)]


def main() -> None:
    maps = pb.scrapers.get_example_team_name_mappings()
    out: dict[str, dict[str, list[str]]] = {}
    for lg in LEAGUES:
        out[lg] = {}
        for s in SEASONS:
            time.sleep(2)
            try:
                df = pb.scrapers.FootballData(lg, s, maps).get_fixtures()
                names = sorted(set(df.team_home) | set(df.team_away))
            except Exception as e:  # noqa: BLE001 - spike: registrar y seguir
                names = [f"ERROR: {e}"]
            out[lg][s] = names
            print(json.dumps({"league": lg, "season": s, "teams": names}, ensure_ascii=False))
    with open("team_names.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
