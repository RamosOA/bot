# BotApuestas — Documento de diseño

- **Fecha:** 2026-12-01
- **Estado:** borrador para aprobación
- **Dueño:** usuario único (uso personal)
- **Investigación base:** cuaderno NotebookLM "BotApuestas - Investigación modelos de apuestas deportivas" (36 fuentes) y [01-buenas-practicas-notebooklm.md](../../investigacion/01-buenas-practicas-notebooklm.md)

---

## 1. Intención y porqué

El usuario quiere un asistente de apuestas deportivas para uso personal que **encuentre apuestas que él nunca identificaría y que ganen dinero**, con cuotas altas cuando sea posible (ejemplo: convertir 10.000 COP en 500.000 COP con una combinada). Quiere poder **confiar** en el bot; esa confianza se gana con evidencia medible (rendimiento simulado registrado, CLV), no con promesas.

El bot es un **analista y consejero**, no un ejecutor: estudia estadísticas y noticias de última hora, calcula probabilidades, detecta valor frente a las cuotas de BetPlay, propone apuestas sencillas y combinadas, conversa en lenguaje natural por Telegram y apuesta **en simulado** de forma continua para aprender y demostrar resultados. El usuario decide y apuesta manualmente.

### Definición de éxito

1. Tras el periodo simulado, el panel muestra **CLV positivo sostenido** (consigue cuotas mejores que la línea de cierre sin margen) y ROI simulado positivo con muestra suficiente (≥ 300 apuestas sencillas).
2. El bot detecta y comunica bajas de última hora antes del partido y retira/ajusta picks afectados.
3. Las combinadas "bomba" (cuota 30–100+) están construidas solo con selecciones de valor y su EV calculado es positivo.
4. El usuario puede preguntarle cualquier cosa por Telegram en lenguaje natural y recibir una respuesta útil en segundos.
5. Coste operativo: **$0**.

## 2. Objetivos, no-objetivos y anti-objetivos

### Objetivos

- Modelos probabilísticos de calidad profesional por deporte, calibrados y medidos.
- Detección de valor contra BetPlay usando modelo propio + mercado afilado sin margen.
- Tres niveles de recomendación: **sencillas de valor**, **combinadas medias** (cuota 3–8) y **combinadas bomba** (cuota 30–100+).
- Integración de noticias de última hora (lesiones, sanciones, convocatorias, alineaciones).
- Búsqueda de equipos/jugadores tolerante a tildes, caracteres raros, apodos y errores ("atletico", "Atlético de Madrid", "Atleti", "Bayern München", "PSG", "Nacional").
- Paper trading continuo con banca virtual, liquidación automática y aprendizaje.
- Asistente conversacional en Telegram + alertas proactivas.
- Panel web con rendimiento, historial y comparación banca real vs virtual.
- Funcionamiento 24/7 sin el PC del usuario.

### No-objetivos (por ahora)

- Apuestas en vivo (in-play).
- Mercados de jugador (props), córners y tarjetas — candidatos para después de Fase 2.
- Multiusuario o comercialización.

### Anti-objetivos (fracaso aunque "funcione")

- **Colocar apuestas reales automáticamente.** Nunca.
- Prometer o comunicar certezas ("apuesta segura"). El bot siempre expresa probabilidad y valor.
- Romper protecciones de BetPlay (anti-bot, sesiones, cuentas): riesgo de cierre de cuenta y retención de saldo, y es ilegal.
- Tomar decisiones del modelo basadas en rachas cortas de resultados (sesgo de resultado / sobreajuste).
- Perder el historial de apuestas (sin él no hay evidencia de confianza).

## 3. Restricciones

| Restricción | Detalle |
|---|---|
| Presupuesto | $0. Solo capas gratuitas y software libre. |
| Infraestructura | Oracle Cloud Always Free, VM ARM Ampere A1 (2 OCPU / 12 GB RAM tras el recorte de 2026), cuenta en pago por uso sin exceder límites gratuitos para evitar la reclamación por inactividad. 20 GB de Object Storage gratis para copias. |
| Casa de apuestas | BetPlay (Colombia, COP). Sin API pública. |
| Riesgo geográfico | BetPlay podría bloquear IPs no colombianas (no verificado). La VM de Oracle no estará en Colombia. |
| Límites de API | Capas gratuitas con cuotas diarias (API-Football ~100 req/día, The Odds API ~500 créditos/mes, LLMs con límites variables). El diseño debe cachear agresivamente y presupuestar llamadas. |
| Usuario | Hispanohablante (Colombia), no necesariamente programador. Toda la interfaz y mensajes en español. |
| Plataforma de desarrollo | Windows 11 del usuario; despliegue en Linux ARM64. |
| Legal | Solo fuentes públicas; respetar robots/ToS razonables; nada de evasión de protecciones. |

