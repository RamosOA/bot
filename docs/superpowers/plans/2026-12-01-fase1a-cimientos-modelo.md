# Fase 1A — Cimientos, datos y modelo de fútbol — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Un paquete Python que descarga el histórico de las 5 grandes ligas a PostgreSQL, ajusta modelos Dixon-Coles (goles) + xG ponderados en el tiempo, los combina con el mercado sin margen, los calibra y produce un **informe de backtest walk-forward** con log-loss, CLV, ROI y estado de validación por segmento.

**Architecture:** Paquete `botapuestas` (layout `src/`) con módulos por responsabilidad: `core` (nombres, cuotas), `db` (SQLAlchemy + Alembic), `ingest` (penaltyblog scrapers con caché), `models` (goles, xG, mercados, mezcla, calibración), `backtest` (walk-forward, métricas, simulación, informe) y `cli` (Typer). Todo el cálculo es puro y testeable; la BD es la fuente de verdad que reutilizarán los planes 1B–1E.

**Tech Stack:** Python ≥ 3.12, uv, penaltyblog, pandas, numpy, scipy, scikit-learn, SQLAlchemy 2, Alembic, psycopg 3, pydantic-settings, rapidfuzz, unidecode, Typer, pytest, ruff, PostgreSQL 16 (Docker Compose).

**Spec:** [docs/superpowers/specs/2026-12-01-botapuestas-design.md](../specs/2026-12-01-botapuestas-design.md) (secciones 6, 7, 8, 8.1, 9.1, 9.2, 9.5, 13)

**Fuera de alcance (planes posteriores):** Elo y competiciones UCL/Liga BetPlay/Libertadores (dependen del spike 03), cuotas BetPlay y motor de picks/combinadas/paper trading (1B), noticias (1C), Telegram (1D), panel y despliegue (1E).

## Global Constraints

- Python `>=3.12`; gestor `uv`; código en inglés, textos al usuario en español.
- Fechas almacenadas en UTC; la "fecha del partido" para walk-forward es la fecha UTC del inicio.
- Sin fugas de información: un modelo usado para predecir un partido en la fecha D solo ve partidos con fecha **estrictamente < D** y cuotas de cierre nunca entran como input del modelo (solo para CLV y evaluación).
- Quitar margen con **Shin** por defecto (`power` como alternativa) — spec 8.5.
- Kelly **¼** con tope **2 %** por sencilla; banca virtual por defecto **1.000.000 COP** — spec 9.2, 9.4.
- Estado de segmento (spec 8.1): `validado` si n ≥ **150**, CLV medio con IC 90 % > 0 y log-loss modelo ≤ log-loss mercado + **0,005**; `pausado` si n ≥ **100** e IC 90 % del CLV < 0; si no, `en_prueba`.
- Scraping: caché en disco obligatoria (`data/cache/`), ≥ 2 s entre peticiones a una misma web, sin evasión de anti-bot.
- Secretos y `DATABASE_URL` solo vía `.env` (nunca en git).
- Tests: `uv run pytest` verde y `uv run ruff check .` limpio antes de cada commit.

## Review Focus

1. **Nombres distintos entre fuentes** (football-data "Man United" vs Understat "Manchester United", tildes): el xG no debe perderse en silencio → `attach_xg` cuenta y reporta los no emparejados (test en Task 6).
2. **Cuotas vacías o NaN** en filas de football-data: se omite esa cuota, no se cae la ingesta ni la simulación (tests en Task 5 y Task 14).
3. **Equipo recién ascendido sin historial** en la ventana de entrenamiento: la predicción se omite con motivo `sin_historial`, no excepción (test en Task 13).
4. **Partidos del mismo día que el corte**: el ajuste con `as_of=D` excluye partidos de D (test de fuga en Task 7 y Task 13).
5. **Cuotas inválidas** (≤ 1.0, NaN, lista vacía): `devig` y `expected_value` lanzan `ValueError` claro (test en Task 3).

---

## Estructura de archivos

```text
pyproject.toml · docker-compose.yml · .env.example · alembic.ini
migrations/                      env.py, versions/0001_initial.py
src/botapuestas/
  config.py                      Settings
  cli.py                         Typer app: ingest-history, tune, backtest
  core/names.py                  normalize_name
  core/matching.py               TeamMatcher, MatchResult
  core/odds.py                   devig, expected_value, kelly_fraction, kelly_stake
  core/competitions.py           Competition, COMPETITIONS
  data/team_aliases.json         alias semilla
  db/base.py · db/models.py · db/session.py
  ingest/cache.py · ingest/footballdata.py · ingest/understat.py · ingest/pipeline.py
  models/goals.py                GoalsModel (Dixon-Coles)
  models/xg_model.py             XgModel (cuasi-Poisson ponderado)
  models/markets.py              Outcome, MarketProbs, markets_from_lambdas
  models/blend.py                combine_lambdas, log_pool
  models/calibration.py          Calibrator
  backtest/params.py             ModelParams
  backtest/metrics.py            log_loss, brier, mean_ci, clv, segment_status
  backtest/walkforward.py        run_walkforward
  backtest/simulate.py           simulate_value_bets, BetsResult
  backtest/report.py             render_report
tests/ (espejo de src) · tests/fixtures/
```

