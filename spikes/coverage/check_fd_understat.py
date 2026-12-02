"""Spike: verifica descargas reales de football-data y Understat vía penaltyblog.

Imprime columnas reales (para validar FD_ODDS_COLUMNS, ruling R9/R13),
cobertura de cuotas Pinnacle pre/cierre y nombres de equipos sin mapear.
"""

import time

import penaltyblog as pb

EXPECTED = ["psh", "psd", "psa", "psch", "pscd", "psca", "p>2.5", "p<2.5", "pc>2.5", "pc<2.5",
            "avg_h", "avg_d", "avg_a", "avg_ch", "avg_cd", "avg_ca", "avg>2.5", "avg<2.5",
            "avg_c>2.5", "avg_c<2.5", "max_h", "max_d", "max_a"]
LEAGUES = ["ENG Premier League", "ESP La Liga", "ITA Serie A", "DEU Bundesliga 1", "FRA Ligue 1"]


def main() -> None:
    maps = pb.scrapers.get_example_team_name_mappings()
    fd = pb.scrapers.FootballData("ENG Premier League", "2025-2026", maps).get_fixtures()
    cols = set(fd.columns)
    print(f"football-data EPL 2025-26: {len(fd)} filas, {len(cols)} columnas")
    print("columnas esperadas ausentes:", [c for c in EXPECTED if c not in cols])
    print("columnas de cuotas presentes:", sorted(c for c in cols if c.startswith(("ps", "p>", "p<", "pc", "avg", "max"))))
    print(fd[["datetime", "team_home", "team_away", "goals_home", "goals_away"]].head(3).to_string())
    for c in ["psh", "psch", "p>2.5", "pc>2.5", "avg_h"]:
        if c in cols:
            print(f"cobertura {c}: {fd[c].notna().mean():.1%}")
    for lg in LEAGUES:
        time.sleep(2)
        try:
            df = pb.scrapers.FootballData(lg, "2024-2025", maps).get_fixtures()
            print(f"{lg} 2024-25: {len(df)} partidos; equipos: {sorted(set(df.team_home))}")
        except Exception as e:  # noqa: BLE001 - spike: registrar y seguir
            print(f"{lg}: ERROR {e}")
    time.sleep(2)
    us = pb.scrapers.Understat("ENG Premier League", "2024-2025").get_fixtures()
    print(f"Understat EPL 2024-25: {len(us)} filas; columnas: {sorted(us.columns)[:20]}")
    print(us[["datetime", "team_home", "team_away", "xg_home", "xg_away"]].head(3).to_string())


if __name__ == "__main__":
    main()

# Ejecutado en GitHub Actions (workflow spike-fase0).
