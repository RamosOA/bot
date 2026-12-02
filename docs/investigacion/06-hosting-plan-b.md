# Spike 06 — Hosting plan B (sin tarjeta)

- **Fecha:** 2026-12-02
- **Contexto:** el usuario no tiene tarjeta de crédito y Oracle Cloud la exige. Se aplica el plan B (spec §4).

## Repositorio

- Repositorio público: `RamosOA/bot`, en formato SHA-1.
  - El primer intento se creó en SHA-256 y GitHub Actions no lo soporta: no se disparó ningún workflow. Hubo que recrearlo.
- Los commits usan el correo *noreply* de GitHub, para no exponer el correo personal.
- Los secretos irán en GitHub Secrets, nunca en el repositorio.

## Resultados del workflow `spike-fase0` (run 46934456951)

- **Runner:** Azure westus3 (EE. UU.), Ubuntu 26.04.
- **BetPlay (Kambi):** responde HTTP 200 desde EE. UU. Detalle en [02-betplay-cuotas.md](02-betplay-cuotas.md).
- **football-data.co.uk:** se descarga sin problemas desde Actions. El bloqueo era del DNS del ISP del usuario.
  - **Todas** las columnas de `FD_ODDS_COLUMNS` existen con el nombre exacto: `psh/psd/psa`, `psch/pscd/psca`, `p>2.5/p<2.5`, `pc>2.5/pc<2.5`, `avg_*`, `avg_c*`, `max_*`. R9 y R13 quedan verificadas.
  - También hay columnas de hándicap asiático (`pcahh`, `avg_ahh`, `max_cahh`…) para cuando se use AH.
  - EPL 2025-26: 380 filas. La cobertura de Pinnacle es del 55,3 %, que corresponde a los partidos ya jugados de la temporada en curso.
  - Nombres de equipos de 2024-25 por liga: ver el log del run. Sirven de entrada para ampliar `team_aliases.json` (R10).
    - Ejemplos que faltaban: Ipswich, Leicester City, Southampton, Las Palmas, Leganes, Valladolid, Empoli, Monza, Venezia, Bochum, Holstein Kiel, Montpellier, Reims, St Etienne.
- **Understat:** ❌ falla. `penaltyblog.scrapers.Understat(...).get_fixtures()` lanza `JSONDecodeError`, porque la respuesta no es JSON. Understat cambió su web o bloquea el acceso automatizado.

## Impacto en el plan

1. La ejecución real de la Fase 1A (ingest, tune y backtest) puede hacerse en Actions, con PostgreSQL como servicio del job. No hace falta Neon para el primer informe.
2. **Fuente de xG:** el modelo funciona sin xG (`alpha_goals = 1.0`, solo goles), así que el primer informe puede salir sin Understat. Antes de reactivar el xG hay que investigar:
   - si Understat se recupera con otra forma de acceso legítima, sin evasión de protecciones;
   - o buscar una fuente alternativa (FotMob, FBref, u otras).
3. Hay que completar R10, es decir, ampliar los alias con todos los equipos de 2019-20 a 2025-26, antes del `ingest-history` real. Si no, el comando termina con error a propósito.

## Spike OddsHarvester desde Actions (2026-12-02, run 46949591578)

- `oddsharvester upcoming` para EPL y Liga BetPlay: **0 de 16 partidos**. OddsPortal devuelve **HTTP 429** y `ERR_HTTP_RESPONSE_CODE_FAILURE` a los runners de GitHub (Azure).
- **Veredicto:** OddsHarvester no es viable desde la nube. No se intentará esquivar el bloqueo (spec, anti-objetivos).
- **Alternativa adoptada para el precio justo:** The Odds API (plan gratis, sin tarjeta, 500 créditos al mes).
  - Una llamada por competición y mercado devuelve todas las casas de una región.
  - Se usa el consenso sin margen de las casas, o Pinnacle si la región la incluye.
  - El presupuesto se reparte en barridos diarios.
  - ESPN (campo `odds`) aporta una casa más al consenso sin coste.