---

### Task 1: Esqueleto del proyecto

**Files:**

- Create: `pyproject.toml`, `docker-compose.yml`, `.env.example`, `src/botapuestas/__init__.py`, `src/botapuestas/config.py`, `tests/test_config.py`, `tests/conftest.py`

**Interfaces:**

- Produces: `botapuestas.config.Settings` con campos `database_url: str` (default `postgresql+psycopg://bot:bot@localhost:5433/botapuestas`), `test_database_url: str` (default `...:5433/botapuestas_test`), `cache_dir: Path` (default `data/cache`), `bankroll_virtual_cop: int = 1_000_000`; función `get_settings() -> Settings` (cacheada). Fixture pytest `db_session` (en `tests/conftest.py`, se completa en Task 4).

- [ ] **Step 1:** `pyproject.toml` con dependencias del Tech Stack, `[project.scripts] botapuestas = "botapuestas.cli:app"`, ruff (line-length 100, reglas E,F,I,UP,B), pytest `testpaths=["tests"]`. `uv sync`.
- [ ] **Step 2:** `docker-compose.yml` con servicio `db` (`postgres:16`, puerto host 5433, usuario/clave `bot`/`bot`, volumen nombrado) y script de init que crea `botapuestas_test`. `.env.example` con `DATABASE_URL` y `TEST_DATABASE_URL`.
- [ ] **Step 3:** Test `test_settings_defaults`: `Settings()` sin env → `bankroll_virtual_cop == 1_000_000` y `cache_dir == Path("data/cache")`; con `monkeypatch.setenv("DATABASE_URL", "x")` → `database_url == "x"`.
- [ ] **Step 4:** Implementar `config.py` con pydantic-settings (`env_file=".env"`). `uv run pytest tests/test_config.py -v` → PASS.
- [ ] **Step 5:** `docker compose up -d db` y verificar `docker compose ps` → `db` healthy.
- [ ] **Step 6:** Commit `feat: esqueleto del proyecto y configuración`.

### Task 2: Normalización y búsqueda tolerante de equipos

**Files:**

- Create: `src/botapuestas/core/names.py`, `src/botapuestas/core/matching.py`, `src/botapuestas/data/team_aliases.json`, `tests/core/test_names.py`, `tests/core/test_matching.py`

**Interfaces:**

- Produces: `normalize_name(name: str) -> str`; `@dataclass MatchResult(canonical: str | None, score: float, candidates: list[str])` con propiedad `ambiguous: bool` (= `canonical is None and len(candidates) > 1`); `class TeamMatcher(aliases: dict[str, list[str]])` con `.match(query: str, restrict_to: Iterable[str] | None = None) -> MatchResult` y `@classmethod from_seed() -> TeamMatcher` que carga `team_aliases.json` (formato `{canonical: [alias, ...]}`).

- [ ] **Step 1: Tests de `normalize_name`** (parametrizados):
  `"Atlético de Madrid" → "atletico madrid"`, `"Bayern München" → "bayern munchen"`, `"FC Barcelona" → "barcelona"`, `"Paris Saint-Germain F.C." → "paris saint germain"`, `"  AC  Milan " → "milan"`, `"Atl. Nacional" → "atl nacional"`.
  Reglas: `unidecode`, minúsculas, borrar puntos (`"F.C."` → `"fc"`), demás signos → espacio, eliminar tokens `{fc, cf, cd, sc, ac, afc, club, de, del, la, el, sad, ssc}` salvo que el resultado quede vacío, colapsar espacios.

- [ ] **Step 2:** Implementar `names.py`; tests PASS.
- [ ] **Step 3: Tests de `TeamMatcher`** con `from_seed()`:
  `match("atleti").canonical == "Atlético de Madrid"`; `match("man utd").canonical == "Manchester United"`; `match("PSG").canonical == "Paris Saint-Germain"`; `match("millos").canonical == "Millonarios"`; `match("bayern munchen").canonical == "Bayern München"`;
  `r = match("atletico")` → `r.ambiguous` y `{"Atlético de Madrid", "Atlético Nacional"} <= set(r.candidates)`;
  `match("atletico", restrict_to=["Atlético de Madrid", "Real Betis"]).canonical == "Atlético de Madrid"`;
  `match("xyzxyz").canonical is None and r.candidates == []`.

