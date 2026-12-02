# Fase 1B — Valor de BetPlay frente al precio justo + simulado en vivo — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que el bot registre en el tiempo las cuotas de BetPlay y el precio justo del mercado afilado, detecte apuestas sencillas y combinadas con valor, las apueste en simulado con la cuota real de BetPlay, las liquide con resultados reales y publique un informe diario. Todo en GitHub Actions + Neon, a $0.

**Architecture:** Paquete `live` (calendario, snapshots, resultados) y paquete `engine` (precio justo, valor, combinadas, simulado y liquidación) sobre el esquema existente, con la migración `0002` (series temporales de cuotas y apuestas simuladas). Adaptadores aislados por fuente: `odds/kambi.py` (BetPlay), `odds/oddsapi.py` (The Odds API) e `ingest/espn.py` (calendario y resultados). Cada CLI (`snapshot`, `value`, `settle`, `report`) se ejecuta desde cron en `.github/workflows/live.yml`.

**Tech Stack:** Python ≥ 3.12, uv, SQLAlchemy 2, Alembic, httpx, penaltyblog (`devig` vía `core.odds`), pytest, ruff. PostgreSQL: Neon en producción y Docker en tests (puerto 5434).

**Spec:** [docs/superpowers/specs/2026-12-01-botapuestas-design.md](../specs/2026-12-01-botapuestas-design.md), §9, §9.5, §18 (manda §18 si hay conflicto). Investigación: [02](../../investigacion/02-betplay-cuotas.md), [03](../../investigacion/03-cobertura-datos.md) y [06](../../investigacion/06-hosting-plan-b.md). Registro de la 1A: [ledger](../ledgers/2026-12-01-fase1a-registro.md) (R6, R8 y la regla del push).

**Fuera de alcance:** combinadas del mismo partido, hándicap asiático y totales asiáticos, noticias (1C), Telegram (1D), panel (1E), mejoras del modelo (contracción jerárquica, Pi-rating, Elo).

## Global Constraints

- **Nunca** se coloca una apuesta real. Todo lo de este plan es simulado (`paper_*`).
- Fechas en UTC en la base de datos. Los informes muestran la hora de `America/Bogota`.
- Kambi: como mínimo 2 s entre peticiones, user-agent genérico y sin cookies ni sesión.
- ESPN: como mínimo 1,5 s entre peticiones.
- The Odds API: presupuesto con reserva. Si `x-requests-remaining` < **40**, no se hacen más barridos ese mes. Las llamadas usan `regions=eu` y `markets=h2h,totals`.
- Secretos solo por variables de entorno (`DATABASE_URL`, `ODDS_API_KEY`). Nunca en el repositorio, los logs ni los informes. El repositorio es público.
- Las fuentes en vivo **nunca crean equipos**. Un nombre no resuelto se registra y se informa (R6: siempre `match_in_competition` con `source=`).
- Precio justo:
  - Pinnacle sin margen (Shin) si está completo para el mercado.
  - Si no, el consenso: mediana de las probabilidades Shin por selección de las casas con el mercado completo, con al menos **3** casas, renormalizada.
  - Si no hay ninguno de los dos, no hay pick.
- Frescura:
  - Snapshot de BetPlay ≤ **30 min** antes del momento del pick.
  - Precio justo ≤ **90 min** antes del snapshot de BetPlay usado.
  - Partidos que empiezan entre **10 min** y **48 h** después.
- Umbrales y topes (spec §9, defaults en `engine/params.py`):

  | Nivel | EV mínimo | Otras condiciones | Stake (sobre la banca virtual vigente) |
  |---|---|---|---|
  | Sencilla | ≥ 0,03 | p ≥ 0,20, cuota ≤ 10 | Kelly ¼, tope 2 % |
  | Combinada media | — | 2–3 patas de partidos distintos, cuota 3–8, cada pata EV ≥ 0,02 | Kelly ¼, tope 1 % |
  | Combinada bomba | — | 4–8 patas, cuota 30–150, cada pata EV ≥ 0 | Kelly ¼ acotado a [0,25 %, 0,5 %] si EV > 0 |

  - La banca virtual inicial es **1.000.000 COP**.
  - Si no hay ninguna bomba con EV > 0, se informa la mejor marcada "⚠️ sin valor" y **no se simula** (decisión del usuario).
- Mercados de la 1B: `1x2`; `dc` y `dnb` (derivados del 1X2 justo); `ou` con línea 2.5. `btts` se lee de BetPlay, pero solo genera picks si hay precio justo de ese mercado. Las combinadas excluyen `dnb`.
- Liquidación con push: DNB con empate devuelve el stake. En una combinada, una pata con push vale cuota 1.
- Tests: `uv run pytest -q` en verde y `uv run ruff check .` limpio antes de cada commit. Los tests no usan red: trabajan con los fixtures de `tests/fixtures/live/`.

## Review Focus