## 4. Enfoques considerados

| Enfoque | Ventajas | Desventajas | Decisión |
|---|---|---|---|
| **1. Desde cero en Python con librerías probadas** (penaltyblog, nba_api, etc.) + ideas de bots abiertos obtenidas con `rea` | Máximo control y calidad, todo testeable, encaja con BetPlay/Telegram/noticias | Más trabajo inicial | **Elegido** (decisión de Claude; el usuario delegó el "cómo" pidiendo "lo mejor posible") |
| 2. Fork de un bot open-source existente | Arranque rápido | Ninguno trae BetPlay, Telegram conversacional ni noticias; calidad desigual; acabaría reescrito | Descartado |
| 3. Orquestación visual (n8n) + modelos Python | Flujos visibles | Lógica de apuestas difícil de testear y versionar | Descartado |

**Hosting — ACTUALIZADO 2026-12-01 (decisión del usuario):** el usuario no tiene tarjeta de crédito y Oracle la exige, así que se activa el **plan B sin tarjeta**:

| Pieza | Servicio gratuito sin tarjeta |
|---|---|
| Tareas programadas (ingesta, modelos, noticias, cuotas, paper trading, liquidación) | GitHub Actions en un repositorio **público** (minutos ilimitados; secretos en GitHub Secrets, nunca en el código) |
| Base de datos | Neon (PostgreSQL gratuito; mismo esquema y migraciones) |
| Asistente de Telegram con respuesta inmediata | Cloudflare Workers (webhook) que lee datos precalculados de Neon y llama a la cadena de LLM |
| Panel | Streamlit Community Cloud (con login de la plataforma) |
| Copias | `pg_dump` diario desde Actions como artifact cifrado |

Consecuencias: la latencia mínima de las tareas programadas es la de los cron de Actions (pueden retrasarse 5–15 min); los análisis bajo demanda del asistente se sirven de predicciones precalculadas para los partidos de los próximos 7 días y, si falta alguno, se lanza un workflow bajo demanda. Las secciones 3, 6, 12 y 14 que mencionan Oracle/Tailscale quedan sustituidas por esta tabla; el plan 1E se escribirá sobre ella.

*Decisión original (descartada):* Oracle Cloud Always Free (A). Respaldo si Oracle falla o no acepta la tarjeta: arquitectura serverless (Cloudflare Workers + GitHub Actions + BD gratuita). El código debe poder migrar sin reescritura (servicios desacoplados por configuración, sin dependencias de APIs propietarias de Oracle salvo Object Storage, que es compatible S3).

## 5. Decisiones del usuario (no reabrir)

1. Deportes — **Fase 1:** fútbol. **Fase 2:** NBA. **Fase 3:** MLB y tenis. NFL al final / opcional.
2. Competiciones de fútbol: Premier League, LaLiga, Serie A, Bundesliga, Ligue 1, UEFA Champions League, Liga BetPlay (Colombia), Copa Libertadores.
3. Casa de apuestas: BetPlay.
4. Interfaz: **Telegram conversacional** (lenguaje natural, no comandos; responde en cualquier momento) + **panel web**.
5. Hosting: Oracle Cloud Always Free, 24/7, sin PC encendido.
6. Las apuestas reales son **manuales**; el bot apuesta **en simulado constantemente** para aprender y mostrar ganancias ficticias.
7. Tres niveles de apuesta, registro obligatorio, periodo simulado antes de dinero real.
8. La ingeniería inversa se aplica ampliamente (bots, modelos, webs públicas y cómo sirven sus datos), sin saltar protecciones.

## 6. Arquitectura

