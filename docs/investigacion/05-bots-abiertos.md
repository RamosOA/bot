# Spike 05 — Técnicas de bots abiertos

- **Fecha:** 2026-12-02
- **Método:**
  - Búsqueda en GitHub por estrellas en los temas `value-betting`, `sports-betting`, `football-prediction` y `betting-models`.
  - Lectura de los README de los proyectos más relevantes y activos.
  - Se contrasta con la investigación previa del cuaderno de NotebookLM ([01](01-buenas-practicas-notebooklm.md)).
  - El cuaderno no se pudo consultar de nuevo porque la sesión había caducado.

## Proyectos revisados

| Proyecto | ★ | Qué hace |
|---|---|---|
| [kyleskom/NBA-Machine-Learning-Sports-Betting](https://github.com/kyleskom/NBA-Machine-Learning-Sports-Betting) | 1798 | NBA: XGBoost y red neuronal para ganador y totales; EV y Kelly; variables de descanso entre partidos |
| [georgedouzas/sports-betting](https://github.com/georgedouzas/sports-betting) | 858 | Separa *dataloaders* (estadísticas + cuotas) de *bettors* (backtest y value bets sobre cualquier estimador de scikit-learn); servidor MCP; ejecución automática |
| [jordantete/OddsHarvester](https://github.com/jordantete/OddsHarvester) | 278 | Cuotas históricas y futuras de OddsPortal (100+ ligas, multimercado), mercados retirados por la casa |
| [martineastwood/penaltyblog](https://github.com/martineastwood/penaltyblog) | 249 | Ya lo usamos: Dixon-Coles, de-vig y scrapers |
| [AndyDu0921/wc26-predict](https://github.com/AndyDu0921/wc26-predict) | 32 | Fusión secuencial de Dixon-Coles, Binomial Negativa, Weibull, Elo, Pi-rating y mercado; "estado de información previo al partido"; vida media de Dixon-Coles aprendida (~180 días) |
| [JetQiao/football-prediction-skill](https://github.com/JetQiao/football-prediction-skill) | 35 | Dixon-Coles con contracción jerárquica, selección automática del calibrador, walk-forward en varias ventanas, bootstrap por jornada, campeón/aspirante por liga y por momento de predicción |

## Adoptar (con razón y destino)

1. **Contracción jerárquica en Dixon-Coles** (JetQiao). Los ascendidos o equipos con poco historial se estiman hacia la media de la liga en vez de quedarse sin cuota. Destino: 1B.
   - Sustituye a medio plazo el corte duro `MIN_TEAM_MATCHES = 6` y recupera ese ~5 % de partidos de principio de temporada.
2. **Momento de predicción explícito** (JetQiao; spec §9.4). Cada predicción y cada cuota llevan su momento: T-24h, T-6h, T-90m o cierre. Un modelo para T-24h no se valida con cuotas de cierre. Destino: 1B.
   - Encaja con la regla de usar la cuota del momento de la notificación.
3. **Campeón/aspirante con barrera de promoción** (JetQiao). Un modelo nuevo solo sustituye al vigente si mejora la log-loss de forma estable en varias ventanas futuras, con bootstrap por jornada. Destino: 1B/1E.
   - Complementa la regla de "validado" del spec §8.1 y el aprendizaje del §9.4.
4. **Estado de información previo al partido** (wc26-predict). Una foto de lo que el bot sabía en cada momento: noticias, alineaciones y cuotas. Destino: 1C.
   - Sirve para auditar y para entrenar sin fugas el ajuste por noticias.
5. **Más modelos en el ensamble** (wc26-predict). Pi-rating y Elo como componentes adicionales. Destino: 1B.
   - Elo ya estaba en el spec para UCL y Sudamérica.
   - Pi-rating es barato y suele aportar en ligas con poco dato, como la Liga BetPlay.
6. **OddsHarvester para el histórico de cuotas de Sudamérica**: OddsPortal cubre Liga BetPlay y Libertadores, que no están en football-data. Destino: 1B.
   - Con eso se puede medir CLV contra el consenso o Pinnacle en esas competiciones.
   - Uso respetuoso: caché, pausas y sin evasión de protecciones.
7. **Variables de descanso y calendario** (kyleskom): días de descanso y partidos entre semana. Destino: NBA (Fase 2) y, para fútbol, partidos de Champions o Libertadores entre jornadas de liga.

## Descartar

- **Ejecución automática de apuestas** (georgedouzas). Es un anti-objetivo del spec: el usuario apuesta siempre a mano.
- **Modelos de caja negra sin calibración ni validación de CLV**, como XGBoost o redes con miles de variables sin walk-forward. Con muestras pequeñas sobreajustan (spec §10 de la investigación base).
- **Copiar las "predicciones de la comunidad" de OddsPortal** como señal. Es ruido sin calibrar; como mucho sirve para contrastar.
- **Afirmar aciertos sin auditoría.** Varios repos con pocas estrellas prometen "AI value signals" sin un historial verificable. El panel debe mostrar siempre el historial completo.

## Veredicto

La arquitectura de la Fase 1A coincide con lo que hacen los mejores proyectos abiertos: walk-forward sin fugas, calibración y CLV. Las mejoras de mayor impacto para los planes siguientes son 1, 2, 3 y 6.