1. **Nombres distintos por fuente** ("Atlético Nacional S.A", "Millonarios FC", "Independiente Medellín", "Wolverhampton Wanderers"…). Los no resueltos se informan y no se inventan equipos. Tests con los nombres reales de los fixtures (Task 5).
2. **Snapshots desfasados o de partidos distintos.** Un precio justo de hace 5 h no sirve contra BetPlay de ahora (frescura, Task 8). El mismo partido llega por 3 fuentes y debe acabar en un solo `Match` (Task 5).
3. **Partido aplazado o cancelado** (ESPN `STATUS_POSTPONED` o `STATUS_CANCELED`): las apuestas simuladas quedan `void` y se devuelve el stake (Task 11).
4. **The Odds API sin cuota o con error HTTP:** el barrido afilado se omite y BetPlay sigue. Sin precio justo no hay picks, pero tampoco caídas (Tasks 7 y 12).
5. **Reejecuciones del cron** (dos ejecuciones solapadas o repetidas): no se duplican apuestas simuladas, cuotas ni partidos. Hay que garantizar la idempotencia (Tasks 3, 10 y 12).

---

## Estructura de archivos

```text
migrations/versions/0002_live.py
src/botapuestas/
  db/models.py                 + OddsQuote, MatchExternal, PaperBet, PaperLeg, BankrollEntry
  core/settle.py               LegResult, settle_leg, settle_parlay_factor
  odds/kambi.py                KAMBI_PATHS, KambiEvent, Quote, parse_events, parse_offers, KambiClient
  odds/oddsapi.py              SPORT_KEYS, BookQuote, OddsApiEvent, parse_odds, OddsApiClient
  odds/fair.py                 FairPrice, fair_from_books, derive_outcomes
  ingest/espn.py               ESPN_SLUGS, EspnEvent, parse_scoreboard, EspnClient
  live/season.py               season_for
  live/fixtures.py             LiveMatchResolver
  live/snapshot.py             snapshot_betplay, snapshot_sharp, SnapshotStats
  live/results.py              update_results
  engine/params.py             StrategyParams (defaults del spec)
  engine/value.py              ValueCandidate, find_value
  engine/parlays.py            Parlay, build_parlays
  engine/paper.py              place_paper_bets, settle_paper_bets
  report/daily.py              render_daily_report
  cli.py                       + snapshot, value, settle, report
.github/workflows/live.yml · .github/workflows/backup.yml
tests/fixtures/live/           kambi_listview_epl.json, kambi_listview_col.json, kambi_betoffer_epl.json,
                               espn_scoreboard_eng_1.json, espn_scoreboard_col_1.json, oddsapi_epl.json (a mano)
```

---

### Task 1: Liquidación con push

**Files:** Create `src/botapuestas/core/settle.py`, `tests/core/test_settle.py`

**Interfaces:**

- Produces:
  - `class LegResult(StrEnum)` con los valores `WIN`, `LOSS`, `PUSH`, `VOID`.
  - `settle_leg(market: str, selection: str, line: float | None, home_goals: int, away_goals: int) -> LegResult`.
  - `leg_return_factor(result: LegResult, odds: float) -> float` (WIN → odds, PUSH/VOID → 1.0, LOSS → 0.0).
  - `parlay_return_factor(results_and_odds: Sequence[tuple[LegResult, float]]) -> float` (producto de los factores).
- Mercados: `1x2` (home|draw|away), `dc` (1x|12|x2), `dnb` (home|away; empate → PUSH), `ou` (over|under; un gol igual a la línea → PUSH, solo posible con líneas enteras) y `btts` (yes|no).
- Una línea de cuarto, mercado o selección desconocidos lanzan `ValueError`.

- [ ] **Step 1: Tests.**
  - `settle_leg("1x2","draw",None,1,1)` → WIN.
  - `("dc","x2",None,0,2)` → WIN.
  - `("dnb","home",None,2,2)` → PUSH.
  - `("ou","over",2.5,2,1)` → WIN.
  - `("ou","under",2.0,1,1)` → PUSH.
  - `("btts","no",None,3,0)` → WIN.
  - `leg_return_factor(PUSH, 3.1) == 1.0`.
  - `parlay_return_factor([(WIN,2.0),(PUSH,1.8),(WIN,1.5)]) == 3.0`.
  - Una LOSS → 0.0.
  - `ValueError` para `("ou","over",2.25,…)` y `("ah","home",-0.5,…)`.
- [ ] **Step 2–4:** FAIL → implementar → PASS.
- [ ] **Step 5:** Commit `feat: liquidación de patas con push`.

### Task 2: Migración 0002 — series de cuotas, vínculos externos y simulado

**Files:** Modify `src/botapuestas/db/models.py`. Create `migrations/versions/0002_live.py` and `tests/db/test_live_schema.py`.

**Interfaces (ORM, SQLAlchemy 2 con `Mapped`):**

- `OddsQuote(id, match_id FK, source: "betplay"|"oddsapi"|"espn", bookmaker: str, market: str, selection: str, line: float|None, odds: float, captured_at: tz)`
  - Unique `(match_id, source, bookmaker, market, selection, line, captured_at)` con `postgresql_nulls_not_distinct=True`.
  - Índice `(match_id, market, captured_at)`.