```
                    ┌──────────────── VM Oracle (ARM64, Docker Compose) ────────────────┐
 Fuentes            │                                                                   │
 ───────            │  ┌────────────┐   ┌─────────────┐   ┌───────────────┐             │
 football-data ───▶ │  │ ingesta    │──▶│ PostgreSQL  │◀──│ modelos       │             │
 understat/xG  ───▶ │  │ (worker +  │   │ (fuente de  │   │ (Dixon-Coles, │             │
 API-Football  ───▶ │  │ scheduler) │   │  verdad)    │   │  Elo, blend,  │             │
 odds (sharp)  ───▶ │  └────────────┘   └─────────────┘   │  calibración) │             │
 BetPlay odds  ───▶ │        │                ▲   ▲       └───────────────┘             │
 RSS noticias  ───▶ │  ┌────────────┐         │   │       ┌───────────────┐             │
                    │  │ noticias + │─────────┘   └───────│ motor de valor│             │
                    │  │ extractor  │                     │ + combinadas  │             │
                    │  │ LLM        │                     │ + paper trade │             │
                    │  └────────────┘                     └───────────────┘             │
                    │        │                                    │                     │
                    │  ┌──────────────────────┐          ┌─────────────────┐            │
                    │  │ asistente Telegram   │          │ panel web       │            │
                    │  │ (LLM + herramientas) │          │ (solo vía       │            │
                    │  │ long polling         │          │  Tailscale)     │            │
                    │  └──────────────────────┘          └─────────────────┘            │
                    └───────────────────────────────────────────────────────────────────┘
                              │ copias diarias pg_dump ──▶ Oracle Object Storage
```

### 6.1 Componentes y responsabilidades

| Componente | Responsabilidad | Tecnología (decisión de Claude) |
|---|---|---|
| `core` | Entidades, normalización de nombres, utilidades de cuotas (de-vig, conversiones, Kelly) | Python 3.12, pydantic |
| `ingest` | Descarga y normaliza resultados, estadísticas, xG, fixtures, alineaciones, cuotas | httpx, pandas/polars, tenacity (reintentos), caché en disco |
| `odds` | Snapshots de cuotas (BetPlay y referencia afilada) con marca de tiempo; captura de cierre | adaptadores por fuente |
| `models` | Modelos por deporte, ajuste por noticias, blend con mercado, calibración | penaltyblog, scipy, scikit-learn |
| `news` | Lectura de RSS/fuentes, deduplicación, extracción estructurada de eventos (jugador, equipo, tipo, estado, confianza) | feedparser, LLM con salida JSON validada |
| `engine` | Detección de valor, construcción de combinadas, stake, paper trading, liquidación, aprendizaje | Python puro, testeado |
| `assistant` | Bot Telegram conversacional con herramientas (function calling) y alertas proactivas | python-telegram-bot, cadena de LLMs |
| `panel` | Rendimiento, historial, CLV, banca real vs virtual | Streamlit (decisión de Claude: más rápido para paneles de datos) |
| `scheduler` | Orquesta tareas periódicas | APScheduler dentro del worker |
| `db` | PostgreSQL 16, migraciones | SQLAlchemy 2 + Alembic |
| `ops` | Despliegue, secretos, copias, monitorización | Docker Compose, `.env` fuera del repo, healthchecks, alerta Telegram si un job falla |

Todo el código en un repositorio **privado** de GitHub; CI con GitHub Actions (tests + lint) dentro de los minutos gratuitos.

### 6.2 Modelo de datos (núcleo)

- `competition`, `season`, `team`, `team_alias` (alias normalizados por fuente), `player`, `player_alias`
- `match` (fixture, estado, resultado, ids externos por fuente)
- `team_stats_match` (goles, xG, tiros, etc. por partido)
- `odds_snapshot` (match, casa, mercado, selección, cuota, timestamp, es_cierre)
- `news_item` (fuente, url, texto, publicado_en) → `news_event` (jugador, equipo, tipo: lesión/sanción/no_convocado/duda/alineación, estado, confianza, partido afectado)
- `prediction` (match, mercado, selección, prob_modelo, prob_mercado, prob_final, versión_modelo, timestamp)
- `pick` (prediction, cuota BetPlay, edge, nivel, stake sugerido, motivo en texto)
- `parlay` + `parlay_leg`
- `paper_bet` (banca virtual: pick/parlay, stake, cuota, estado, P/L, CLV)
- `real_bet` (lo que el usuario dice que apostó: monto, cuota, vínculo a pick/parlay si existe)
- `bankroll_ledger` (virtual y real)
- `model_run`, `calibration_snapshot`, `strategy_params` (umbrales por liga/mercado, versionados)
- `conversation` (memoria del asistente)

## 7. Datos y fuentes (Fase 1: fútbol)

