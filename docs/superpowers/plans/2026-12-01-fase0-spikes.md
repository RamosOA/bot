# Fase 0 — Spikes e investigación — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Resolver las incógnitas que bloquean los planes 1B–1E (cuotas BetPlay, cobertura de datos de Champions/Liga BetPlay/Libertadores, LLM gratuito, servidor Oracle) y documentar técnicas aprovechables de bots abiertos.

**Architecture:** Spikes desechables. Cada tarea produce un documento de hallazgos en `docs/investigacion/` con un **veredicto** explícito; el código de prueba vive en `spikes/` y no se reutiliza en producción. Nada de TDD aquí: el entregable es conocimiento verificado.

**Tech Stack:** Python 3.13 (uv), httpx, Playwright, REA (`reverse-engineer-anything`), OCI (Oracle Cloud), Tailscale, Docker.

**Spec:** [docs/superpowers/specs/2026-12-01-botapuestas-design.md](../specs/2026-12-01-botapuestas-design.md) (secciones 3, 7, 7.1, 11, 15 Fase 0)

## Global Constraints

- Coste: **$0**. Ninguna suscripción de pago.
- **Prohibido:** login automatizado en BetPlay, saltar anti-bot, VPN o proxies para simular IP colombiana desde la VM (spec 7.1).
- Ritmo máximo contra cualquier web: 1 petición cada 2 s, con caché; user-agent genérico.
- Secretos (API keys, tokens) solo en `.env` local o en la VM; nunca en git ni en los documentos.
- Datos personales del usuario nunca en peticiones a terceros.
- Documentos de hallazgos en español; cada uno termina con `## Veredicto` y `## Impacto en el plan`.

## Review Focus

- BetPlay responde distinto según IP/región o según cabeceras: el spike debe probar **desde la VM** y desde el PC del usuario, y registrar ambos resultados.
- Endpoints que funcionan hoy pueden exigir tokens de sesión efímeros: documentar si la petición funciona en frío (sin cookies) — si no, es inviable sin evasión y se marca opción B.
- Límites reales de LLM gratuitos difieren de lo publicado: medir con llamadas reales, no copiar de blogs.
- Elección de región Oracle es permanente (home region): verificar disponibilidad de A1 antes de confirmar.
- Cobertura "existe" ≠ cobertura "completa": medir % de partidos con dato por temporada, no solo si la fuente lista la competición.

---

### Task 0: Repositorio git

**Files:**

- Create: `.gitignore`, `README.md`

- [ ] **Step 1:** `git init` en `BotApuestas/`, rama `main`.
- [ ] **Step 2:** `.gitignore` con: `herramientas/`, `.env`, `.venv/`, `__pycache__/`, `data/cache/`, `spikes/**/out/`, `*.parquet`, `reports/*.html`, `.pytest_cache/`, `.ruff_cache/`.
- [ ] **Step 3:** `README.md` de una sección: qué es el bot, enlace al spec, aviso "las apuestas reales son siempre manuales".
- [ ] **Step 4:** Commit `chore: init repo con spec, investigación y planes`.

### Task 1: ~~Cuenta y VM de Oracle~~ — SUSTITUIDA (2026-12-01)

El usuario no tiene tarjeta de crédito; se activa el plan B (spec §4). Esta tarea pasa a ser: crear (sin tarjeta) las cuentas de GitHub (repo público), Neon y Cloudflare; ejecutar `spikes/betplay/probe.py` desde un workflow de GitHub Actions (IP de EE. UU.) para el veredicto de bloqueo geográfico; y comprobar desde Actions la descarga de football-data.co.uk (bloqueada por el DNS del ISP del usuario). Documentar en `docs/investigacion/06-hosting-plan-b.md`. Los pasos originales de Oracle se conservan abajo solo como referencia.

#### (Referencia, descartado) Cuenta y VM de Oracle

**Files:**

- Create: `docs/investigacion/06-oracle-vm.md`

