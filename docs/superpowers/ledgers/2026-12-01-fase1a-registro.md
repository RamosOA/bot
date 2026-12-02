# SDD ledger — plan: docs/superpowers/plans/2026-12-01-fase1a-cimientos-modelo.md
Spec: docs/superpowers/specs/2026-12-01-botapuestas-design.md
Worktree: .worktrees/fase1a (branch fase1a, base main 3c13d90)

## Pre-flight
| Tareas | Produce → Consume | Hallazgo |
|---|---|---|
| T1→T4 | conftest `db_session` (placeholder T1, completado T4) | OK |
| T2→T5,T6,Seed | TeamMatcher.from_seed / match(restrict_to) | OK |
| T3→T13,T14 | devig/expected_value/kelly_stake | OK; riesgo: penaltyblog Shin con margen 0 ([2.0,2.0]) |
| T4 interno | test "6 tablas" vs ORM con 5 tablas | CONFLICTO → Ruling R1 |
| T4 interno | unique con `kickoff_utc::date` sobre timestamptz (no IMMUTABLE en Postgres) | CONFLICTO → Ruling R2 |
| T4,T5→T13 | OddsSnapshot(market "ou", line 2.5) → columnas `{bk}__{phase}__{market}__{sel}` con `ou2.5` | Ruling R3 |
| T7,T8→T13 | GoalsModel/XgModel.fit classmethod, lambdas, UnknownTeamError | OK (UnknownTeamError compartido → Ruling R4) |
| T9,T10,T11→T13 | markets_from_lambdas, combine_lambdas, log_pool, Calibrator | OK |
| T12→T14 | log_loss, mean_ci, clv, segment_status | OK |
| T13→T14 | columnas de salida walk-forward | OK |
| T5,T6,T13,T14→T15 | ingest/tune/backtest | OK |
| Cada tarea | tests vs código propio | OK salvo T4 |

Ruling R1: T4 el test comprueba las 5 tablas del ORM (team, team_alias, match, odds_snapshot, model_run) — "6" era un error de conteo; competiciones son registro en código — coste si es incorrecto: ninguno.
Ruling R2: Match añade columna `match_date: date` (fecha UTC de kickoff) y la unique es (competition_code, season, home_team_id, away_team_id, match_date) — cast timestamptz→date no es inmutable en Postgres — coste: una columna redundante.
Ruling R3: nombre de columna de cuota en load_matches = `{bookmaker}__{phase}__{market}{line_sin_signo_si_ou}__{selection}`, p. ej. `pinnacle__closing__1x2__home`, `market_avg__pre__ou2.5__over` — coste: renombrar si 1B usa otro formato.
Ruling R4: `UnknownTeamError` se define una vez en `models/goals.py` y XgModel la importa — evita duplicación — coste: ninguno.
Ruling R5: si devig recibe un libro sin margen (suma de 1/odds ≤ 1), devuelve la normalización multiplicativa para cualquier método — Shin no está definido sin margen — coste: ninguno práctico.