| Necesidad | Fuente gratuita principal | Respaldo | Cobertura conocida |
|---|---|---|---|
| Resultados históricos + cuotas de cierre (incl. Pinnacle) | football-data.co.uk (CSV) | OddsHarvester (oddsportal) | 5 grandes ligas sí; Colombia/Libertadores **a verificar** |
| xG por partido | Understat | FotMob/Sofascore (datos públicos, **a verificar**) | 5 grandes sí; Champions/Colombia/Libertadores **a verificar** |
| Fixtures, alineaciones, lesiones | API-Football (capa gratis) | FotMob, Transfermarkt | Todas las competiciones (cuota diaria limitada) |
| Cuotas afiladas actuales (Pinnacle u otras) | The Odds API (capa gratis) | OddsHarvester | 5 grandes + Champions; Sudamérica **a verificar** |
| Cuotas BetPlay | **Por descubrir en Fase 0** (cómo las sirve su web; ingeniería inversa con `rea`) | Ver 7.1 | — |
| Noticias | RSS de prensa (Marca, AS, ESPN, BBC Sport, Mundo Deportivo, El Tiempo/Futbolred para Colombia, Olé para Libertadores), Google News RSS por equipo, ruedas de prensa vía prensa | Reddit (r/soccer) | Todas |

### 7.1 Si BetPlay no es accesible desde la VM (decisión del usuario: opción B)

- El paper trading usa como **cuota proxy** la mejor cuota blanda disponible de otras casas (consenso/media de oddsportal o The Odds API), marcada en cada apuesta simulada como `cuota_fuente = proxy`.
- Cuando el usuario va a apostar de verdad, el asistente le pide **confirmar la cuota real de BetPlay** (la escribe o envía captura de pantalla); el bot recalcula el valor con esa cuota antes de que apueste y la guarda en `odds_snapshot` con fuente BetPlay-manual.
- El panel separa resultados con cuota BetPlay real y con cuota proxy.
- **Prohibido:** VPN, proxies o cualquier forma de simular una IP colombiana desde la VM.

**Regla:** cada fuente vive tras un adaptador con interfaz común, caché y presupuesto de llamadas; si una falla, el sistema degrada (marca el partido como "datos incompletos") en lugar de inventar.

## 8. Modelado (Fase 1: fútbol)

1. **Modelo base de goles — Dixon-Coles ponderado en el tiempo** (decaimiento exponencial, ξ ajustado por backtest) por competición. Produce la **matriz de marcadores** de cada partido, de la que salen todos los mercados de goles: 1X2, doble oportunidad, empate no apuesta, hándicap asiático, más/menos goles, ambos marcan, y sus **probabilidades conjuntas exactas** (clave para combinadas del mismo partido).
2. **Variante con xG** donde haya xG; ensamble ponderado por rendimiento en validación (log-loss).
3. **Elo** para cruces entre ligas (Champions, Libertadores) y para competiciones con pocos datos; se usa como prior/feature de fuerza.
4. **Ajuste por noticias:** tabla de impacto por jugador (cuota de minutos, contribución a xG/xA, portero titular) que modifica λ local/visitante cuando un evento de `news_event` confirma o hace probable una baja. Cada ajuste queda registrado con su motivo.
5. **Blend con el mercado:** prob_final = combinación del modelo con la probabilidad sin margen del mercado afilado (método **Shin**; **power** como alternativa). El peso se ajusta por backtest y por liga (más peso al mercado en ligas eficientes).
6. **Calibración:** Platt/isotónica sobre validación cruzada temporal; snapshots versionados.
7. **Métricas:** log-loss y Brier (no RPS) para calidad; **CLV** como métrica principal de ventaja; ROI como métrica secundaria.
8. **Backtest walk-forward** para cada competición con histórico: entrenar en el pasado, predecir la jornada siguiente, avanzar. Sin fugas de información. Como no existe archivo histórico de cuotas BetPlay, el backtest usa como **casa blanda de referencia** la cuota media/máxima de football-data.co.uk (decisión de Claude).

### 8.1 Activación de competiciones y mercados (decisión de Claude)

- **Paper trading:** todas las competiciones y mercados de Fase 1 entran en simulado desde el primer día. El simulado *es* la prueba; no requiere backtest previo.
- **Estado de validación por segmento** (competición × mercado), visible en cada pick:
  - 🧪 **En prueba:** por defecto.
  - ✅ **Validado:** ≥ 150 apuestas simuladas en el segmento **y** CLV medio > 0 con intervalo de confianza 90 % por encima de 0 **y** log-loss del modelo final ≤ log-loss del mercado sin margen + 0,005. Para las 5 grandes se puede adelantar con backtest walk-forward de ≥ 2 temporadas que cumpla los mismos criterios contra la casa de referencia.
  - ⛔ **Pausado:** CLV negativo con IC 90 % por debajo de 0 tras ≥ 100 apuestas.