- [ ] **Step 4:** Implementar: alias exacto normalizado → score 100; si no, `rapidfuzz.process.extract` con `fuzz.WRatio` sobre todos los alias normalizados; aceptar si el mejor ≥ 88 y supera al segundo canónico distinto por ≥ 6; si hay ≥ 2 canónicos ≥ 80 → ambiguo; < 70 → sin resultado. Sembrar `team_aliases.json` con los equipos de las 8 competiciones de las temporadas 2025-26 (nombre canónico en su forma local con tildes + alias comunes en español/inglés + nombres usados por football-data y Understat). Ningún alias puede ser una palabra genérica compartida por varios clubes (`"atletico"`, `"real"`, `"inter"`, `"nacional"` a secas): esos casos deben resolverse por ambigüedad, no por alias.
- [ ] **Step 5:** `uv run pytest tests/core -v` → PASS. Commit `feat: búsqueda tolerante de equipos`.

### Task 3: Matemática de cuotas

**Files:**

- Create: `src/botapuestas/core/odds.py`, `tests/core/test_odds.py`

**Interfaces:**

- Produces: `devig(odds: Sequence[float], method: Literal["shin","power","multiplicative"] = "shin") -> list[float]` (usa `penaltyblog.implied.calculate_implied`); `expected_value(win_prob: float, odds: float, push_prob: float = 0.0) -> float`; `kelly_fraction(win_prob: float, odds: float, push_prob: float = 0.0) -> float` (Kelly completo, ≥ 0); `kelly_stake(win_prob: float, odds: float, bankroll: float, fraction: float = 0.25, cap_pct: float = 0.02, push_prob: float = 0.0) -> float`.

- [ ] **Step 1: Tests:**
  `devig([2.0, 2.0])` ≈ `[0.5, 0.5]` (abs 1e-9) para los 3 métodos;
  `sum(devig([1.5, 4.2, 7.0])) == approx(1.0)`;
  `devig([1.5,4.2,7.0],"shin")[2] < devig([1.5,4.2,7.0],"multiplicative")[2]` (sesgo favorito-longshot);
  `expected_value(0.55, 2.0) == approx(0.10)`; `expected_value(0.45, 2.0, push_prob=0.30) == approx(0.20)` (0.45·2 + 0.30 − 1);
  `kelly_fraction(0.55, 2.0) == approx(0.10)`; `kelly_fraction(0.45, 2.0) == 0.0`;
  `kelly_fraction(0.45, 2.0, push_prob=0.30) == approx((0.45*1 - 0.25)/(1*0.70))`;
  `kelly_stake(0.55, 2.0, 1_000_000) == approx(20_000)` (¼·0,10 = 2,5 % → tope 2 %);
  `kelly_stake(0.52, 2.0, 1_000_000) == approx(10_000)`;
  `ValueError` para `devig([])`, `devig([1.0, 3.0])`, `devig([float("nan"), 2.0])`, `expected_value(0.5, 0.9)`, `expected_value(1.2, 2.0)`.

- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implementar. Kelly con push: `b = odds - 1; q = 1 - win_prob - push_prob; f = (b*win_prob - q) / (b*(win_prob + q))`, recortado a ≥ 0.
- [ ] **Step 4:** Run → PASS. Commit `feat: de-vig, EV y Kelly`.

### Task 4: Competiciones, esquema de BD y migraciones

**Files:**

- Create: `src/botapuestas/core/competitions.py`, `src/botapuestas/db/{base,models,session}.py`, `alembic.ini`, `migrations/env.py`, `migrations/versions/0001_initial.py`, `tests/db/test_schema.py`; Modify: `tests/conftest.py`

**Interfaces:**

- Produces: `@dataclass(frozen=True) Competition(code, name_es, country, footballdata_name: str | None, understat_name: str | None)`; `COMPETITIONS: dict[str, Competition]` con códigos `EPL, LALIGA, SERIEA, BUNDESLIGA, LIGUE1` (nombres penaltyblog: `"ENG Premier League"`, `"ESP La Liga"`, `"ITA Serie A"`, `"DEU Bundesliga 1"`, `"FRA Ligue 1"`) y `UCL, COLPRIMERA, LIBERTADORES` con fuentes `None`; `TOP5 = ["EPL","LALIGA","SERIEA","BUNDESLIGA","LIGUE1"]`.
- ORM (SQLAlchemy 2, `Mapped[...]`):
  - `Team(id, name canonical unique)`, `TeamAlias(id, team_id, source, alias; unique(source, alias))`
  - `Match(id, competition_code, season, kickoff_utc, home_team_id, away_team_id, home_goals, away_goals, home_xg, away_xg, status; unique(competition_code, season, home_team_id, away_team_id, kickoff_utc::date))`
  - `OddsSnapshot(id, match_id, bookmaker, phase: "pre"|"closing", market, selection, line: float | None, odds, captured_at; unique(match_id, bookmaker, phase, market, selection, line))`
  - `ModelRun(id, created_at, kind: "tune"|"backtest", competition_code, params JSONB, metrics JSONB, selected: bool)`