- `MatchExternal(id, match_id FK, source: "kambi"|"espn"|"oddsapi", external_id: str)`, unique `(source, external_id)`.
- `PaperBet(id, kind: "single"|"parlay", tier: "sencilla"|"media"|"bomba", placed_at: tz, stake: float, odds: float, prob: float, ev: float, signature: str UNIQUE, status: "open"|"won"|"lost"|"push"|"void" default "open", profit: float|None, clv: float|None, settled_at: tz|None)`.
- `PaperLeg(id, paper_bet_id FK, match_id FK, market, selection, line: float|None, odds: float, fair_prob: float, fair_push: float default 0, fair_source: "pinnacle"|"consensus", result: str|None, closing_fair_prob: float|None, closing_source: str|None)`.
- `BankrollEntry(id, at: tz, account: "virtual"|"real", delta: float, balance: float, paper_bet_id FK|None, note: str)`.

- [ ] **Step 1: Tests:**
  - `alembic upgrade head` crea las 5 tablas nuevas.
  - Dos `OddsQuote` idénticas (con `line` NULL) → `IntegrityError`.
  - El mismo `captured_at` con otra línea → OK.
  - Un `PaperBet.signature` duplicado → `IntegrityError`.
  - `downgrade -1` las elimina.
- [ ] **Step 2–4:** FAIL → implementar → PASS (la migración se autogenera y se revisa a mano).
- [ ] **Step 5:** Commit `feat: esquema en vivo (cuotas en serie temporal y simulado)`.

### Task 3: Adaptador BetPlay (Kambi)

**Files:** Create `src/botapuestas/odds/kambi.py` and `tests/odds/test_kambi.py`.

**Interfaces:**

- `KAMBI_PATHS: dict[str, str]`:

  | Código | Ruta |
  |---|---|
  | EPL | `football/england/premier_league` |
  | LALIGA | `football/spain/la_liga` |
  | SERIEA | `football/italy/serie_a` |
  | BUNDESLIGA | `football/germany/bundesliga` |
  | LIGUE1 | `football/france/ligue_1` |
  | UCL | `football/champions_league` |
  | COLPRIMERA | `football/colombia/liga_betplay_dimayor` |
  | LIBERTADORES | `football/copa_libertadores` |

- `@dataclass(frozen=True) KambiEvent(event_id: str, home: str, away: str, start_utc: datetime)`.
- `@dataclass(frozen=True) Quote(market: str, selection: str, line: float | None, odds: float)`.
- `parse_events(listview: dict) -> list[KambiEvent]`. Usa `event.homeName`, `event.awayName` y `event.start` (ISO Z). Ignora los eventos con `state` distinto de `NOT_STARTED`.
- `parse_offers(betoffer: dict) -> list[Quote]`. Solo `outcome.status == "OPEN"`; `odds/1000`; `line/1000`. Mapeo por `criterion.englishLabel` y `outcome.type`:

  | englishLabel | outcome.type → (market, selection) |
  |---|---|
  | `Full Time` | `OT_ONE`→1x2/home, `OT_CROSS`→1x2/draw, `OT_TWO`→1x2/away |
  | `Double Chance` | `OT_ONE_OR_CROSS`→dc/1x, `OT_ONE_OR_TWO`→dc/12, `OT_CROSS_OR_TWO`→dc/x2 |
  | `Draw No Bet` | `OT_ONE`→dnb/home, `OT_TWO`→dnb/away |
  | `Total Goals` | `OT_OVER`→ou/over, `OT_UNDER`→ou/under (con la línea) |
  | `Both Teams To Score` | `OT_YES`→btts/yes, `OT_NO`→btts/no |

  Cualquier otra etiqueta se ignora.
- `class KambiClient(http: httpx.Client, sleep: Callable[[float], None] = time.sleep)`:
  - `.listview(path) -> dict`
  - `.offers(event_id) -> dict`
  - Usa la base `https://us.offering-api.kambicdn.com/offering/v2018/betplay` con los parámetros `lang=es_CO&market=CO&client_id=200&channel_id=1`, `useCombined=true` en listView e `includeParticipants=true&onlyMain=false` en offers.
  - Espera ≥ 2 s antes de cada petición salvo la primera. Hace `raise_for_status`.

- [ ] **Step 1: Tests con fixtures:**
  - `parse_events(kambi_listview_epl.json)` devuelve una lista no vacía en la que todos tienen `start_utc` tz-aware. El primero coincide con `events[0].event` del fixture.
  - `parse_offers(kambi_betoffer_epl.json)` contiene exactamente 3 quotes `1x2`, 3 `dc`, 2 `dnb`, 2 `btts` y ≥ 2 `ou` con `line == 2.5`. Las cuotas, en decimal, coinciden con el fixture: el implementador lee el JSON y fija los valores en el test.
  - `KambiClient` con `httpx.MockTransport` llama `sleep(2.0)` entre la 2.ª y la 1.ª petición y usa la URL y los parámetros exactos.
- [ ] **Step 2–4:** FAIL → implementar → PASS.
- [ ] **Step 5:** Commit `feat: adaptador BetPlay (Kambi)`.

### Task 4: Adaptadores ESPN y The Odds API

**Files:** Create `src/botapuestas/ingest/espn.py`, `src/botapuestas/odds/oddsapi.py`, `tests/fixtures/live/oddsapi_epl.json` (a mano), `tests/ingest/test_espn.py` and `tests/odds/test_oddsapi.py`.

**Interfaces:**