- Liga BetPlay y Libertadores (sin histórico gratuito de cuotas) solo pueden validarse con resultados simulados hacia delante.
- El usuario **siempre** recibe todos los picks; el estado le indica cuánto confiar. Decide él cuándo apostar dinero real (decisión del usuario: "decidiré según vaya viendo").

## 9. Motor de apuestas

### 9.1 Valor

- `edge = prob_final × cuota_BetPlay − 1`.
- Pick válido si `edge ≥ umbral(liga, mercado)` y `prob_final ≥ prob_mínima(nivel)`. Umbrales iniciales por backtest; viven en `strategy_params`.
- Bloqueo de picks de un partido hasta 60 min antes si hay noticias sin resolver sobre titulares clave; re-evaluación al publicarse alineaciones oficiales.

### 9.2 Stake

- **Kelly fraccional (¼)** con tope del **2 %** de la banca por sencilla.
- Combinadas medias: tope 1 %. Bomba: 0,25–0,5 %.
- Respetar la apuesta mínima de BetPlay (a confirmar en Fase 0) y redondear a montos razonables en COP.

### 9.3 Combinadas

- Solo con selecciones que ya son picks de valor.
- Partidos distintos: probabilidad producto (se asume independencia; se excluyen partidos del mismo grupo/jornada con dependencia evidente).
- Mismo partido: probabilidad conjunta desde la matriz de marcadores (nunca multiplicar).
- **Media:** cuota objetivo 3–8, 2–3 patas. **Bomba:** cuota objetivo 30–100+, 4–8 patas. Selección por búsqueda que maximiza crecimiento logarítmico esperado (EV ajustado por varianza) dentro del rango de cuota.
- Siempre se muestra: cuota total, probabilidad estimada, EV y "1 de cada N veces".
- **Si no existe ninguna bomba con EV positivo** (decisión del usuario: opción B): cuando el usuario la pide, el bot arma la mejor posible igualmente (máxima probabilidad / menor EV negativo dentro del rango de cuota pedido) y la marca de forma inequívoca: "⚠️ sin valor: a la larga pierde un X %, acierta 1 de cada N". **Solo las combinadas con EV positivo entran en el paper trading**; las marcadas sin valor no se simulan ni cuentan para las métricas.

### 9.4 Paper trading y aprendizaje

- Banca virtual inicial **1.000.000 COP** (decisión de Claude, configurable).
- El bot apuesta en simulado **todo** lo que recomienda, con la cuota BetPlay **del momento en que el pick se le notifica al usuario** (resumen diario o alerta), para que el simulado refleje precios que el usuario realmente pudo tomar (decisión de Claude). Se guarda también la cuota del instante de detección, solo como dato.
- Resumen diario por defecto a las **9:00 a. m. hora Colombia**, configurable por chat. Las alertas de valor nuevo fuera del resumen también generan apuesta simulada en el momento de la alerta.
- Liquidación automática al conocerse el resultado; registro de cuota de cierre para CLV.

### 9.5 Referencia de cierre para CLV (decisión de Claude)

1. **Principal:** cierre de **Pinnacle sin margen** (Shin). Fuente: OddsHarvester/oddsportal en la ventana previa al inicio, más football-data.co.uk como verificación posterior en las 5 grandes.
2. Doble oportunidad y empate no apuesta se derivan matemáticamente del cierre 1X2; ambos marcan se toma de oddsportal si está disponible.
3. **Respaldo:** consenso sin margen del cierre de varias casas (oddsportal).
4. **Último recurso:** cierre de BetPlay sin margen, marcado como "CLV débil" en el panel.
5. The Odds API (capa gratis) se reserva para snapshots en el momento del pick de las competiciones/mercados que oddsportal no cubra, con presupuesto mensual controlado.
6. **Alcance de mercados de Fase 1:** 1X2, doble oportunidad, empate no apuesta, más/menos goles, hándicap asiático y ambos marcan. Un mercado sin ninguna referencia de cierre medible no se activa.

- **Aprendizaje** (semanal, más recalibración diaria ligera):
  - Recalibración de probabilidades con resultados nuevos.
  - Ajuste de umbrales por liga/mercado con **contracción bayesiana** (cambios pequeños, proporcionales al tamaño de muestra; nada se ajusta con menos de 50 apuestas en ese segmento).
  - Desactivación automática de un segmento si su CLV es negativo con significancia; reactivación manual o tras nuevo backtest.
  - Todo cambio se versiona en `strategy_params` y se comunica al usuario por Telegram ("he subido el umbral en Ligue 1 porque…").