- `get_session() -> Session` en `db/session.py`. Fixture `db_session` en `conftest.py`: aplica `alembic upgrade head` sobre `TEST_DATABASE_URL` una vez por sesión y envuelve cada test en una transacción con rollback.

- [ ] **Step 1: Tests:** `test_upgrade_creates_tables` (las 6 tablas existen vía `inspect`); `test_match_unique` (insertar dos `Match` idénticos → `IntegrityError`); `test_odds_unique_allows_distinct_lines` (mismo partido/mercado `ah` con `line` −0.5 y +0.5 → ambos se guardan).
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implementar modelos + migración `0001_initial` (autogenerate y revisar a mano). **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `feat: esquema de BD y competiciones`.

### Task 5: Ingesta football-data (resultados + cuotas)

**Files:**

- Create: `src/botapuestas/ingest/cache.py`, `src/botapuestas/ingest/footballdata.py`, `tests/ingest/test_footballdata.py`, `tests/fixtures/fd_epl_2324_sample.parquet`, `scripts/record_fixtures.py`

**Interfaces:**

- Consumes: `COMPETITIONS`, ORM de Task 4, `TeamMatcher` (para crear/encontrar `Team` y registrar `TeamAlias(source="footballdata")`).
- Produces: `cached(key: str, fetch: Callable[[], pd.DataFrame], max_age: timedelta) -> pd.DataFrame` (parquet en `cache_dir`); `fetch_fd_season(comp_code: str, season: str) -> pd.DataFrame` (penaltyblog `FootballData` con `get_example_team_name_mappings()`); `@dataclass IngestStats(matches_upserted: int, odds_upserted: int, odds_skipped_nan: int)`; `upsert_fd_season(session: Session, df: pd.DataFrame, comp_code: str, season: str) -> IngestStats`.
- Constante `FD_ODDS_COLUMNS: dict[tuple[str,str,str,str], str]` que mapea `(bookmaker, phase, market, selection)` → columna del DataFrame, cubriendo: Pinnacle pre (`PSH/PSD/PSA`) y cierre (`PSCH/PSCD/PSCA`) 1X2; Pinnacle cierre O/U 2.5 (`PC>2.5`, `PC<2.5`); media pre y cierre 1X2 (`AvgH…`, `AvgCH…`) y O/U 2.5 (`Avg>2.5`, `AvgC>2.5`…); máximo pre 1X2 (`MaxH…`). Mercados: `"1x2"` selecciones `home|draw|away`; `"ou"` con `line=2.5` y selecciones `over|under`. Bookmakers: `pinnacle`, `market_avg`, `market_max`.

- [ ] **Step 1:** `scripts/record_fixtures.py` descarga EPL 2023-2024 una vez, guarda 30 filas en `tests/fixtures/fd_epl_2324_sample.parquet`, e imprime los nombres reales de columna de penaltyblog para rellenar `FD_ODDS_COLUMNS` (penaltyblog los pasa a minúsculas con guiones bajos). Forzar 2 celdas de cuota a NaN en la muestra.
- [ ] **Step 2: Tests** (sin red, con la muestra): `upsert_fd_season` → `matches_upserted == 30`; re-ejecutar → sigue habiendo 30 `Match` (idempotente); el primer partido de la muestra tiene `OddsSnapshot(pinnacle, closing, "1x2", "home")` con la cuota de la muestra; `odds_skipped_nan == 2`; `cached` llama a `fetch` una sola vez en dos llamadas seguidas (usar `tmp_path`).
- [ ] **Step 3:** Run → FAIL. **Step 4:** Implementar (fecha+hora → `kickoff_utc` asumiendo hora del Reino Unido convertida a UTC; si falta hora, 15:00). **Step 5:** Run → PASS.
- [ ] **Step 6:** Commit `feat: ingesta football-data con cuotas`.

### Task 6: Ingesta Understat (xG)

**Files:**

- Create: `src/botapuestas/ingest/understat.py`, `tests/ingest/test_understat.py`, `tests/fixtures/us_epl_2324_sample.parquet` (generada por `scripts/record_fixtures.py`, mismos 30 partidos, con 1 equipo renombrado a una variante no mapeada para el test)