- [ ] **Step 1:** Guiar al usuario a crear la cuenta OCI. **Home region:** elegir `sa-bogota-1` (Colombia Central) si aparece en el registro — además de latencia, puede eliminar el riesgo de bloqueo geográfico de BetPlay; si no está disponible, la de mayor disponibilidad de A1 en Sudamérica. Registrar la región elegida.
- [ ] **Step 2:** Pasar la cuenta a Pay As You Go y crear un **Budget** de $1 con alerta al 1 % al correo del usuario.
- [ ] **Step 3:** Crear instancia `VM.Standard.A1.Flex` 2 OCPU / 12 GB, Ubuntu 24.04 aarch64, boot volume 100 GB, clave SSH generada en el PC del usuario.
- [ ] **Step 4:** En la VM: actualizar paquetes, instalar Docker Engine + compose plugin, instalar Tailscale y unir VM, PC y móvil del usuario a su tailnet; `ufw default deny incoming`, permitir solo SSH por la interfaz `tailscale0`; deshabilitar login SSH por contraseña.
- [ ] **Step 5:** Verificar: `ssh ubuntu@<nombre-tailscale>` funciona desde el PC; `docker run --rm hello-world` OK; `curl -s https://ipinfo.io/country` desde la VM → anotar país.
- [ ] **Step 6:** Documentar en `06-oracle-vm.md` (región, forma, IP país, comandos usados, cómo reconectar) y commit `docs: spike 06 VM Oracle`.

### Task 2: Cuotas de BetPlay

**Files:**

- Create: `spikes/betplay/probe.py`, `docs/investigacion/02-betplay-cuotas.md`

- [ ] **Step 1:** Con la skill `reverse-engineer-anything` (REA) y Playwright, abrir la sección pública de fútbol de BetPlay **sin iniciar sesión**, navegar a un partido de Premier League y uno de Liga BetPlay, y capturar el tráfico de red. Identificar las peticiones que devuelven eventos y mercados (URL, método, parámetros, cabeceras imprescindibles, formato JSON, si exigen cookie/token).
- [ ] **Step 2:** Escribir `spikes/betplay/probe.py` (httpx, sin cookies de sesión) que pida la lista de partidos de una competición y los mercados de un partido, y guarde la respuesta en `spikes/betplay/out/`. Uso: `uv run spikes/betplay/probe.py --competition premier`.
- [ ] **Step 3:** Ejecutarlo desde el PC del usuario (IP colombiana) y desde la VM. Registrar código HTTP, tiempo y si hay datos en ambos casos.
- [ ] **Step 4:** Mapear qué mercados de Fase 1 aparecen (1X2, doble oportunidad, empate no apuesta, más/menos, hándicap asiático, ambos marcan), cómo se nombran y cómo identificar cada partido (ids, nombres de equipos tal como los escribe BetPlay).
- [ ] **Step 5:** Pedir al usuario la **apuesta mínima** y el **máximo de selecciones por combinada** de BetPlay y si permite combinadas del mismo partido; anotarlo.
- [ ] **Step 6:** Escribir `02-betplay-cuotas.md` con veredicto **una** de: (a) adaptador directo viable desde la VM; (b) viable solo desde IP colombiana → se aplica spec 7.1 (cuota proxy + confirmación manual); (c) requiere sesión/token → inviable sin evasión → spec 7.1. Commit `docs: spike 02 cuotas BetPlay`.

### Task 3: Cobertura de datos por competición

**Files:**

- Create: `spikes/coverage/check_sources.py`, `docs/investigacion/03-cobertura-datos.md`