- Las apuestas reales que el usuario declara se guardan aparte y el panel compara ambas bancas.

## 10. Noticias de última hora

1. Lectura periódica de fuentes: cada 30 min en general; **cada 5 min** en las 6 h previas a partidos con picks activos.
2. Filtrado barato por palabras clave + nombres de jugadores/equipos (búsqueda difusa) antes de llamar al LLM.
3. Extracción estructurada con LLM → `news_event` validado con esquema; confianza según fuente y número de fuentes concordantes.
4. Si afecta a un partido con predicción: recalcular, comparar, y si un pick pierde valor → **retirarlo y avisar**; si aparece valor nuevo → **avisar**.
5. Las fuentes que solo pueden confirmarse con alineación oficial se marcan "duda" y activan la regla de bloqueo de 60 min.

## 11. Asistente de Telegram

- **Conversacional:** el usuario escribe en lenguaje natural; un LLM interpreta y llama herramientas internas:
  `buscar_equipo`, `analizar_partido`, `picks_de_hoy`, `armar_combinada(cuota_objetivo, riesgo)`, `noticias(equipo|jugador)`, `registrar_apuesta_real`, `mi_rendimiento`, `explicar_pick`, `configurar(banca_real, preferencias)`.
- Las cifras **siempre vienen de las herramientas**, nunca del LLM (el LLM redacta; el motor calcula). Respuestas validadas: si el LLM menciona una cuota o probabilidad que no está en la salida de la herramienta, se reescribe o se descarta.
- **Proactivo:** resumen diario de picks (hora configurable), alertas de noticias que afecten picks o apuestas reales, resultados liquidados, cambios de estrategia, fallos del sistema.
- **Memoria:** historial de conversación por chat para referencias ("esa combinada").
- **Seguridad:** solo responde al `chat_id` del usuario (lista blanca).
- **Tono:** cercano, en español de Colombia, honesto con la incertidumbre ("1 de cada 40 veces").
- **Cadena de LLM gratuita con respaldo:** Gemini (capa gratis) → Groq / OpenRouter (modelos gratis) → modelo local pequeño en la VM (llama.cpp). Modo degradado sin LLM: menú de botones con las funciones principales.
- Aviso de privacidad: en capas gratuitas el proveedor puede usar los mensajes; no se envían credenciales ni datos personales.

## 12. Panel web

- Acceso privado por **Tailscale** (decisión del usuario; plan personal gratuito). La VM y los dispositivos del usuario (móvil y PC) están en la misma red privada; el panel escucha solo en la interfaz de Tailscale, sin puertos públicos abiertos ni dominio propio.
- Vistas: resumen (banca virtual y real, ROI, CLV medio, racha), picks activos, historial filtrable, rendimiento por liga/mercado/nivel, calibración (gráfico de fiabilidad), estado del sistema (últimas ejecuciones, fuentes caídas, uso de cuotas de API).

## 13. Búsqueda tolerante de nombres

- Normalización: minúsculas, `unidecode` (á→a, ü→u, ñ→n opcionalmente), eliminación de prefijos/sufijos (FC, CF, CD, Club, Deportivo, SC, AC…), signos y espacios.
- Tabla `team_alias` sembrada con alias comunes por fuente (Atleti, Barça, Man Utd, Spurs, Inter, PSG, Bayern München, Nacional, Millos…) y ampliable automáticamente cuando dos fuentes se emparejan con alta confianza.
- Coincidencia difusa con `rapidfuzz` + desempate por competición/fecha del partido; si la confianza es baja, el asistente pregunta "¿te refieres a X o a Y?".
- La misma lógica cruza entidades entre fuentes (un mismo equipo se llama distinto en cada proveedor).

## 14. Operación, calidad y seguridad

- **Tests:** TDD en todo lo matemático (de-vig, Kelly, matriz de marcadores, combinadas, liquidación, CLV) con casos verificados a mano; tests de adaptadores con respuestas grabadas; prueba de humo end-to-end diaria.
- **Observabilidad:** logs estructurados, tabla de ejecuciones de jobs, alerta por Telegram ante fallos repetidos.
- **Copias:** `pg_dump` diario a Oracle Object Storage, retención 30 días; restauración probada en Fase 1.
- **Secretos:** `.env` solo en la VM, nunca en el repo; tokens con permisos mínimos.
- **Respeto a fuentes:** caché, límites de frecuencia, user-agent genérico; ninguna evasión de anti-bot.
- **Migración:** todo empaquetado en Docker Compose para poder mover a otra máquina o al respaldo serverless.