**Interfaces:**

- Produces: `fetch_us_season(comp_code: str, season: str) -> pd.DataFrame`; `@dataclass XgStats(attached: int, unmatched: list[str])`; `attach_xg(session: Session, df: pd.DataFrame, comp_code: str, season: str, matcher: TeamMatcher) -> XgStats`. Empareja por `(kickoff_utc.date ± 1 día, equipo local, equipo visitante)` usando `matcher.match(..., restrict_to=equipos de esa competición)`.

- [ ] **Step 1: Tests:** tras `upsert_fd_season` de la muestra fd + `attach_xg` de la muestra us → `attached == 29`, `len(unmatched) == 1` y el mensaje contiene el nombre del equipo; un partido conocido tiene `home_xg` igual al de la muestra (abs 1e-6).
- [ ] **Step 2:** FAIL → **Step 3:** implementar (los no emparejados se loguean con `logging.warning`) → **Step 4:** PASS.
- [ ] **Step 5:** Commit `feat: ingesta de xG de Understat`.

### Task 7: Modelo de goles Dixon-Coles

**Files:**

- Create: `src/botapuestas/models/goals.py`, `tests/models/conftest.py` (generador de liga sintética), `tests/models/test_goals.py`

**Interfaces:**

- Produces: `class GoalsModel` con `fit(matches: pd.DataFrame, as_of: datetime, xi: float) -> GoalsModel` (classmethod), atributos `teams: set[str]`, `rho: float`, `n_train: int`, y `lambdas(home: str, away: str) -> tuple[float, float]` (lanza `UnknownTeamError` si algún equipo no está en `teams`). `matches` tiene columnas `kickoff_utc, home, away, home_goals, away_goals` (+ `home_xg, away_xg` opcionales). Usa `penaltyblog.models.DixonColesGoalModel` con `dixon_coles_weights(dates, xi)` y `fit(use_gradient=True)`; los λ se obtienen del grid (`home_goal_expectation`, `away_goal_expectation`).
- Fixture `synthetic_league(seed=7, n_teams=10, seasons=2)`: liga doble vuelta generada por Poisson con fuerzas conocidas (equipo `"Fuerte"` ataque alto, `"Debil"` ataque bajo), fechas semanales.

- [ ] **Step 1: Tests:** `lambdas("Fuerte","Debil")[0] > lambdas("Debil","Fuerte")[0]`; con `as_of` = fecha de la jornada 10 → `n_train` == nº de partidos con `kickoff_utc.date() < as_of.date()` (**fuga**: añadir un partido el mismo día de `as_of` y comprobar que no cuenta); equipo desconocido → `UnknownTeamError`.
- [ ] **Step 2–4:** FAIL → implementar → PASS. **Step 5:** Commit `feat: modelo Dixon-Coles con decaimiento temporal`.

### Task 8: Modelo xG (cuasi-Poisson ponderado)

**Files:**

- Create: `src/botapuestas/models/xg_model.py`, `tests/models/test_xg_model.py`

**Interfaces:**

- Produces: `class XgModel` con `fit(matches: pd.DataFrame, as_of: datetime, xi: float) -> XgModel` (usa solo filas con `home_xg` y `away_xg` no nulos y fecha < `as_of`), atributos `teams`, `home_adv: float`, `n_train`, y `lambdas(home, away) -> tuple[float, float]` (`UnknownTeamError` igual que Task 7).
- Modelo: `log λ_home = μ + home_adv + att_h − def_a`, `log λ_away = μ + att_a − def_h`; restricción `Σ att = 0`; maximiza `Σ w·(y·log λ − λ)` con `y` = xG (no entero), `w` = mismos pesos `dixon_coles_weights(xi)`; `scipy.optimize.minimize(method="L-BFGS-B")` con gradiente analítico.

- [ ] **Step 1: Tests:** con datos sintéticos donde el xG se genera como `Gamma` con media = λ verdadero (home_adv real 0,25) → `abs(model.home_adv - 0.25) < 0.05`; "Fuerte" tiene `att` mayor que "Debil"; partidos sin xG se ignoran (`n_train` los excluye).
- [ ] **Step 2–4:** FAIL → implementar → PASS. **Step 5:** Commit `feat: modelo xG ponderado`.

### Task 9: Mercados desde la matriz de marcadores

**Files:**

- Create: `src/botapuestas/models/markets.py`, `tests/models/test_markets.py`

**Interfaces:**