- `ESPN_SLUGS`:

  | Código | Slug |
  |---|---|
  | EPL | `eng.1` |
  | LALIGA | `esp.1` |
  | SERIEA | `ita.1` |
  | BUNDESLIGA | `ger.1` |
  | LIGUE1 | `fra.1` |
  | UCL | `uefa.champions` |
  | COLPRIMERA | `col.1` |
  | LIBERTADORES | `conmebol.libertadores` |

- `EspnEvent(event_id: str, home: str, away: str, kickoff_utc: datetime, status: str, completed: bool, home_goals: int|None, away_goals: int|None)`.
  - Los goles solo se rellenan si `completed`.
  - `status` = `status.type.name`.
- `parse_scoreboard(d: dict) -> list[EspnEvent]` y `EspnClient(http, sleep).scoreboard(slug, day: date | None) -> dict`. Con `day`, pasa `dates=YYYYMMDD`. Espera 1,5 s entre peticiones.
- `SPORT_KEYS`:

  | Código | Clave |
  |---|---|
  | EPL | `soccer_epl` |
  | LALIGA | `soccer_spain_la_liga` |
  | SERIEA | `soccer_italy_serie_a` |
  | BUNDESLIGA | `soccer_germany_bundesliga` |
  | LIGUE1 | `soccer_france_ligue_one` |
  | UCL | `soccer_uefa_champs_league` |
  | LIBERTADORES | `soccer_conmebol_copa_libertadores` |
  | COLPRIMERA | `None` (no está verificado; se resuelve con `/v4/sports` cuando haya clave) |

- `BookQuote(bookmaker: str, market: str, selection: str, line: float|None, odds: float, last_update: datetime)` y `OddsApiEvent(event_id, home, away, commence_utc, quotes: list[BookQuote])`.
- `parse_odds(events: list[dict]) -> list[OddsApiEvent]`:
  - `h2h`: el outcome con nombre `home_team` → home, `away_team` → away, `"Draw"` → draw.
  - `totals`: `Over`/`Under` con `point` → `ou`.
  - Las demás claves se ignoran.
- `OddsApiClient(http, api_key, sleep).odds(sport_key) -> tuple[list[dict], int | None]`. Llama a `GET https://api.the-odds-api.com/v4/sports/{key}/odds` con `regions=eu&markets=h2h,totals&oddsFormat=decimal&dateFormat=iso`. Devuelve `x-requests-remaining` como int. La clave nunca aparece en logs ni excepciones: hay que enmascararla en `repr` y en los mensajes de error.
- El fixture `oddsapi_epl.json` sigue el formato v4 documentado: 2 eventos con los nombres de equipo de `kambi_listview_epl.json`, 4 casas (`pinnacle`, `betfair_ex_eu`, `unibet_eu`, `williamhill`) y los mercados `h2h` y `totals` (2.5).

- [ ] **Step 1: Tests:**
  - ESPN: con los fixtures, todos `completed=False` y goles `None`. Con una copia modificada a `STATUS_FULL_TIME`, `completed=True` y scores `"2"`/`"1"`, los goles valen 2 y 1. Un `STATUS_POSTPONED` se conserva en `status`.
  - The Odds API: `parse_odds(fixture)` da 2 eventos, cada uno con 4×3 quotes `1x2` y 4×2 quotes `ou` 2.5. Con `MockTransport`, `remaining` se lee de la cabecera y la clave no aparece en `str(exc)` ante un 401.
- [ ] **Step 2–4:** FAIL → implementar → PASS.
- [ ] **Step 5:** Commit `feat: adaptadores ESPN y The Odds API`.

### Task 5: Resolución de partidos en vivo (un solo `Match` por partido)

**Files:** Create `src/botapuestas/live/season.py`, `src/botapuestas/live/fixtures.py`, `tests/live/test_fixtures.py`. Modify `src/botapuestas/data/source_aliases.json` (and `team_aliases.json` if needed).

**Interfaces:**

- `season_for(comp_code: str, kickoff_utc: datetime) -> str`:
  - Competiciones europeas (top-5 y UCL): `"YYYY-YYYY+1"`, con cambio de temporada el 1 de julio.
  - COLPRIMERA y LIBERTADORES: `"YYYY"`.
- `class LiveMatchResolver(session: Session, matcher: TeamMatcher)`:
  - `.resolve(comp_code, home_raw, away_raw, kickoff_utc, source, external_id) -> Match | None`.
  - Resuelve cada nombre con `match_in_competition(matcher, name, known=<canónicos de equipos con partidos en esa competición>, source=<"betplay"|"espn"|"oddsapi">)`.
  - Si no resuelve, devuelve `None` y añade el nombre crudo a `.unresolved: set[tuple[str, str]]` (fuente y nombre). **No crea `Team`**.
  - Busca un `Match` con la misma competición, el mismo local y visitante, y `|kickoff − x| ≤ 36 h`. Si no hay ninguno, lo crea con `season_for` y R8 (`match_date` derivada de UTC).
  - Si encuentra el partido y el `kickoff` difiere, lo actualiza a la hora de la fuente más reciente.
  - Hace upsert de `MatchExternal(source_key, external_id)`, donde `source_key` es `kambi`, `espn` u `oddsapi`.