## 15. Fases

### Fase 0 — Investigación y spikes (antes del plan de Fase 1)

1. **Cuotas BetPlay:** descubrir con `rea` cómo la web pública de BetPlay entrega sus cuotas; comprobar si responde desde una IP no colombiana (VM Oracle). Resultado: adaptador viable, o activar plan B (lectura desde el PC/móvil del usuario o entrada asistida).
2. **Cobertura de datos** para Liga BetPlay, Libertadores y Champions (xG, alineaciones, cuotas afiladas históricas).
3. **LLM gratuito:** probar function calling en español con Gemini/Groq/OpenRouter y el modelo local; medir latencia y límites reales.
4. **Inspiración:** revisar con `rea` y lectura de código los bots abiertos más relevantes encontrados en la investigación (penaltyblog, OddsHarvester, repos de value betting) y anotar técnicas aprovechables.
5. **Cuenta Oracle:** crear VM ARM, pasar a pago por uso con alertas de presupuesto en $0.

### Fase 1 — Fútbol completo

Ingesta + modelos + backtest + motor de valor + combinadas + paper trading + noticias + asistente Telegram + panel + despliegue y copias. Activación por competición solo cuando su backtest lo justifique (las 5 grandes primero; Champions, Liga BetPlay y Libertadores después).

### Fase 2 — NBA

Modelo de eficiencia por posesión y ritmo (ORtg/DRtg, pace) con distribuciones continuas para hándicaps y totales; impacto de jugadores (on/off) para bajas; datos vía `nba_api`.

### Fase 3 — MLB y tenis

MLB: modelo centrado en lanzadores abridores y bullpen (pybaseball / MLB Stats API). Tenis: Elo por superficie (datos públicos de Jeff Sackmann). NFL opcional después.

Cada fase tendrá su propio plan de implementación.

## 16. Qué queda a criterio del constructor

- Valores exactos de parámetros (decaimiento ξ, pesos del blend, umbrales iniciales) — salen de backtest.
- Lista final de feeds RSS por competición.
- Diseño visual concreto del panel.
- Estructura interna de paquetes y nombres de módulos.
- Elección entre Platt e isotónica según resultados.
- Redacción exacta de los mensajes del asistente (respetando tono y reglas de la sección 11).

## 17. Riesgos

| Riesgo | Impacto | Mitigación |
|---|---|---|
| BetPlay bloquea IPs extranjeras o cambia su web | Sin cuotas automáticas | Cuota proxy en el simulado + confirmación manual de la cuota BetPlay antes de apostar (7.1); adaptador aislado |
| Oracle reduce más la capa gratis o reclama la VM | Caída del servicio | Pago por uso, copias diarias, Docker Compose portable, respaldo serverless |
| Capas gratuitas de LLM cambian límites | Asistente lento o mudo | Cadena de respaldo + modelo local + modo botones |
| Pocos datos en Liga BetPlay/Libertadores | Modelos menos precisos | Elo + más peso al mercado; activación solo si el backtest lo justifica |
| Varianza alta en combinadas bomba | Rachas largas sin acertar | Stakes pequeños, comunicación honesta de probabilidad, juzgar por CLV |
| Limitación de cuenta por BetPlay al ganar | Menos capacidad de apostar | Fuera del control del bot; el usuario decide montos y frecuencia |

## 18. Actualización tras la Fase 0 y el primer backtest real (2026-12-02)

### 18.1 Qué cambió

- **Hosting:** plan B sin tarjeta (§4): GitHub Actions en el repositorio público `RamosOA/bot`, Neon (PostgreSQL), Cloudflare Workers para Telegram y Streamlit Community Cloud para el panel.
- **Cuotas de BetPlay:** API pública de Kambi, que responde también desde fuera de Colombia ([02](../../investigacion/02-betplay-cuotas.md)). El adaptador directo es viable.
- **Datos ([03](../../investigacion/03-cobertura-datos.md)):**
  - football-data se usa para el histórico de las 5 grandes;
  - ESPN cubre la temporada actual de todas las competiciones;
  - API-Football gratis solo da 2022–2024;
  - Understat está roto, así que el modelo funciona solo con goles.