- Produces: `@dataclass(frozen=True) Outcome(win: float, push: float = 0.0)`; `MarketProbs = dict[str, Outcome]`; `markets_from_lambdas(lh: float, la: float, rho: float) -> MarketProbs` usando `penaltyblog.models.create_dixon_coles_grid`. Claves exactas: `1x2:home`, `1x2:draw`, `1x2:away`, `dc:1x`, `dc:12`, `dc:x2`, `dnb:home`, `dnb:away` (push = P(empate)), `ou:{L}:over`, `ou:{L}:under` para `L ∈ {1.5, 2.5, 3.5}`, `btts:yes`, `btts:no`, `ah:{L}:home`, `ah:{L}:away` para `L ∈ {-1.5, -0.5, 0.5, 1.5}` (línea desde la óptica del local; la del visitante es `-L`). Formato de `L`: `f"{L:+.1f}"` para AH y `f"{L:.1f}"` para OU.

- [ ] **Step 1: Tests** (`rho=0` ⇒ Poisson independiente, comparar contra `scipy.stats.poisson` sumando hasta 15 goles, abs 1e-6):
  `btts:yes.win == approx((1-exp(-1.5))*(1-exp(-1.0)))` ≈ 0,491075 con `lh=1.5, la=1.0`;
  `1x2` suma 1; `dc:1x.win == 1x2:home + 1x2:draw`; `dnb:home.push == 1x2:draw`;
  `ou:2.5:over + ou:2.5:under == 1`; `ah:-0.5:home.win == 1x2:home.win`; `ah:+0.5:home.win == dc:1x.win`.

- [ ] **Step 2–4:** FAIL → implementar → PASS. **Step 5:** Commit `feat: probabilidades por mercado`.

### Task 10: Combinación de modelos y mezcla con el mercado

**Files:**

- Create: `src/botapuestas/models/blend.py`, `tests/models/test_blend.py`

**Interfaces:**

- Produces: `combine_lambdas(goals: tuple[float,float], xg: tuple[float,float] | None, alpha: float) -> tuple[float,float]` (media geométrica ponderada `goals^alpha · xg^(1-alpha)`; si `xg is None` devuelve `goals`); `log_pool(model: Sequence[float], market: Sequence[float], w: float) -> list[float]` (`p ∝ model^w · market^(1-w)`, normalizado; `w` = peso del modelo).

- [ ] **Step 1: Tests:** `log_pool([0.6,0.4],[0.4,0.6],1.0) == [0.6,0.4]`; `w=0.0 → [0.4,0.6]`; `w=0.5 → approx([0.5,0.5])`; suma 1 con 3 resultados; `combine_lambdas((1.6,1.0),(1.2,1.0),0.5) == approx((sqrt(1.92),1.0))`; `combine_lambdas((1.6,1.0),None,0.3) == (1.6,1.0)`; `ValueError` si alguna prob ≤ 0 o `w ∉ [0,1]`.
- [ ] **Step 2–4:** FAIL → implementar → PASS. **Step 5:** Commit `feat: combinación de modelos y log-pool con el mercado`.

### Task 11: Calibración

**Files:**

- Create: `src/botapuestas/models/calibration.py`, `tests/models/test_calibration.py`

**Interfaces:**

- Produces: `class Calibrator(method: Literal["none","platt","isotonic"])` con `fit(probs: np.ndarray, outcomes: np.ndarray) -> Calibrator` (binario) y `transform(probs: np.ndarray) -> np.ndarray` (recortado a [0.001, 0.999]); `calibrate_group(probs: np.ndarray[n,k], calibrators: list[Calibrator]) -> np.ndarray[n,k]` (aplica uno por columna y renormaliza filas). Platt: `LogisticRegression` sobre `logit(p)`; isotónica: `IsotonicRegression(out_of_bounds="clip")`.

- [ ] **Step 1: Tests** (n = 20 000, semilla fija): datos bien calibrados → `abs(transform(p) - p).mean() < 0.03` para Platt e isotónica; datos sobreconfiados (`p_true = 0.5 + 0.5·(p − 0.5)`) → log-loss calibrado < log-loss crudo; `method="none"` → identidad; `calibrate_group` → filas suman 1.
- [ ] **Step 2–4:** FAIL → implementar → PASS. **Step 5:** Commit `feat: calibración Platt/isotónica`.

### Task 12: Métricas y estado de segmento

**Files:**

- Create: `src/botapuestas/backtest/metrics.py`, `tests/backtest/test_metrics.py`

**Interfaces:**

- Produces: `log_loss(probs: np.ndarray[n,k], outcome_idx: np.ndarray[n]) -> float` (media, `eps=1e-15`); `brier(probs, outcome_idx) -> float` (multiclase, media de Σ(p−y)²); `mean_ci(values: Sequence[float], level: float = 0.9) -> tuple[float,float,float]` (t de Student; con n < 2 devuelve `(mean, -inf, inf)`); `clv(taken_odds: float, closing_fair_prob: float) -> float` (= `taken_odds·closing_fair_prob − 1`); `segment_status(n_bets: int, clv_values: Sequence[float], ll_model: float, ll_market: float) -> Literal["en_prueba","validado","pausado"]` según Global Constraints.

