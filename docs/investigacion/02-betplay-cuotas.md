# Spike 02 — Cuotas de BetPlay

- **Fecha:** 2026-12-01
- **Estado:** parcial. Falta la prueba desde la VM de Oracle (IP no colombiana o de Bogotá).

## Hallazgos

- El sportsbook de BetPlay funciona sobre la plataforma **Kambi**. La web pública carga las cuotas desde la API de oferta de Kambi:
  `https://us.offering-api.kambicdn.com/offering/v2018/betplay/...`
- La API responde **sin sesión, sin cookies y sin tokens**, con un user-agent genérico. Probado desde el PC del usuario (IP colombiana) el 2026-12-01: HTTP 200 en unos 1 s.
- Parámetros comunes: `lang=es_CO&market=CO&client_id=200&channel_id=1`.

| Uso | Endpoint |
|---|---|
| Partidos de una competición con mercados principales | `GET /listView/{sport}/{region}/{league}/all/matches.json?useCombined=true` |
| Todos los mercados de un partido | `GET /betoffer/event/{eventId}.json?includeParticipants=true&onlyMain=false` |
| Árbol de competiciones | `GET /group.json` |
| En vivo (fuera de alcance) | `GET /event/live/open.json` |

### Formato de los datos

- **Cuotas:** enteros en milésimas (`odds: 3900` = 3,90).
- **Partido:** `event.id`, `event.name` ("Liverpool - Sunderland"), `event.start` en UTC ISO, y `path` con la competición.
- **Mercados:** cada mercado es un `betOffer` con `criterion.label` en español ("Resultado Final", "Total de goles", "Hándicap Asiático", "Doble Oportunidad", "Apuesta sin empate", "Ambos equipos marcarán"…). Sus `outcomes` traen `label`, `odds` y `line` (en milésimas para los totales y los hándicaps).
- Un partido de Premier League trae **733 mercados**, entre ellos córners, tarjetas, tiros a puerta y goleadores. Eso amplía mucho lo que se podrá modelar después de la Fase 1.

### Nombres de equipos tal como los escribe BetPlay

"Atlético Nacional S.A", "Millonarios FC", "América de Cali", "Once Caldas Manizales", "Independiente Medellín". Hay que añadirlos como alias de la fuente `betplay` en `team_aliases.json`.

### Rutas de competición encontradas

- `football/england/premier_league`
- `football/colombia/all` (5 partidos el 2026-12-01)
- `football/copa_libertadores/all`: sin partidos ahora, porque es pretemporada.

Las rutas exactas de las 8 competiciones se fijan a partir del árbol de `group.json`.

## Pendiente

1. Repetir `spikes/betplay/probe.py` **desde la VM de Oracle** (Task 1 de la Fase 0) y anotar el código HTTP.
2. Datos que tiene que dar el usuario: apuesta mínima, máximo de selecciones por combinada y si BetPlay permite combinadas del mismo partido.

## Prueba desde fuera de Colombia (2026-12-02)

El workflow `spike-fase0` se ejecutó en GitHub Actions, en un runner de Azure westus3 (EE. UU.). Resultados:

| Ruta | HTTP | Tiempo | Eventos |
|---|---|---|---|
| `listView football/england/premier_league` | 200 | 0,30 s | 19 |
| `listView football/colombia/all` | 200 | 0,14 s | 6 |

La API de Kambi de BetPlay **no bloquea IPs extranjeras**.

## Veredicto final: (a) el adaptador directo es viable desde la nube

Spec §7.1 (cuota proxy) queda como respaldo y no hace falta activarla.

## Veredicto (provisional, superado)

Con IP colombiana, la opción **(a) adaptador directo** es viable: la API es pública, no exige sesión y no hay ninguna protección que saltar. El veredicto final depende de la prueba desde la VM.

## Impacto en el plan

- El plan 1B lleva un adaptador `odds/betplay_kambi.py` que hace snapshots periódicos (cada 10–30 min, y más a menudo cerca del inicio), con caché y un ritmo de como mucho 1 petición cada 2 s.
- La cuota de cierre de BetPlay sale gratis: es el último snapshot antes del inicio. Sirve como referencia de último recurso para el CLV (spec 9.5.4).
- Si la VM recibe un bloqueo: se aplica spec 7.1 (cuota proxy más confirmación manual).