- Alias por fuente: amplía `source_aliases.json` con las claves `betplay`, `espn` y `oddsapi` para que **todos** los nombres de equipo de los 5 fixtures de `tests/fixtures/live/` resuelvan. El EPL de BetPlay y ESPN y la Liga BetPlay incluyen "Atlético Nacional S.A", "Millonarios FC", "Once Caldas Manizales", "Independiente Medellín", "Atlético Nacional" e "Independiente Santa Fe".

- [ ] **Step 1: Tests (`db_session`):**
  - Con los equipos de EPL y COLPRIMERA ya creados, todos los nombres de los fixtures resuelven y `unresolved` queda vacío.
  - El mismo partido por Kambi y luego por ESPN, con el kickoff desplazado 5 min, da un solo `Match` y dos `MatchExternal`.
  - Un nombre inventado → `None`, aparece en `unresolved` y no se crea ningún `Team`.
  - `season_for("EPL", 2026-12-02)` → `"2026-2027"`.
  - `season_for("EPL", 2026-06-15)` → `"2025-2026"`.
  - `season_for("COLPRIMERA", 2026-12-02)` → `"2026"`.
- [ ] **Step 2–4:** FAIL → implementar → PASS.
- [ ] **Step 5:** Commit `feat: resolución de partidos en vivo sin duplicados`.

### Task 6: Precio justo

**Files:** Create `src/botapuestas/odds/fair.py` and `tests/odds/test_fair.py`.

**Interfaces:**

- `@dataclass(frozen=True) FairPrice(probs: dict[str, float], source: Literal["pinnacle","consensus"], n_books: int)`.
- `fair_from_books(books: dict[str, dict[str, float]], selections: Sequence[str], min_books: int = 3) -> FairPrice | None`:
  - Si el libro `pinnacle` está completo, devuelve `devig` Shin de Pinnacle.
  - Si no, calcula la mediana por selección de `devig` Shin de cada libro completo, siempre que haya al menos `min_books`, y renormaliza.
  - En cualquier otro caso devuelve `None`.
- `derive_outcomes(p1x2: dict[str,float] | None, pou: dict[float, dict[str,float]]) -> dict[tuple[str,str,float|None], Outcome]` (reutiliza `models.markets.Outcome`). Produce:
  - `1x2:*`;
  - `dc:1x = h+d`, `dc:12 = h+a`, `dc:x2 = d+a`;
  - `dnb:home = Outcome(h, push=d)`, `dnb:away = Outcome(a, push=d)`;
  - `ou:{line}:over|under`.

- [ ] **Step 1: Tests:**
  - Con Pinnacle completo, el resultado es igual a `devig([…])` de Pinnacle y `source == "pinnacle"`.
  - Sin Pinnacle y con 3 libros, la mediana renormalizada (suma 1) usa `source == "consensus"` y `n_books == 3`.
  - Con 2 libros → `None`.
  - Un libro incompleto se ignora.
  - `dc:1x` es igual a `h+d`.
  - `dnb:home` es igual a `Outcome(h, d)`.
- [ ] **Step 2–4:** FAIL → implementar → PASS.
- [ ] **Step 5:** Commit `feat: precio justo (Pinnacle o consenso)`.

### Task 7: Snapshots en vivo (BetPlay y afilado) con presupuesto

**Files:** Create `src/botapuestas/live/snapshot.py` and `tests/live/test_snapshot.py`.

**Interfaces:**

- `@dataclass SnapshotStats(matches: int, quotes: int, unresolved: list[str], skipped_reason: str | None)`.
- `snapshot_betplay(session, comps: list[str], client: KambiClient, resolver: LiveMatchResolver, now: datetime, horizon_h: int = 48) -> SnapshotStats`:
  - Por cada competición: `listview`, `parse_events`, y para cada evento con `now < start ≤ now + horizon` resuelve el partido, pide `offers` y hace `parse_offers`.
  - Inserta `OddsQuote(source="betplay", bookmaker="betplay", captured_at=now)` con `ON CONFLICT DO NOTHING`.
  - Un error HTTP en una competición se registra y se continúa con la siguiente.
- `snapshot_sharp(session, comps, client: OddsApiClient, resolver, now, reserve: int = 40) -> SnapshotStats`:
  - Solo barre las competiciones con `SPORT_KEYS[c]` no nulo **y** con algún `Match` con `now < kickoff ≤ now + 36h` en la base de datos.
  - Antes de cada llamada mira el último `remaining` conocido. Si es menor que `reserve`, devuelve `skipped_reason="presupuesto"`.
  - Inserta `OddsQuote(source="oddsapi", bookmaker=<clave de la casa>, captured_at=now)`.
  - Guarda `remaining` en una fila `ModelRun(kind="oddsapi_budget", competition_code="ALL", params={}, metrics={"remaining": n})`, así que no hace falta otra tabla.
  - Un 401, 429 u otro error HTTP → `skipped_reason="error: <código>"` sin la clave.

- [ ] **Step 1: Tests** (`db_session`, clientes con `MockTransport` sirviendo los fixtures):
  - Un barrido de BetPlay EPL crea partidos y cuotas.
  - Repetirlo con el mismo `now` no duplica nada (`quotes` 0 la segunda vez).
  - Con otro `now`, se añaden filas (serie temporal).
  - Con `remaining=39` antes de la llamada, no se llama a la API y devuelve `skipped_reason == "presupuesto"`.
  - Un 429 de The Odds API no lanza excepción y BetPlay sigue funcionando.
  - Un nombre no resuelto aparece en `unresolved`.