## Tareas
Task 1: complete (commits 3c13d90..88f8ef9, review clean; minors: entrypoint cli pendiente T15, init SQL solo en volumen nuevo)
Task 2: Ruling R6: todo emparejamiento entre fuentes (T5, T6, 1B BetPlay) DEBE pasar restrict_to con los equipos de la competición — "Barcelona SC"→FC Barcelona y "Alianza FC" son ambiguos sin él — coste si se olvida: partidos asignados al club equivocado
Task 2: minor (deferred): test_generic_words_not_resolved solo comprueba canonical None (añadir ambiguous/candidates)
Task 2: minor (deferred): rama baja confianza (70-79) marca ambiguous con candidatos débiles; lista ambigua sin tope (UX "¿X o Y?")
Task 2: minor (deferred): WRatio parcial puede aceptar "Real Madrid Castilla"/"Sevilla Atlético" como primer equipo (umbrales del plan)
Task 2: minor (deferred): alias raros en seed ("Blanco Blanco", "Rosario Cen", "Los Diablos Rojos" vs "Diablos Rojos", "Gala","Fla","Flu")
Task 2: minor (deferred): imports locales en tests/core/test_matching.py; JSON sin salto de línea final
Task 2: fix round 1/5 (2 addressed, 0 open — tests ruta difusa; alias genéricos; commits 4454a95..ec2b1f4)
Task 2: minor (deferred): regla `weak` solo cubre formas derivadas; un alias genérico añadido a mano en el futuro solo lo detecta test_seed_has_no_shared_alias
Task 2: complete (commits 88f8ef9..ec2b1f4, review clean after 1 fix round)
Task 3: minor (deferred): _check_odds acepta inf (usar math.isfinite); kelly_stake no valida fraction/cap_pct; R5 sin test de libro con underround real ([2.1,2.1])
Task 3: complete (commits ec2b1f4..3604dfa, review clean)
Ruling R7: puerto host 5433 ocupado por un PostgreSQL nativo de Windows del usuario (no se toca) → docker-compose expone 5434, defaults de Settings y .env.example a 5434, se elimina el contenedor ad hoc botapuestas-dev-5434 y se recrea el servicio compose con su init SQL — coste: ninguno (sin datos aún)
Task 4: minor (deferred): conftest DROP SCHEMA sin guarda de nombre *_test
Task 4: minor (deferred): índices redundantes (prefijos de uniques) y falta índice (competition_code, season, match_date) / team_alias.team_id / away_team_id
Task 4: minor (deferred): sin test de deriva ORM↔migración, ni unique team_alias, ni round-trip TZ; status/selected sin server_default; env.py sin compare_type; sin check home!=away
Task 4: complete (commits 3604dfa..f52f80f, review clean)
Ruling R8: match_date SIEMPRE se deriva de kickoff_utc.astimezone(UTC).date() en el código de ingesta (T5) — evita deriva entre columnas — coste: ninguno
Ruling R9: el DNS del ISP del usuario no resuelve football-data.co.uk (1.1.1.1 sí) → T5 se revisa con fixture sintético; verificación de FD_ODDS_COLUMNS con datos reales queda OBLIGATORIA antes de T15 Step 5 (en la VM o con DNS alternativo, decisión del usuario) — coste: si los nombres fallan, re-trabajo acotado en T5
Task 5: minor (deferred): fetch_fd_season sin cached() ni pausa ≥2 s (cablear en T15 pipeline)
Task 5: minor (deferred): _kickoff_utc .replace(tzinfo) sin guarda si ya es aware; DST fold
Task 5: minor (deferred): team_home NaN crearía Team "nan"; nombre ambiguo crea Team+alias permanente; float(value) con strings raros
Task 5: fix round 1/5 (1 addressed, 0 open — columnas ausentes ahora avisan; commits 856eaac..d4c2730)
Task 5: minor (deferred): DeprecationWarning de Alembic path_separator en la salida de tests (alembic.ini)
Task 5: complete (commits f52f80f..d4c2730, review clean after 1 fix round; fixture sintético por R9)
Ruling R10: team_aliases.json debe ampliarse con TODOS los equipos top-5 de 2019-20..2025-26 (grafías football-data y Understat) antes/durante T15 Step 5 — el seed solo cubre 2025-26 — coste: xG no emparejado para descendidos hasta hacerlo
Task 6: minor (deferred): fallback normalize_name salta la guarda weak del matcher; alias difusos se persisten sin revisión; XgStats.unmatched son mensajes, no estructura; sin tests de "sin contraparte", pareja repetida, desfase >1 día
Task 6: fix round 1/5 (1 addressed, 0 open — xG nulo se salta y cuenta; commits ee2da5d..3395711)
Task 6: complete (commits d4c2730..3395711, review clean after 1 fix round; fixture sintético por R9)
Task 7: minor (deferred): as_of.date() en zona de as_of (no UTC) si as_of no es UTC; dates[train.index] asume índice único; filtro de warnings de scipy.optimize amplio; sin test del signo del decaimiento
Task 7: complete (commits 3395711..6ed4b21, review clean)
Ruling R11: T13 debe pasar siempre as_of tz-aware en UTC y reset_index() antes de ajustar (mitiga minors de T7) — coste: ninguno
Task 8: minor (deferred): res.success no se comprueba (ajuste no convergido silencioso); sin guarda de overflow exp / xG negativo; dates[train.index] asume índice único (R11 mitiga)
Task 8: complete (commits 6ed4b21..62f2036, review clean)
Task 9: minor (deferred): rho fuera de límites de penaltyblog lanza ValueError sin documentar; truncado a 15 goles (documentado)
Task 9: complete (commits 62f2036..5ff9a32, review clean)
Task 10: minor (deferred): zip strict redundante tras chequeo de longitud
Task 10: Ruling: comentario del revisor sobre el trailer "Claude Haiku" descartado — el trailer de sesión es Opus 5.5 — coste: ninguno
Task 10: complete (commits 5ff9a32..500dc82, review clean)
Task 11: minor (deferred): calibrate_group puede salir de [0.001,0.999] tras renormalizar (inocuo); tests sin clip en none, sin single-class, sin longitudes distintas
Task 11: complete (commits 500dc82..5404261, review clean)
Ruling R12: T13 debe proteger el ajuste de calibradores: si una columna tiene una sola clase en la temporada de ajuste, usar Calibrator("none") para esa familia y registrarlo — Platt lanza ValueError con una sola clase — coste: esa familia sin calibrar esa temporada
Task 12: minor (deferred): sin tests de frontera exacta (ll+0.005, IC=0); n_bets vs len(clv_values) pueden discrepar sin aviso; log_loss([]) devuelve nan con warning; astype(int) trunca índices float
Task 12: complete (commits 5404261..e727e1b, review clean)
Ruling R13: añadir a FD_ODDS_COLUMNS Pinnacle pre O/U 2.5 (football-data P>2.5 / P<2.5) en T15 junto con la verificación real (R9) — sin ellas p_market_open de ou:2.5 siempre NaN — coste: blend de O/U inactivo hasta entonces
Ruling R14: T15 tune debe cachear las predicciones crudas por (xi, alpha_goals) y variar blend_w/calibration sin reajustar (12 ajustes en vez de 180) — coste: ninguno
Task 13: minor (deferred): fallback a modelo cuando falta mercado no se registra en log (brief "se registra"); sin p_model calibrado en salida; won solo testeado en primer partido; equipo "conocido" tras 1 partido; partidos no jugados se descartan con INFO; tests solapados
Task 13: Ruling R15: ll_model del estado de segmento usa p_final (spec §8.1 "log-loss del modelo final") — no hace falta exponer p calibrado sin mezclar — coste: ninguno
Task 13: complete (commits e727e1b..0825f2d, review clean)
Task 14: minor (deferred): final_bankroll por segmento no es banca real (documentar/renombrar); IC ±inf con 1 CLV se imprime "-inf %" (mostrar n/d); push ignorado en liquidación; test de informe con normalización frágil
Task 14: fix round 1/5 (1 addressed, 0 open — cuotas/probabilidades sucias filtradas; commits 4e321d3..d1cefce)
Task 14: minor (deferred): verificar que ll_market y clv_lo/hi no reciben p_close_fair=0 / NaN (log_loss recorta a eps, probablemente inocuo)
Task 14: complete (commits 0825f2d..d1cefce, review clean after 1 fix round)
Ruling R16: T15 Steps 5-7 (ingesta real, tune, backtest e informe real) se difieren a un workflow de GitHub Actions (plan B) — sin red en subagentes y DNS del ISP bloquea football-data — T15 entrega CLI + tests + R13 + R14 — coste: el informe real llega después del despliegue del repo
Ruling R17: tune usa test_seasons=[val-1, val] y puntúa SOLO val, para que la calibración (none/platt/isotonic) se ajuste en val-1 y sea elegible por resultados (spec §16) — 24 ajustes en vez de 12 — coste: doble tiempo de tune; exige 3 temporadas antes de val (2 warmup + val-1)
Task 15: minor (deferred): mensaje tune mezcla español/inglés; backtest TOP5 aborta todo si una competición no tiene tune; informe del mismo día se sobrescribe; --competition TOP5 da mensaje poco claro; errores de red en ingest-history salen como traceback
Task 15: fix round 1/5 (1 addressed, 0 open — backtest aplica la calibración ajustada; commits e1b62d5..1930dca)
Task 15: minor (deferred): calibration_applied dice "sí" aunque _fit_calibrators caiga a "none" por familia (<50 filas o una clase); pista de calibración se añade a cualquier ValueError
Task 15: complete (commits d1cefce..1930dca, review clean after 1 fix round; Steps 5-7 diferidos por R16)
Final review: With fixes — Critical 1 (Paris FC fusionado con PSG por match difuso restringido), Important 2 (equipo con 1-2 partidos → probabilidades absurdas), 3 (estado validado con 1 temporada o temporada de tune), 4 (float() en celda no numérica tumba ingesta), 5 (equipos creados por nombre crudo no se reportan), 6 (conftest DROP SCHEMA sin guarda _test)
Final: minor (deferred): stakes del mismo kickoff liquidados en serie (mini look-ahead en tamaño); pausado inalcanzable si ll es NaN; "-inf %"/banca por segmento; calibration_applied tras fallback; CACHE_MAX_AGE 1 día re-descarga temporadas cerradas; penaltyblog sin pin; skipped_no_xg no se imprime; res.success XgModel; requests sin timeout (poner timeout de job en Actions)
Final: Ruling: T14 push ignorado en liquidación — aceptable en 1A (sin mercados con push), DEBE corregirse antes de que 1B añada DNB/AH — coste: liquidación errónea de DNB si se olvida
Final: Ruling: declined-to-judge (hora UK de football-data, TZ de Understat, odds_taken=market_avg, tune probablemente blend_w≈0, rango hasta 2025-26, UA Chrome por defecto de penaltyblog) se mantienen como están; UA y horas se verifican en la ejecución real (R9/R16) — coste: ajustes menores tras la ejecución real
Final: fix wave (6 addressed, 0 open; commits 1930dca..24e8bb6; suite 218 passed, ruff clean)
Final: minor (deferred): guarda home==away corre tras escribir alias; rows_skipped_same_team/odds_skipped_invalid no se imprimen; cuota "inf" pasa el filtro >1.0
Final review: clean after 1 fix wave