- [ ] **Step 1:** Registrarse (gratis) en API-Football y guardar la clave en `.env` como `API_FOOTBALL_KEY`.
- [ ] **Step 2:** `check_sources.py` que, para **UCL, Liga BetPlay (Colombia) y Libertadores**, temporadas 2024 y 2025, mida % de partidos con: resultado, xG, alineación oficial, lesiones/sanciones, en API-Football, FotMob (datos públicos de su web), y Club Elo (solo UCL). Para cuotas históricas de cierre con Pinnacle y consenso: OddsHarvester (oddsportal) en las tres competiciones, 1X2 y más/menos 2.5. Respetar el ritmo de Global Constraints y el presupuesto diario de API-Football (≤ 90 llamadas en el spike).
- [ ] **Step 3:** Para las 5 grandes, confirmar que penaltyblog `FootballData` y `Understat` devuelven la temporada 2025-2026 en curso y medir % de partidos con xG.
- [ ] **Step 4:** Estimar llamadas/día que necesitaría producción (fixtures, alineaciones, lesiones) para las 8 competiciones y compararlo con la cuota gratuita.
- [ ] **Step 5:** `03-cobertura-datos.md`: tabla competición × dato → fuente elegida + % cobertura; veredicto sobre si Liga BetPlay y Libertadores pueden tener modelo xG o solo goles+Elo; plan de presupuesto de llamadas. Commit `docs: spike 03 cobertura de datos`.

### Task 4: LLM gratuito con herramientas en español

**Files:**

- Create: `spikes/llm/tool_calling.py`, `spikes/llm/cases.json`, `docs/investigacion/04-llm-gratuito.md`

- [ ] **Step 1:** El usuario crea claves gratuitas en Google AI Studio (Gemini), Groq y OpenRouter → `.env` (`GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`).
- [ ] **Step 2:** `cases.json` con 12 mensajes reales en español coloquial colombiano y la herramienta + argumentos esperados, usando tres herramientas falsas: `buscar_equipo(nombre)`, `analizar_partido(local, visitante)`, `armar_combinada(cuota_objetivo, riesgo)`. Incluir: errores de escritura ("atletico vs betis del sabdo"), apodos ("millos"), referencias ("métele eso a la combinada"), y un mensaje que no requiere herramienta.
- [ ] **Step 3:** `tool_calling.py` ejecuta los 12 casos contra cada proveedor con el modelo gratuito de mejor calidad disponible y mide: herramienta correcta, argumentos correctos, latencia p50/p95, errores de límite. En la VM, repetir con un modelo local pequeño vía llama.cpp (ARM, cuantizado Q4) y medir tokens/s.
- [ ] **Step 4:** `04-llm-gratuito.md`: tabla proveedor × métricas, límites observados, cadena de respaldo final con ids exactos de modelo, y veredicto. Commit `docs: spike 04 LLM gratuito`.

### Task 5: Técnicas de bots abiertos

**Files:**

- Create: `docs/investigacion/05-bots-abiertos.md`

- [ ] **Step 1:** Clonar en `herramientas/` (ya ignorado por git): `martineastwood/penaltyblog`, `jordantete/OddsHarvester` y los 3 repos con más estrellas y actividad reciente de los temas GitHub `value-betting` y `sports-betting` en Python.
- [ ] **Step 2:** Para cada uno documentar: qué modelo usan, cómo quitan el margen, cómo dimensionan, cómo evalúan (CLV/log-loss/ROI), resultados publicados y cómo se validaron, y trucos aprovechables. Usar REA para cualquier artefacto empaquetado o web sin código fuente.
- [ ] **Step 3:** Consultar el cuaderno NotebookLM del proyecto para contrastar ("¿qué técnicas de estos bots están respaldadas por la literatura?").
- [ ] **Step 4:** `05-bots-abiertos.md` con una lista priorizada "adoptar / descartar" con razón. Commit `docs: spike 05 bots abiertos`.

### Task 6: Cierre de Fase 0

- [ ] **Step 1:** Actualizar el spec (secciones 7, 7.1, 11, 17) con los veredictos de los spikes 02–04 y marcar los "a verificar" resueltos.
- [ ] **Step 2:** Presentar al usuario un resumen de una pantalla con los veredictos y lo que cambia en los planes 1B–1E.
- [ ] **Step 3:** Commit `docs: cierre fase 0 y spec actualizado`.