- [ ] **Step 2–4:** FAIL → implementar → PASS.
- [ ] **Step 5:** Commit `feat: snapshots en vivo con presupuesto de The Odds API`.

### Task 8: Detector de valor (sencillas)

**Files:** Create `src/botapuestas/engine/params.py`, `src/botapuestas/engine/value.py`, `tests/engine/test_value.py`.

**Interfaces:**

- `@dataclass(frozen=True) StrategyParams`, con los defaults de Global Constraints:
  - `single_min_ev=0.03`, `single_min_prob=0.20`, `single_max_odds=10.0`;
  - `media_leg_min_ev=0.02`, `media_odds=(3.0, 8.0)`, `media_legs=(2, 3)`;
  - `bomba_leg_min_ev=0.0`, `bomba_odds=(30.0, 150.0)`, `bomba_legs=(4, 8)`;
  - `betplay_max_age_min=30`, `fair_max_age_min=90`;
  - `min_lead_min=10`, `horizon_h=48`;
  - `kelly_fraction=0.25`, `single_cap=0.02`, `media_cap=0.01`, `bomba_min=0.0025`, `bomba_cap=0.005`;
  - `min_books=3`, `bankroll_initial=1_000_000`.
- `@dataclass(frozen=True) ValueCandidate(match_id, competition_code, kickoff_utc, market, selection, line, odds, fair: Outcome, fair_source, ev)`.
- `find_value(session, now, params) -> list[ValueCandidate]`:
  - Para cada partido en la ventana [`now + min_lead`, `now + horizon`], toma el último snapshot de BetPlay con antigüedad ≤ `betplay_max_age_min` y, para cada familia (`1x2` y `ou` 2.5), el último barrido de The Odds API (todas las casas de ese `captured_at`) con antigüedad ≤ `fair_max_age_min` respecto del snapshot de BetPlay.
  - Calcula `fair_from_books` → `derive_outcomes`.
  - `ev = expected_value(fair.win, odds, fair.push)`. Es candidato si `ev ≥ single_min_ev`, `fair.win ≥ single_min_prob` y `odds ≤ single_max_odds`.
  - Deja una por (partido, familia), la de mayor EV. Las familias son `1x2` (incluye `dc` y `dnb`) y `ou`.
  - El orden es estable: EV descendente y después `match_id`.

- [ ] **Step 1: Tests** (`db_session`, cuotas insertadas a mano):
  - Partido con Pinnacle 1X2 justo (0,50 / 0,25 / 0,25) y BetPlay home a 2,20 → candidato home con `ev = 0.10`.
  - Mismo partido con el precio justo 120 min más antiguo que BetPlay → sin candidatos.
  - BetPlay de hace 40 min → sin candidatos.
  - Partido que empieza en 5 min → excluido.
  - DNB home a 1,50 con justo (0,5 / d 0,25 / 0,25) → `ev = 0.5·1.5 + 0.25 − 1 = 0.0` → no es candidato.
  - Dos candidatos en la misma familia → queda solo el de mayor EV.
- [ ] **Step 2–4:** FAIL → implementar → PASS.
- [ ] **Step 5:** Commit `feat: detector de valor BetPlay vs precio justo`.

### Task 9: Combinadas (media y bomba)

**Files:** Create `src/botapuestas/engine/parlays.py` and `tests/engine/test_parlays.py`.

**Interfaces:**

- `@dataclass(frozen=True) Parlay(legs: tuple[ValueCandidate, ...], odds: float, prob: float, ev: float, tier: Literal["media","bomba"], has_value: bool)`.
- `build_parlays(candidates: list[ValueCandidate], all_options: list[ValueCandidate], params) -> list[Parlay]`.
  - `candidates` son las patas con EV ≥ el umbral del nivel.
  - `all_options` son todas las selecciones evaluadas, con EV de cualquier signo, para la bomba "sin valor".
  - Reglas:
    - partidos distintos y sin `dnb`;
    - `prob` y `odds` son el producto de las patas;
    - `ev = prob·odds − 1`.
  - Media: la mejor combinación de 2 o 3 patas con cuota en [3, 8] y EV máximo, tomando las 12 de mayor EV.
  - Bomba:
    - la mejor combinación de 4 a 8 patas con cuota en [30, 150] y EV > 0, tomando las 12 de mayor EV;
    - si no existe, la combinación de `all_options` con cuota en rango y **mayor probabilidad**, con `has_value=False`.
  - Determinista ante empates (ordenando por `match_id` y luego `market`).

- [ ] **Step 1: Tests (candidatos sintéticos):**
  - 3 patas EV +5 % con cuota 1,9 → la media elegida es la de 3 patas: cuota 6,859 y EV 1,05³ − 1 = 0,157625, mayor que el 0,1025 de cualquier pareja.
  - Dos patas del mismo partido nunca van juntas.
  - Sin patas con EV > 0 para la bomba → una bomba `has_value=False` con cuota en rango.
  - Sin opciones suficientes → no hay bomba.