- [ ] **Step 1: Tests:** `log_loss([[0.5,0.5]],[0]) == approx(0.693147, abs=1e-6)`; `log_loss([[1.0,0.0]],[0]) == approx(0, abs=1e-12)`; `brier([[1,0]],[1]) == 2.0`; `clv(2.10, 0.5) == approx(0.05)`; `mean_ci([0.1]*10)` → `(0.1, 0.1, 0.1)`;
  `segment_status`: n=149, CLV todos +0,05, ll ok → `en_prueba`; n=150, CLV +0,05 ± ruido pequeño, `ll_model=0.98, ll_market=0.976` → `validado`; mismo con `ll_model=0.982` → `en_prueba`; n=100, CLV todos −0,04 ± ruido → `pausado`; n=99 negativo → `en_prueba`.

- [ ] **Step 2–4:** FAIL → implementar → PASS. **Step 5:** Commit `feat: métricas y estado de segmento`.

### Task 13: Backtest walk-forward

**Files:**

- Create: `src/botapuestas/backtest/params.py`, `src/botapuestas/backtest/walkforward.py`, `tests/backtest/test_walkforward.py`

**Interfaces:**

- Consumes: `GoalsModel`, `XgModel`, `markets_from_lambdas`, `combine_lambdas`, `log_pool`, `Calibrator`, `devig`, ORM.
- Produces: `@dataclass(frozen=True) ModelParams(xi: float, alpha_goals: float, blend_w: float, calibration: Literal["none","platt","isotonic"])`; `load_matches(session, comp_code, seasons: list[str]) -> pd.DataFrame` (columnas `match_id, competition_code, season, kickoff_utc, home, away` — nombres canónicos de `Team` —, `home_goals, away_goals, home_xg, away_xg` y una columna por cuota con nombre `{bookmaker}__{phase}__{market}__{selection}` p. ej. `pinnacle__closing__1x2__home`, `market_avg__pre__ou2.5__over`); `run_walkforward(matches: pd.DataFrame, test_seasons: list[str], params: ModelParams, refit_every_days: int = 7, warmup_seasons: int = 2) -> pd.DataFrame`.
- Salida: una fila por partido × selección de los mercados `1x2:*` y `ou:2.5:*`, columnas: `match_id, competition_code, season, kickoff_utc, market_key, p_model, p_market_open, p_final, won (bool), push (bool), odds_taken, odds_close_pin, p_close_fair, skip_reason (str|None)`.
  - `p_market_open`: `devig` Shin de Pinnacle **pre**; `p_final`: `log_pool(p_model_calibrado, p_market_open, blend_w)` por familia de mercado (si falta mercado: `p_final = p_model` y se registra);
  - `odds_taken`: `market_avg` **pre** (proxy de casa blanda, spec 8.8); `p_close_fair`: `devig` Shin de Pinnacle **cierre**;
  - reajuste de modelos cada `refit_every_days` con `as_of` = primer día del bloque; calibradores ajustados sobre la salida walk-forward de la temporada anterior (la primera temporada de test va sin calibrar);
  - equipo sin historial → filas con `skip_reason="sin_historial"`, sin excepción.

- [ ] **Step 1: Tests** (liga sintética + cuotas sintéticas en el DataFrame):
  ningún ajuste usa partidos con fecha ≥ inicio del bloque (espiar `GoalsModel.fit` y comprobar `as_of` y `n_train`); con 70 días de test y `refit_every_days=7` → 10 ajustes; un ascendido que aparece en test → sus filas tienen `skip_reason == "sin_historial"`; cada partido aporta exactamente 5 filas (3 de 1x2 + 2 de ou:2.5); por partido, `p_final` de 1x2 suma 1; con `blend_w=0` → `p_final == p_market_open`.

- [ ] **Step 2–4:** FAIL → implementar → PASS. **Step 5:** Commit `feat: backtest walk-forward sin fugas`.

### Task 14: Simulación de apuestas de valor e informe

**Files:**

- Create: `src/botapuestas/backtest/simulate.py`, `src/botapuestas/backtest/report.py`, `tests/backtest/test_simulate.py`, `tests/backtest/test_report.py`

**Interfaces:**

