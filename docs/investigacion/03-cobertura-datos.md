# Spike 03 — Cobertura de datos por competición

- **Fecha:** 2026-12-02
- **Scripts:**
  - `spikes/coverage/api_football.py`: 18 llamadas de las 100 diarias.
  - `spikes/coverage/espn.py`.
  - `spikes/coverage/check_fd_understat.py` y `dump_team_names.py`, ejecutados en GitHub Actions.

## Hallazgos

| Fuente | Qué da | Limitación clave |
|---|---|---|
| **football-data.co.uk** (vía penaltyblog) | Resultados y cuotas pre/cierre de Pinnacle, media y máxima para 1X2, O/U 2.5 y AH. Solo las 5 grandes ligas | No cubre UCL, Liga BetPlay ni Libertadores. Desde la red del usuario está bloqueado por DNS (desde Actions funciona) |
| **Understat** (vía penaltyblog) | xG de las 5 grandes | ❌ Roto (`JSONDecodeError`) |
| **API-Football (plan gratis)** | Partidos, estadísticas con **xG**, alineaciones y lesiones. UCL y Libertadores con cobertura completa | ❌ **Solo temporadas 2022–2024**; no sirve para la temporada actual. Además 10 peticiones/min y 100/día. La Liga BetPlay (id 239) no devolvió temporadas en el plan gratis |
| **ESPN API pública** (`site.api.espn.com/apis/site/v2/sports/soccer/{liga}`) | **Temporada actual** de `col.1`, `conmebol.libertadores`, `uefa.champions`, `eng.1`, `esp.1`… Por partido: alineaciones/convocados (`rosters`, 45–46 jugadores cuando están publicados), `news`, `odds`, `lastFiveGames`, `keyEvents`. Sin clave | Sin xG. Las lesiones no venían en el resumen de los partidos probados; hay que buscarlas en endpoints de equipo o en noticias |
| **BetPlay (Kambi)** | Calendario y cuotas actuales de las 8 competiciones, 733 mercados por partido | Sin datos estadísticos |

## Veredicto

- **5 grandes ligas:**
  - Histórico y modelo: football-data.
  - Calendario, alineaciones y noticias en vivo: ESPN.
  - Cuotas: BetPlay.
  - xG: pendiente de nueva fuente, porque Understat está roto.
- **Champions y Libertadores:**
  - Histórico de 2022 a 2024 con xG: API-Football, descargando poco a poco (≤ 90 llamadas al día).
  - Temporada actual: resultados y alineaciones de ESPN; cuotas de BetPlay.
  - Modelo: goles más Elo (spec §8.3), y xG solo en el histórico.
- **Liga BetPlay:**
  - Resultados actuales: ESPN `col.1`.
  - Cuotas: BetPlay.
  - Sin xG gratis, así que el modelo es solo de goles más Elo.
  - Sin histórico de cuotas de cierre de Pinnacle: CLV contra el consenso o el cierre de BetPlay (spec §9.5, puntos 3 y 4).
  - El histórico de resultados hay que reconstruirlo desde ESPN (por fecha) u OddsHarvester. **Queda por verificar en el plan 1B.**
- **Presupuesto de llamadas:**
  - ESPN no tiene límite publicado: caché y como mucho 1 petición cada 2 s.
  - API-Football solo para el relleno histórico.

## Impacto en el plan

- 1B: añadir el adaptador de ESPN (calendario, alineaciones, noticias) y el de BetPlay/Kambi (cuotas).
- 1C (noticias): las `news` de ESPN por partido son una fuente estructurada además de los RSS.
- Activar las competiciones sudamericanas solo tras verificar el histórico de resultados (spec §8.1).