- [ ] **Step 2–4:** FAIL → implementar → PASS.
- [ ] **Step 5:** Commit `feat: combinadas media y bomba`.

### Task 10: Simulado: colocación idempotente

**Files:** Create `src/botapuestas/engine/paper.py` (placement part) and `tests/engine/test_paper_place.py`.

**Interfaces:**

- `current_bankroll(session, account="virtual") -> float`. Es el último `balance` o `params.bankroll_initial`.
- `place_paper_bets(session, singles: list[ValueCandidate], parlays: list[Parlay], now, params) -> list[PaperBet]`:
  - Stake de las sencillas: `kelly_stake(win, odds, bank, fraction, cap=single_cap, push_prob=push)`.
  - Stake de la media: Kelly sobre (`prob`, `odds`) con tope `media_cap`.
  - Stake de la bomba: Kelly acotado a [`bomba_min`, `bomba_cap`] × banca, solo si `has_value`.
  - Las combinadas sin valor no se colocan.
  - `signature` = sha1 de `tier` + las patas ordenadas (`match_id`, `market`, `selection`, `line`). Si ya existe, no se coloca de nuevo (idempotencia; ON CONFLICT DO NOTHING).
  - Cada apuesta colocada descuenta el stake en `BankrollEntry(account="virtual", delta=-stake)`.
  - Stake < 1 COP → no se coloca.

- [ ] **Step 1: Tests:**
  - Una sencilla home EV 0,10 a 2,20 con banca de 1.000.000 → `stake == kelly_stake(0.5, 2.2, 1e6)` y saldo 1e6 − stake.
  - Volver a colocar el mismo candidato → 0 apuestas nuevas.
  - Una bomba `has_value=False` → no se coloca.
  - Una media → stake ≤ 1 % de la banca.
- [ ] **Step 2–4:** FAIL → implementar → PASS.
- [ ] **Step 5:** Commit `feat: colocación de apuestas simuladas idempotente`.

### Task 11: Resultados y liquidación con CLV

**Files:** Create `src/botapuestas/live/results.py`. Modify `src/botapuestas/engine/paper.py` (settle part). Create `tests/live/test_results.py` and `tests/engine/test_paper_settle.py`.

**Interfaces:**

- `update_results(session, comps, client: EspnClient, resolver, today: date, days_back: int = 3) -> int`:
  - Recorre el scoreboard de los días de `today − days_back` a `today` y resuelve cada partido (fuente `espn`).
  - Si `completed`: guarda los goles y `status="finished"`.
  - Si `STATUS_POSTPONED` o `STATUS_CANCELED`: `status="postponed"` o `"canceled"`.
  - Devuelve el número de partidos actualizados.
- `settle_paper_bets(session, now) -> SettleStats(settled: int, voided: int)`:
  - Para cada `PaperBet` abierta cuyos partidos estén todos `finished`, `postponed` o `canceled`, liquida las patas con `settle_leg`.
  - Una pata de un partido aplazado o cancelado queda `VOID`, que vale factor 1 en las combinadas y devuelve el stake en las sencillas.
  - `profit = stake·factor − stake`. Estado:
    - `won` si factor > 1;
    - `push` si factor = 1 y no todas las patas son VOID;
    - `void` si todas son VOID;
    - `lost` si factor = 0.
  - Entrada en `BankrollEntry` de `+stake·factor`.
  - CLV por pata: el precio justo de cierre sale del último barrido de The Odds API **antes del kickoff** (Pinnacle o consenso). Si falta, del último snapshot de BetPlay antes del kickoff con `devig`, con `closing_source="betplay"`.
  - `leg.clv = odds·closing_fair_win + closing_push − 1`. El CLV de la apuesta es `∏(1+clv_i) − 1` si todas las patas tienen CLV; si no, `None`.

- [ ] **Step 1: Tests:**
  - ESPN `STATUS_FULL_TIME` 2-1 → `finished` y goles guardados.
  - `STATUS_POSTPONED` → `postponed`.
  - Sencilla home ganada a 2,2 con stake 20.000 → profit 24.000 y saldo correcto.
  - DNB con empate → `push` y se devuelve el stake.
  - Combinada con una pata de un partido aplazado → esa pata vale 1 y el resto se liquida normalmente.
  - CLV de una pata a 2,2 con cierre justo 0,48 → `0.056`.
  - Sin cierre de The Odds API, se usa el de BetPlay con `closing_source="betplay"`.
  - Liquidar dos veces no repite nada.
- [ ] **Step 2–4:** FAIL → implementar → PASS.
- [ ] **Step 5:** Commit `feat: resultados (ESPN) y liquidación con push, void y CLV`.

### Task 12: Informe diario y CLI en vivo

**Files:** Create `src/botapuestas/report/daily.py`. Modify `src/botapuestas/cli.py`. Create `tests/report/test_daily.py` and `tests/test_cli_live.py`.

**Interfaces:**