- Consumes: salida de `run_walkforward`, `expected_value`, `kelly_stake`, `clv`, `mean_ci`, `log_loss`, `segment_status`.
- Produces: `@dataclass BetsResult(bets: pd.DataFrame, summary: pd.DataFrame)`; `simulate_value_bets(preds: pd.DataFrame, threshold: float = 0.03, min_prob: float = 0.20, bankroll: float = 1_000_000, kelly_fraction: float = 0.25, cap_pct: float = 0.02) -> BetsResult`. Regla: se apuesta la selección si `expected_value(p_final, odds_taken) ≥ threshold` y `p_final ≥ min_prob`; máximo **una** selección por partido y familia de mercado (la de mayor EV); stake Kelly sobre la banca **en el momento** (orden cronológico); filas con `odds_taken` NaN o `skip_reason` se ignoran. `summary` por `(competition_code, market_family)`: `n, hit_rate, roi_flat, roi_kelly, final_bankroll, clv_mean, clv_lo, clv_hi, ll_model, ll_market, status`. `ll_market` usa `p_close_fair`.
- `render_report(summary: pd.DataFrame, params: ModelParams, generated_at: datetime) -> str` (Markdown en español: tabla del summary, parámetros, nota "ROI calculado con cuota media del mercado como proxy de BetPlay").

- [ ] **Step 1: Tests** con un `preds` hecho a mano de 3 partidos:
  partido A `p_final=0.55, odds_taken=2.0` → apuesta, stake 20 000, gana → banca 1 020 000; partido B `p_final=0.50, odds_taken=2.0` (EV 0 < 0,03) → no apuesta; partido C `p_final=0.30, odds_taken=4.0` (EV 0,20) → apuesta con stake `kelly_stake(0.30,4.0,1_020_000)` y pierde; `roi_flat` = (1 − 1)/2 = 0,0 con stake plano 1; fila con `odds_taken=NaN` → ignorada; `clv` de A con `p_close_fair=0.53` == `2.0·0.53 − 1`.
  `render_report` contiene `"| EPL |"`, `"xi"` y la nota del proxy.

- [ ] **Step 2–4:** FAIL → implementar → PASS. **Step 5:** Commit `feat: simulación de apuestas de valor e informe`.

### Task 15: CLI — ingesta, ajuste y backtest real

**Files:**

- Create: `src/botapuestas/ingest/pipeline.py`, `src/botapuestas/cli.py`, `tests/test_cli.py`

**Interfaces:**

- Consumes: todo lo anterior.
- Produces: comandos Typer
  - `botapuestas ingest-history --competitions TOP5|EPL,LALIGA… --seasons 2019-2020:2025-2026` → `ingest_history(session, comps, seasons) -> dict[str, IngestStats]` (football-data + Understat, imprime resumen y no emparejados).
  - `botapuestas tune --competition EPL --val-season 2024-2025` → rejilla `xi ∈ {0.0005, 0.001, 0.0018, 0.003}`, `alpha_goals ∈ {1.0, 0.6, 0.3}`, `blend_w ∈ {0.0, 0.25, 0.5, 0.75, 1.0}`, `calibration ∈ {"none","platt","isotonic"}`; criterio: menor log-loss de `1x2` en la temporada de validación; guarda `ModelRun(kind="tune", selected=True)` (desmarca el anterior de esa competición).
  - `botapuestas backtest --competitions TOP5 --seasons 2025-2026` → usa los params `selected`; guarda `ModelRun(kind="backtest")` y escribe `reports/backtest-YYYYMMDD.md`.

- [ ] **Step 1: Tests** con `typer.testing.CliRunner` y funciones de ingesta/ajuste sustituidas (monkeypatch): `ingest-history --competitions TOP5 --seasons 2023-2024:2024-2025` llama a la ingesta 5×2 = 10 veces; `--competitions UCL` → código de salida ≠ 0 y mensaje "sin fuente de datos todavía (ver Fase 0)"; `tune` persiste un `ModelRun` con `selected=True`; `backtest` crea el archivo de informe.
- [ ] **Step 2–4:** FAIL → implementar → PASS.
- [ ] **Step 5: Ejecución real:** `uv run botapuestas ingest-history --competitions TOP5 --seasons 2019-2020:2025-2026` → resumen sin errores y < 2 % de partidos con xG no emparejado por liga (si no, ampliar `team_aliases.json` y repetir).
- [ ] **Step 6:** `uv run botapuestas tune --competition <cada TOP5> --val-season 2024-2025` y `uv run botapuestas backtest --competitions TOP5 --seasons 2025-2026` → existe `reports/backtest-*.md`.
- [ ] **Step 7:** Commit `feat: CLI de ingesta, ajuste y backtest` y presentar al usuario la tabla del informe (log-loss modelo vs mercado, CLV, ROI y estado por liga) explicada en lenguaje llano.