- **LLM ([04](../../investigacion/04-llm-gratuito.md)):** cadena Groq `qwen/qwen3.8-27b` → Gemini `gemini-3.5-flash-lite` → Groq `openai/gpt-oss-120b` → OpenRouter, y botones si todo falla. Sin modelo local.
- **Primer backtest real** (5 grandes, temporadas 2024-25 y 2025-26 fuera de muestra, solo goles):
  - en 4 de 5 ligas `tune` eligió `blend_w = 0`, porque el modelo no mejora el precio sin margen de Pinnacle;
  - en LaLiga, mezclar el modelo dio un CLV negativo (−2,7 % y −5,4 %), así que el segmento quedó **pausado**;
  - frente a la cuota media del mercado casi no aparece valor, porque la media ya lleva el margen;
  - unos 170 partidos por liga no tienen cuota previa de Pinnacle en football-data.

### 18.2 Decisión (aprobada por el usuario): la fase 1B se centra en el valor de BetPlay frente al mercado afilado

La ventaja realista no está en que el modelo le gane a Pinnacle. Está en **detectar cuándo BetPlay paga más que el precio justo**, entendido como la probabilidad de Pinnacle sin margen (Shin) o, si no hay Pinnacle, el consenso del mercado sin margen. El modelo propio solo entra en la mezcla en los segmentos donde `tune` y el backtest lo justifiquen. El objetivo de la 1B es acumular, con **cuotas reales de BetPlay registradas en el tiempo**, la evidencia que diga si hay ventaja: CLV y ROI simulados en vivo.

Componentes de la 1B:

1. **Registro de cuotas de BetPlay (Kambi)** para las 8 competiciones. Rutas: `football/england/premier_league`, `football/spain/la_liga`, `football/italy/serie_a`, `football/germany/bundesliga`, `football/france/ligue_1`, `football/champions_league`, `football/colombia/liga_betplay_dimayor` y `football/copa_libertadores`. Se guarda como serie temporal (`odds_quote` con `captured_at`).
2. **Cuotas afiladas y consenso** con **The Odds API**, plan gratis de 500 créditos al mes (cambio del 2026-12-02: OddsPortal bloquea los runners de GitHub, ver [06](../../investigacion/06-hosting-plan-b.md)).
   - Una llamada por competición y mercado (`h2h` y `totals`, región `eu`) devuelve todas las casas de la región.
   - Precio justo = Pinnacle sin margen si está; si no, consenso sin margen (mediana de las probabilidades Shin de cada casa).
   - Gestor de presupuesto: lee `x-requests-remaining` y solo barre competiciones con partidos en las próximas 36 h.
   - ESPN (`odds`) aporta una casa más al consenso.
   - OddsHarvester queda solo como herramienta local opcional para el histórico.
3. **Calendario y resultados actuales** de ESPN, para crear los partidos próximos y liquidar.
4. **Detector de valor:**
   - Precio justo sin margen por mercado: 1X2 (y de ahí DC y DNB), O/U 2.5 y BTTS.
   - El precio justo solo vale si su snapshot es reciente (≤ 90 min) respecto del snapshot de BetPlay.
   - Valor = EV de la cuota de BetPlay contra la probabilidad justa, con los umbrales y niveles del §9.
5. **Combinadas** (§9.3) solo entre partidos distintos en la 1B; las del mismo partido quedan para cuando haya matriz de marcadores fiable. Si no hay ninguna bomba con EV positivo, se muestra la mejor marcada como "sin valor" y no se simula.
6. **Simulado en vivo:** apuesta virtual con la cuota de BetPlay del momento del pick, Kelly y topes por nivel, liquidación con push, y CLV contra el cierre de Pinnacle o, si falta, el consenso o el cierre de BetPlay (§9.5).
7. **Orquestación** en GitHub Actions con cron, base de datos Neon (secreto `DATABASE_URL`) y copia diaria cifrada. Mientras no exista Telegram (1D), el informe diario se publica como resumen del job y como artefacto.
8. **Técnicas adoptadas** ([05](../../investigacion/05-bots-abiertos.md)): cada predicción guarda su momento (`as_of`) y el campeón/aspirante se aplica a los umbrales. La contracción jerárquica y Pi-rating/Elo pasan a un plan de mejora del modelo posterior a la 1B.

### 18.3 Acciones del usuario

- Crear una cuenta gratuita en The Odds API (https://the-odds-api.com, sin tarjeta) y añadir `ODDS_API_KEY` al `.env`.
- Crear un proyecto gratuito en Neon y facilitar su `DATABASE_URL` como secreto de GitHub (`gh secret set DATABASE_URL`).
- Indicar la apuesta mínima de BetPlay, el máximo de selecciones por combinada y si permite combinadas del mismo partido.