- `render_daily_report(session, now, params, bomba_without_value: Parlay | None) -> str`. Markdown en español, con hora de Bogotá. Secciones:
  1. **Picks de hoy**: tabla de sencillas (partido, mercado, cuota de BetPlay, probabilidad justa, EV, stake y fuente del precio justo), combinada media y combinada bomba. Si la bomba no tiene valor, se muestra "⚠️ sin valor: a la larga pierde un X %, acierta 1 de cada N".
  2. **Banca virtual**: saldo, P/L del día y P/L acumulado.
  3. **Rendimiento acumulado por competición, mercado y nivel**: n, acierto, ROI, CLV medio con IC90 (`mean_ci`) y estado (`segment_status(n, clvs, ll, ll)`). El criterio de log-loss se da por cumplido porque el precio es el del mercado; hay que documentarlo.
  4. **Avisos**: nombres no resueltos, presupuesto restante de The Odds API y competiciones sin precio justo.
- Comandos Typer, todos con `--competitions` (por defecto las 8):
  - `snapshot [--sharp/--no-sharp]`: BetPlay siempre; afilado solo con `--sharp` y si hay `ODDS_API_KEY`.
  - `value`: `find_value` + `build_parlays` + `place_paper_bets`; imprime el resumen.
  - `settle`: `update_results` + `settle_paper_bets`.
  - `report [--out FILE]`: escribe el Markdown y, si existe `GITHUB_STEP_SUMMARY`, lo añade también ahí.
  - Mensajes en español. Sin `ODDS_API_KEY`, `--sharp` imprime un aviso y continúa.

- [ ] **Step 1: Tests:**
  - Con picks y apuestas sembrados, el informe contiene las secciones, `| EPL |` y "⚠️ sin valor" cuando corresponde.
  - La clave de The Odds API nunca aparece en la salida, ni siquiera inyectándola por variable de entorno.
  - CLI con `CliRunner` y adaptadores falsos (monkeypatch de los clientes): `snapshot` → `value` → `settle` → `report` de punta a punta sobre `db_session`. Ejecutar `value` dos veces no duplica apuestas.
- [ ] **Step 2–4:** FAIL → implementar → PASS.
- [ ] **Step 5:** Commit `feat: informe diario y comandos en vivo`.

### Task 13: Orquestación en GitHub Actions y copia de seguridad

**Files:** Create `.github/workflows/live.yml`, `.github/workflows/backup.yml` and `tests/test_workflows.py`.

- `live.yml`:
  - Triggers `schedule` y `workflow_dispatch`; `concurrency: {group: live, cancel-in-progress: false}`; `permissions: contents: read`; `timeout-minutes: 30`.
  - Variables de entorno desde los secretos: `DATABASE_URL`, `ODDS_API_KEY`.
  - Pasos comunes: checkout, setup-uv, `uv sync --frozen` y `uv run alembic upgrade head`.
  - Crons (UTC) y qué ejecuta cada uno, según `github.event.schedule`:

    | Cron | Ejecuta |
    |---|---|
    | `*/30 * * * *` | `snapshot --no-sharp` y `value` |
    | `5 13,21 * * *` | `snapshot --sharp` y `value` |
    | `20 * * * *` | `settle` |
    | `0 14 * * *` | `report --out reports/daily.md` y subida del artefacto `daily-report` |

  - Con `workflow_dispatch` se ejecuta todo en orden.
- `backup.yml`: cron diario `30 6 * * *`. Ejecuta `pg_dump "$DATABASE_URL" | gzip | gpg --batch --symmetric --cipher-algo AES256 --passphrase "$BACKUP_PASSPHRASE"` y sube el artefacto `db-backup` con `retention-days: 30`. Sin `BACKUP_PASSPHRASE`, el job falla con un mensaje claro y **no sube nada sin cifrar**.
- [ ] **Step 1: Tests** (`tests/test_workflows.py`, con `pyyaml` como dependencia de desarrollo):
  - Ambos YAML cargan.
  - Los 4 crons existen.
  - Cada `if:` referencia exactamente uno de los crons.
  - Los comandos usados existen (`--help` exit 0).
  - Ningún paso imprime los secretos (no hay `echo $` de variables secretas).
  - El artefacto de la copia solo sube el `.gpg`.
- [ ] **Step 2–4:** FAIL → implementar → PASS.
- [ ] **Step 5:** Commit `ci: orquestación en vivo y copia cifrada`.

### Task 14: Puesta en marcha (acciones del usuario y primera ejecución)

- [ ] **Step 1:** El usuario crea la cuenta de The Odds API y un proyecto en Neon, y deja `ODDS_API_KEY`, `DATABASE_URL` y `BACKUP_PASSPHRASE` en `.env`.
  - El controlador sube los secretos con `gh secret set` **solo con permiso explícito del usuario**; si no, le da los 3 comandos para ejecutarlos él.
- [ ] **Step 2:** Verificación con la clave real (controlador, desde el PC):
  - `GET /v4/sports` (gratis) para confirmar los `SPORT_KEYS` y si existe una clave para la Liga BetPlay;
  - una llamada `odds` de EPL para confirmar si `pinnacle` aparece en la región `eu`.
  - Actualizar `SPORT_KEYS` y el spec §18 con lo encontrado.
- [ ] **Step 3:** Ejecutar `live.yml` con `workflow_dispatch`, revisar el log y el informe, y ajustar los nombres no resueltos (alias por fuente) hasta que no quede ninguno en las 8 competiciones con partidos.
- [ ] **Step 4:** Presentar al usuario el primer informe diario y el estado del presupuesto.
